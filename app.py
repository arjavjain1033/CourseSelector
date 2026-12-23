"""Course selector web app. Run with: python app.py"""
import re
from datetime import datetime, timedelta, timezone

import requests
from flask import Flask, abort, g, jsonify, request
from pymongo.errors import ServerSelectionTimeoutError

import accounts
import purdue
import purdue_live
import recommend
import requirements
import schedule
from db import db, ensure_indexes
from majors import MAJORS

app = Flask(__name__)

COOKIE = "session"
OPEN = {"index", "static", "sign_in", "sign_up", "sign_out"}  # everything else needs an account
DEFAULTS = {
    "term": None,
    "campus": "PWL",
    "major": "",
    "interests": [],
    "completed": [],
    "lowGrades": [],  # completed with a grade below C
    "daysOff": [],
    "earliest": 0,
    "latest": 24 * 60,
    "selected": [],
    "locked": {},  # sections the student chose: {offering _id: [crn]}
}
RECHECK = timedelta(minutes=1)  # pressing the button again sooner shows the last answer
CODE = re.compile(r"^\s*([A-Za-z&]{2,5})\s*(\d{3}|\d{5})\s*$")


def load_profile():
    profile = DEFAULTS | (db.profiles.find_one({"_id": g.user}, {"_id": 0}) or {})
    if not profile["term"]:
        newest = db.terms.find_one(sort=[("_id", -1)])
        profile["term"] = newest and newest["_id"]
    return profile


def normalize_code(text):
    """'cs 180' and 'CS18000' -> 'CS 18000'; None if it isn't a course code."""
    m = CODE.match(text)
    return f"{m[1].upper()} {m[2].ljust(5, '0')}" if m else None


def summary(course, campus):
    """The parts of a course the page lists."""
    sections = [s for c in schedule.classes_for(course, campus) for s in c["sections"]]
    people = {p for s in sections for m in s["meetings"] for p in m["instructors"]}
    return {
        "id": course["_id"],
        **{k: course[k] for k in ("code", "title", "credits", "description", "subject", "number")},
        "types": sorted({s["type"] for s in sections}),
        "instructors": sorted(people),
        "dual": schedule.is_dual(course, campus),
        "places": sorted(schedule.places(course, campus)),
    }


def on_campus(campus):
    """Query for courses a student can take, including dual-campus ones."""
    return {"$in": [schedule.MAIN, schedule.DUAL]} if campus == schedule.MAIN else campus


def selected_courses(profile):
    """The courses in the plan, limited to any sections the student chose."""
    found = db.offerings.find({"_id": {"$in": profile["selected"]}, "term": profile["term"]}).sort("code")
    return [schedule.keep(c, profile["locked"].get(c["_id"], [])) for c in found]


def check_requirements(profile, courses):
    return requirements.audit(profile["major"], profile["completed"], [c["code"] for c in courses],
                              profile["lowGrades"])


def requirements_json(profile, courses):
    result = check_requirements(profile, courses)
    if result:
        listed = {code for g in result["groups"] for option in g["options"] for code in requirements.codes(option)}
        listed |= {code for g in result["core"] for code in g["courses"]}
        titles = db.catalog.find({"_id": {"$in": sorted(listed)}}, {"title": 1})
        result["titles"] = {c["_id"]: c["title"] for c in titles}
        # Some core lists run to hundreds of courses. The page browses those through /api/search.
        result["core"] = [g | {"options": g["options"] if len(g["options"]) <= 20 else [], "count": len(g["options"])}
                          for g in result["core"]]
    return result


def plan_json(profile):
    courses = selected_courses(profile)
    sections, problem = {}, None
    try:
        built = schedule.build(courses, profile)
        if built is None:
            problem = schedule.explain(courses, profile)
        else:
            sections = built
    except schedule.TooManySteps:
        problem = "Too many combinations to check. Remove a course or narrow your times."
    def picked(course):
        locked = profile["locked"].get(course["_id"], [])
        return [s | {"locked": s["crn"] in locked} for s in sections.get(course["_id"], [])]

    return {
        "courses": [summary(c, profile["campus"]) | {"sections": picked(c)} for c in courses],
        "credits": sum(c["credits"] for c in courses),
        "problem": problem,
        "requirements": requirements_json(profile, courses),
    }


@app.before_request
def require_account():
    """Sets g.user, which is also the _id of the student's profile."""
    if request.endpoint and request.endpoint not in OPEN:
        g.user = accounts.signed_in(request.cookies.get(COOKIE))
        if not g.user:
            abort(401, "Sign in to continue.")


def cookie_options():
    # Browsers only send a secure cookie over https, which a local run doesn't use.
    local = request.host.split(":")[0] in ("127.0.0.1", "localhost")
    return {"httponly": True, "samesite": "Lax", "secure": not local}


def enter(check):
    """Sign in with whichever of accounts.sign_up or accounts.check_password is given."""
    body = request.get_json()
    username, password = (body.get(k) if isinstance(body, dict) else None for k in ("username", "password"))
    if not isinstance(username, str) or not isinstance(password, str):
        abort(400, "Enter a username and password.")
    token = accounts.start_session(check(username, password))
    response = jsonify(ok=True)
    response.set_cookie(COOKIE, token, max_age=accounts.STAY, **cookie_options())
    return response


@app.post("/api/signup")
def sign_up():
    return enter(accounts.sign_up)


@app.post("/api/signin")
def sign_in():
    return enter(accounts.check_password)


@app.post("/api/signout")
def sign_out():
    accounts.end_session(request.cookies.get(COOKIE, ""))
    response = jsonify(ok=True)
    response.delete_cookie(COOKIE, **cookie_options())
    return response


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/state")
def state():
    profile = load_profile()
    return jsonify(
        user=g.user,
        profile=profile,
        terms=[{"code": t["_id"], "name": t["name"]} for t in db.terms.find().sort("_id", -1)],
        campuses=sorted(c for c in db.offerings.distinct("classes.campus", {"term": profile["term"]}) if c),
        majors=MAJORS,
        gradedMajors=[name for name, p in requirements.PROGRAMS.items() if p["needs_c"]],
        checkedMajors=list(requirements.PROGRAMS),
        plan=plan_json(profile),
    )


@app.put("/api/profile")
def save_profile():
    body = request.get_json()
    completed, bad = [], []
    try:
        for text in body["completed"]:
            code = normalize_code(text)
            (completed if code else bad).append(code or text)
        changes = {
            "term": str(body["term"]),
            "campus": str(body["campus"]),
            "major": str(body["major"]),
            "interests": [str(i).strip() for i in body["interests"] if str(i).strip()],
            "completed": sorted(set(completed)),
            "lowGrades": sorted({normalize_code(c) for c in body.get("lowGrades", [])} & set(completed)),
            "daysOff": [int(d) for d in body["daysOff"]],
            "earliest": int(body["earliest"]),
            "latest": int(body["latest"]),
        }
    except (KeyError, TypeError, ValueError):
        abort(400, "Incomplete or invalid preferences.")
    if bad:
        abort(400, f"Not a course code: {', '.join(bad)}. Use the form CS 18000.")
    if changes["major"] and changes["major"] not in MAJORS:
        abort(400, "Choose a major from the list.")
    if changes["earliest"] >= changes["latest"]:
        abort(400, "The earliest time must be before the latest time.")
    db.profiles.update_one({"_id": g.user}, {"$set": changes}, upsert=True)
    return state()


def course_query(q):
    """Match a code ("cs 251"), a subject ("CS") or words from a title."""
    code = re.match(r"^([A-Za-z&]{2,5})\s*(\d{1,5})$", q)
    if code:
        return {"subject": code[1].upper(), "number": {"$regex": f"^{code[2]}"}}
    return {"$or": [
        {"subject": q.upper()},
        {"$and": [{"title": {"$regex": re.escape(w), "$options": "i"}} for w in q.split()]},
    ]}


@app.get("/api/courses")
def course_suggestions():
    """Autofill for completed courses. Covers every term, not just the chosen one."""
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])
    found = db.catalog.find(course_query(q)).sort([("subject", 1), ("number", 1)]).limit(8)
    return jsonify([{"code": c["_id"], "title": c["title"]} for c in found])


@app.get("/api/search")
def search():
    """Search this term's courses, optionally only those that help with one core requirement."""
    profile = load_profile()
    q = request.args.get("q", "").strip()
    key = request.args.get("core", "")
    if not q and not key:
        return jsonify([])
    query = {"term": profile["term"], "classes.campus": on_campus(profile["campus"])} | (course_query(q) if q else {})
    if key:
        result = check_requirements(profile, selected_courses(profile))
        group = next((g for g in result["core"] if g["key"] == key), None) if result else None
        if not group:
            abort(404, "Choose a requirement from the list.")
        ways = [requirements.option_query(part) for option in group["options"] for part in requirements.codes(option)]
        query = {"$and": [query, {"$or": [
            {"code": {"$in": [w for w in ways if isinstance(w, str)]}}, *(w for w in ways if isinstance(w, dict)),
        ]}]}
    found = db.offerings.find(query).sort([("subject", 1), ("number", 1), ("title", 1)]).limit(60)
    return jsonify([summary(c, profile["campus"]) for c in found])


@app.get("/api/recommendations")
def recommendations():
    profile = load_profile()
    base = {"term": profile["term"], "classes.campus": on_campus(profile["campus"])}
    plan = selected_courses(profile)
    needed = check_requirements(profile, plan)
    subjects = {c.split()[0] for c in profile["completed"]}
    if needed:
        subjects |= {o.split()[0] for g in needed["groups"] if g["status"] == "open"
                     for option in g["options"] for o in requirements.codes(option)}
    candidates = {}
    if needed:
        core = {code for g in needed["core"] if g["status"] == "open" for o in g["options"] for code in requirements.codes(o)}
        candidates |= {c["_id"]: c for c in db.offerings.find(base | {"code": {"$in": sorted(core)}})}
    if subjects:
        candidates |= {c["_id"]: c for c in db.offerings.find(base | {"subject": {"$in": sorted(subjects)}})}
    if profile["interests"]:
        text = {"$text": {"$search": " ".join(recommend.words(" ".join(profile["interests"])))}}
        candidates |= {c["_id"]: c for c in db.offerings.find(base | text)}
    # Search shows classes in the other city, but only suggest ones that don't need the trip.
    # Skip ones whose prerequisites, once checked with Purdue, aren't met.
    near = [c for c in candidates.values()
            if prerequisites_met(c, profile) is not False and not (schedule.is_dual(c, profile["campus"]) and "Indianapolis" in schedule.places(c, profile["campus"]))]
    results = recommend.recommend(
        near, profile["interests"], profile["completed"], plan, profile, needed,
    )
    return jsonify([
        summary(r["course"], profile["campus"]) | {"score": r["score"], "reasons": r["reasons"]} for r in results
    ])


@app.post("/api/plan/<course_id>")
def add_course(course_id):
    if not db.offerings.find_one({"_id": course_id}, {"_id": 1}):
        abort(404, "That course is no longer offered.")
    db.profiles.update_one({"_id": g.user}, {"$addToSet": {"selected": course_id}}, upsert=True)
    return jsonify(plan_json(load_profile()))


@app.delete("/api/plan/<course_id>")
def remove_course(course_id):
    db.profiles.update_one({"_id": g.user}, {"$pull": {"selected": course_id}, "$unset": {f"locked.{course_id}": ""}})
    return jsonify(plan_json(load_profile()))


@app.put("/api/choice/<course_id>/<crn>")
def choose_section(course_id, crn):
    """Keep this section in the plan, adding the course if needed."""
    course = db.offerings.find_one({"_id": course_id})
    profile = load_profile()
    offered = {s["crn"] for cls in schedule.classes_for(course, profile["campus"]) for s in cls["sections"]} if course else set()
    if crn not in offered:
        abort(404, "That section is no longer offered on this campus.")
    chosen = schedule.choose(course, profile["locked"].get(course_id, []), crn)
    db.profiles.update_one({"_id": g.user}, {
        "$addToSet": {"selected": course_id}, "$set": {f"locked.{course_id}": chosen},
    }, upsert=True)
    return jsonify(plan_json(load_profile()))


@app.delete("/api/choice/<course_id>/<crn>")
def undo_choice(course_id, crn):
    db.profiles.update_one({"_id": g.user}, {"$pull": {f"locked.{course_id}": crn}})
    return jsonify(plan_json(load_profile()))


@app.get("/api/sections/<course_id>")
def sections(course_id):
    """Every section of a course on the student's campus, and whether it fits the plan."""
    course = db.offerings.find_one({"_id": course_id})
    if not course:
        abort(404, "That course is no longer offered.")
    profile = load_profile()
    return jsonify(sections_json(course, profile))


def sections_json(course, profile):
    locked = profile["locked"].get(course["_id"], [])
    classes = schedule.section_fits(course, selected_courses(profile), profile, locked)
    checked = course.get("checked")
    seats = checked["seats"] if checked else {}
    return {
        "classes": [[s | {"status": status, "reason": reason, "seats": seats.get(s["crn"]), "locked": s["crn"] in locked} for s, status, reason in cls]
                    for cls in classes],
        "checked": checked and {
            "at": checked["at"].replace(tzinfo=timezone.utc).isoformat(),
            "changes": checked["changes"],
            "restrictions": checked["restrictions"],
            "prerequisites": purdue_live.describe(checked["prerequisites"]) if checked["prerequisites"] else "",
            "met": prerequisites_met(course, profile),
        },
    }


def prerequisites_met(course, profile):
    """None unless this course has been checked with Purdue."""
    if not course.get("checked"):
        return None
    return purdue_live.prerequisites_met(course["checked"]["prerequisites"], profile["completed"], profile["lowGrades"])


@app.post("/api/verify/<course_id>")
def verify(course_id):
    """Compare one course with Purdue's own class search. Only runs when the student presses the button."""
    course = db.offerings.find_one({"_id": course_id})
    if not course:
        abort(404, "That course is no longer offered.")
    now = datetime.now(timezone.utc)
    last = course.get("checked")
    if not last or now - last["at"].replace(tzinfo=timezone.utc) > RECHECK:
        try:
            live = purdue_live.fetch(course["term"], course["subject"], course["number"], course["title"])
        except purdue_live.Unavailable:
            return jsonify(error="Purdue's class search isn't responding. Nothing was changed. Try again later."), 502
        others = db.offerings.find({"term": course["term"], "code": course["code"], "_id": {"$ne": course_id}})
        known = {s["crn"] for o in others for cls in o["classes"] for s in cls["sections"]}
        classes, changes = purdue_live.apply(course["classes"], live["sections"], course["title"], known)
        update = {"classes": classes, "checked": {
            "at": now,
            "changes": changes,
            "prerequisites": live["prerequisites"],
            "restrictions": live["restrictions"],
            "seats": {crn: {k: s[k] for k in ("seats", "capacity", "waitlist")} for crn, s in live["sections"].items()},
        }}
        db.offerings.update_one({"_id": course_id}, {"$set": update})
        course |= update
    profile = load_profile()
    return jsonify(sections_json(course, profile) | {"plan": plan_json(profile)})


@app.get("/api/instructors/<subject>/<number>")
def instructors(subject, number):
    key = f"{subject} {number}"
    cached = db.instructors.find_one({"_id": key})
    if not cached:
        cached = {
            "_id": key,
            "history": purdue.instructors_for(subject, number),
            "fetchedAt": datetime.now(timezone.utc),
        }
        db.instructors.replace_one({"_id": key}, cached, upsert=True)
    return jsonify(cached["history"])


@app.errorhandler(accounts.Refused)
def refused(e):
    return jsonify(error=str(e)), e.status


@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(404)
def client_error(e):
    return jsonify(error=e.description), e.code


@app.errorhandler(ServerSelectionTimeoutError)
def no_database(e):
    return jsonify(error="Can't reach the database. Wait a minute, then reload this page."), 503


@app.errorhandler(requests.RequestException)
def no_purdue(e):
    return jsonify(error="Purdue.io isn't responding. Try again in a minute."), 502


if __name__ == "__main__":
    ensure_indexes()
    app.run(host="127.0.0.1", port=5000)

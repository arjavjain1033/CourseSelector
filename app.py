"""Course selector web app. Run with: python app.py"""
import re
from datetime import datetime, timezone

import requests
from flask import Flask, abort, jsonify, request
from pymongo.errors import ServerSelectionTimeoutError

import purdue
import recommend
import requirements
import schedule
from db import db, ensure_indexes
from majors import MAJORS

app = Flask(__name__)

# One local student. Give each user their own _id here if you ever add logins.
PROFILE_ID = "me"
DEFAULTS = {
    "term": None,
    "campus": "PWL",
    "major": "",
    "interests": [],
    "completed": [],
    "daysOff": [],
    "earliest": 0,
    "latest": 24 * 60,
    "selected": [],
}
CODE = re.compile(r"^\s*([A-Za-z&]{2,5})\s*(\d{3}|\d{5})\s*$")


def load_profile():
    profile = DEFAULTS | (db.profiles.find_one({"_id": PROFILE_ID}, {"_id": 0}) or {})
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
    sections = [s for c in course["classes"] if c["campus"] == campus for s in c["sections"]]
    people = {p for s in sections for m in s["meetings"] for p in m["instructors"]}
    return {
        "id": course["_id"],
        **{k: course[k] for k in ("code", "title", "credits", "description", "subject", "number")},
        "types": sorted({s["type"] for s in sections}),
        "instructors": sorted(people),
    }


def selected_courses(profile):
    return list(db.offerings.find({"_id": {"$in": profile["selected"]}, "term": profile["term"]}).sort("code"))


def check_requirements(profile, courses):
    return requirements.audit(profile["major"], profile["completed"], [c["code"] for c in courses])


def requirements_json(profile, courses):
    result = check_requirements(profile, courses)
    if result:
        listed = {code for g in result["groups"] for option in g["options"] for code in requirements.codes(option)}
        titles = db.catalog.find({"_id": {"$in": sorted(listed)}}, {"title": 1})
        result["titles"] = {c["_id"]: c["title"] for c in titles}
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
    return {
        "courses": [summary(c, profile["campus"]) | {"sections": sections.get(c["_id"], [])} for c in courses],
        "credits": sum(c["credits"] for c in courses),
        "problem": problem,
        "requirements": requirements_json(profile, courses),
    }


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/state")
def state():
    profile = load_profile()
    return jsonify(
        profile=profile,
        terms=[{"code": t["_id"], "name": t["name"]} for t in db.terms.find().sort("_id", -1)],
        campuses=sorted(c for c in db.offerings.distinct("classes.campus", {"term": profile["term"]}) if c),
        majors=MAJORS,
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
    db.profiles.update_one({"_id": PROFILE_ID}, {"$set": changes}, upsert=True)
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
    profile = load_profile()
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])
    query = {"term": profile["term"], "classes.campus": profile["campus"]} | course_query(q)
    found = db.offerings.find(query).sort([("subject", 1), ("number", 1), ("title", 1)]).limit(60)
    return jsonify([summary(c, profile["campus"]) for c in found])


@app.get("/api/recommendations")
def recommendations():
    profile = load_profile()
    base = {"term": profile["term"], "classes.campus": profile["campus"]}
    plan = selected_courses(profile)
    needed = check_requirements(profile, plan)
    subjects = {c.split()[0] for c in profile["completed"]}
    if needed:
        subjects |= {o.split()[0] for g in needed["groups"] if g["status"] == "open"
                     for option in g["options"] for o in requirements.codes(option)}
    candidates = {}
    if subjects:
        candidates |= {c["_id"]: c for c in db.offerings.find(base | {"subject": {"$in": sorted(subjects)}})}
    if profile["interests"]:
        text = {"$text": {"$search": " ".join(recommend.words(" ".join(profile["interests"])))}}
        candidates |= {c["_id"]: c for c in db.offerings.find(base | text)}
    results = recommend.recommend(
        candidates.values(), profile["interests"], profile["completed"], plan, profile, needed,
    )
    return jsonify([
        summary(r["course"], profile["campus"]) | {"score": r["score"], "reasons": r["reasons"]} for r in results
    ])


@app.post("/api/plan/<course_id>")
def add_course(course_id):
    if not db.offerings.find_one({"_id": course_id}, {"_id": 1}):
        abort(404, "That course is no longer offered.")
    db.profiles.update_one({"_id": PROFILE_ID}, {"$addToSet": {"selected": course_id}}, upsert=True)
    return jsonify(plan_json(load_profile()))


@app.delete("/api/plan/<course_id>")
def remove_course(course_id):
    db.profiles.update_one({"_id": PROFILE_ID}, {"$pull": {"selected": course_id}})
    return jsonify(plan_json(load_profile()))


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


@app.errorhandler(400)
@app.errorhandler(404)
def client_error(e):
    return jsonify(error=e.description), e.code


@app.errorhandler(ServerSelectionTimeoutError)
def no_database(e):
    return jsonify(error="Can't reach MongoDB. Start it, then reload this page."), 503


@app.errorhandler(requests.RequestException)
def no_purdue(e):
    return jsonify(error="Purdue.io isn't responding. Try again in a minute."), 502


if __name__ == "__main__":
    ensure_indexes()
    app.run(host="127.0.0.1", port=5000)

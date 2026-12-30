"""Plan My Course web app. Run with: python app.py"""
import json
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests
from flask import Flask, Response, abort, g, jsonify, request
from pymongo.errors import ServerSelectionTimeoutError

import accounts
import autoplot
import challenge
import colleges
import mailer
import progression
import purdue
import ratings
import purdue_live
import recommend
import requirements
import rewards
import roadmap
import schedule
import transcript
from core import audit_core
from db import db, ensure_indexes
from majors import MAJORS

app = Flask(__name__)

COOKIE = "session"
OPEN = {"index", "privacy", "static", "sign_in", "sign_up", "sign_out", "forgot", "reset"}  # everything else needs an account
DEFAULTS = {
    "start": None,  # the student's first fall or spring, such as 202710 for fall 2026
    "graduate": None,  # the last semester; None is four years after the first
    "fast": False,  # graduate as soon as possible: full semesters, and nothing left for later
    "summersOff": True,
    "maxCredits": None,  # the most credits a semester a student with limited funds can take
    "term": None,  # the semester that's open. Course ids start with their term, so each semester has its own plan.
    "campus": "PWL",
    "major": "",
    "interests": [],
    "completed": [],
    "lowGrades": [],  # completed with a grade below C
    "taken": {},  # when a completed course was taken: {code: term, or "credit" for AP and transfer}
    "hours": {},  # credits earned for completed courses, from a transcript: {code: credits}
    "otherCredits": [],  # credit without a course number, such as HIST 1XXXX: [{code, title, credits}]
    "auto": True,  # auto plot: name a course for every open place in the degree plan
    "daysOff": [],
    "earliest": 0,
    "latest": 24 * 60,
    "selected": [],
    "locked": {},  # sections the student chose: {lock_key(course): [crn]}
    "placed": {},  # the sections last shown, so changing one course leaves the others alone: {lock_key(course): [crn]}
    "unoutlined": [],  # suggested courses the student took out of the week's outlines: [course id]
    "versions": {},  # a semester's saved schedules: {term: {"open": id, "list": [{id, name, courses, locked, placed}]}}. The open one lives in the fields above.
    "beat": {},  # semesters whose schedule beat a number: {term: {"target": n, "week": what the schedule was}}
    "rewards": True,  # whether scores, challenges and accessories are shown
    "earned": [],  # each beaten number and met challenge, once a semester: ["202720:70", "202720:friday"]. Each is worth a roll.
    "helped": {},  # what the optimizer did for a semester, which can't be earned there any more: {term: ["score", challenge key]}
    "accessories": [],  # what the student has rolled
    "awards": [],  # accessories earned by a feat, kept for good
    "wearing": {},  # {place: accessory}
    "professors": {},  # who teaches it, as the student says: {course id, or "202610-CS 18000" for a finished one: name}
}
RECHECK = timedelta(minutes=1)  # pressing the button again sooner shows the last answer
GENERIC = re.compile(r"[A-Z&]{2,5} \dX{2,4}")
CODE = re.compile(r"^\s*([A-Za-z&]{2,5})\s*(\d{3}|\d{5})\s*$")


def load_profile():
    profile = DEFAULTS | (db.profiles.find_one({"_id": g.user}, {"_id": 0}) or {})
    now = roadmap.current_term()
    if profile["start"] not in roadmap.starts(now):
        profile["start"] = roadmap.guess_start(now, profile["completed"])
    if profile["graduate"] not in roadmap.graduations(profile["start"], now, not profile["summersOff"]):
        profile["graduate"] = None
    semesters = terms_of(profile)
    if profile["term"] not in semesters:
        profile["term"] = next((t for t in semesters if t >= now), semesters[-1])
    return profile


def terms_of(profile):
    """The student's semesters. Summers with a course in them stay, even with summers off."""
    end = profile["graduate"] or roadmap.usual_end(profile["start"], roadmap.current_term())
    used = {i[:6] for i in profile["selected"]} | set(profile["taken"].values())
    return roadmap.plan_terms(profile["start"], end, not profile["summersOff"], used)


def stand_in(term):
    """The term whose classes we show for this one; the same term once it's published."""
    if "synced" not in g:
        g.synced = [t["_id"] for t in db.terms.find({}, {"_id": 1})]
    return roadmap.stand_in(term, g.synced)


def as_planned(course, term):
    """A course under its id in the student's plan. `course["term"]` stays the term its classes are from."""
    return course | {"_id": f"{term}-{course['_id'].split('-', 1)[1]}"}


def is_estimate(course):
    return not course["_id"].startswith(f"{course['term']}-")


def lock_key(course):
    """Where a course's chosen sections are kept. Sections of a stand-in term are kept apart, because
    the same CRN can mean something else once the real term is out."""
    return f"{course['_id']}@{course['term']}" if is_estimate(course) else course["_id"]


def locks(profile, course):
    return profile["locked"].get(lock_key(course), [])


def in_term(profile, course_id):
    """The profile as if this course's semester were the open one."""
    term = course_id.partition("-")[0]
    if term not in terms_of(profile):
        abort(404, "That semester isn't in your plan.")
    return profile | {"term": term}


def find_course(course_id):
    term, _, rest = course_id.partition("-")
    course = db.offerings.find_one({"_id": f"{stand_in(term)}-{rest}"})
    return course and as_planned(course, term)


def find_offerings(term, query):
    """This term's courses that match a query, as a list."""
    return [as_planned(c, term) for c in db.offerings.find({"term": stand_in(term)} | query)]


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
    """The open semester's courses, limited to any sections the student chose."""
    source = stand_in(profile["term"])
    if not any(i.startswith(f"{profile['term']}-") for i in profile["selected"]):
        return []
    ids = [f"{source}-{i.split('-', 1)[1]}" for i in profile["selected"] if i.startswith(f"{profile['term']}-")]
    found = sorted(find_offerings(profile["term"], {"_id": {"$in": ids}}), key=lambda c: c["code"])
    return [schedule.keep(c, locks(profile, c)) | {"placed": profile["placed"].get(lock_key(c), [])} for c in found]


def stay_put(profile, moving=None):
    """Remember where a semester's sections are before a change, except for the course that's `moving`."""
    courses = selected_courses(profile)
    try:
        built = schedule.build(courses, profile)
    except schedule.TooManySteps:
        built = None
    if built:
        kept = {f"placed.{lock_key(c)}": [s["crn"] for s in built[c["_id"]]] for c in courses if c["_id"] != moving}
        if kept:
            db.profiles.update_one({"_id": g.user}, {"$set": kept})
    if moving:
        db.profiles.update_one({"_id": g.user}, {"$unset": {f"placed.{k}": "" for k in (moving, f"{moving}@{stand_in(moving[:6])}")}})


def chosen_courses(profile):
    """{semester number: [{id, code, title, credits}]} for every course in the plan."""
    semesters = terms_of(profile)
    wanted = {i: f"{stand_in(i.split('-', 1)[0])}-{i.split('-', 1)[1]}" for i in profile["selected"] if i[:6] in semesters}
    found = {c["_id"]: c for c in db.offerings.find({"_id": {"$in": list(wanted.values())}}, {"code": 1, "title": 1, "credits": 1})}
    chosen = {n: [] for n in range(1, len(semesters) + 1)}
    for i, source in wanted.items():
        if source in found:
            chosen[semesters.index(i[:6]) + 1].append({**found[source], "id": i})
    return {n: sorted(listed, key=lambda c: c["code"]) for n, listed in chosen.items()}


tables = {}  # course facts for auto plot, kept for ten minutes because they take a second to load


def course_table(profile):
    campus = profile["campus"]
    seasons = {t[4:] for t in terms_of(profile)} | {"10", "20"}
    terms = sorted({t for t in (stand_in(f"9999{s}") for s in seasons) if t})
    key = (campus, *terms)
    kept = tables.get(key)
    if not kept or time.monotonic() - kept[0] > 600:
        found = db.offerings.aggregate([
            {"$match": {"term": {"$in": terms}, "classes.campus": campus}},
            {"$project": {"code": 1, "title": 1, "subjectName": 1, "credits": 1, "level": 1, "term": 1,
                          "prerequisites": "$checked.prerequisites",
                          "classes": {"$map": {"input": "$classes", "as": "c",
                                               "in": {"campus": "$$c.campus", "types": "$$c.sections.type"}}}}},
        ])
        kept = tables[key] = (time.monotonic(), autoplot.course_table(found, campus))
    return kept[1]


plots = {}  # recent suggestions, because one click asks for the same ones several times


def suggest(profile, result, chosen, ahead, credits, seasons, titles, pace):
    chosen = {n: [c["code"] for c in listed] for n, listed in chosen.items()}
    planned = [c for listed in chosen.values() for c in listed]
    auto = None
    if profile["auto"]:
        def check(more):
            found = requirements.audit(profile["major"], profile["completed"], [*planned, *more], profile["lowGrades"])
            return found or {"major": "", "groups": [], "retake": [], "college": "",
                             "core": [i for i in audit_core([], profile["completed"], [*planned, *more]) if i["university"]]}
        auto = {"table": course_table(profile), "check": check, "usual": MAJORS.get(profile["major"], [])}
    key = json.dumps([profile[k] for k in ("major", "completed", "lowGrades", "interests", "auto", "campus")]
                     + [chosen, ahead, credits, sorted(seasons), pace, other_credits(profile)], sort_keys=True) + str(id(auto and auto["table"]))
    if key not in plots:
        if len(plots) >= 100:
            plots.clear()
        plots[key] = roadmap.suggest(result, profile["completed"], chosen, ahead, credits, seasons, profile["interests"], titles, auto, pace, other_credits(profile))
    return plots[key]


def audit_plan(profile, chosen):
    """The student's requirements, counting every semester they've planned."""
    planned = [c["code"] for listed in chosen.values() for c in listed]
    return requirements.audit(profile["major"], profile["completed"], planned, profile["lowGrades"])


def degree_plan(profile):
    """What each semester holds and what's suggested for it."""
    chosen = chosen_courses(profile)
    result = audit_plan(profile, chosen)
    semesters = terms_of(profile)
    now = roadmap.current_term()
    ahead = next((n for n, term in enumerate(semesters, 1) if term >= now), len(semesters) + 1)
    codes = {c for group in (result["groups"] + result["core"] if result else []) if len(group["options"]) <= 60
             for o in group["options"] for c in requirements.codes(o)}
    codes |= {*profile["completed"], "ENGL 10600", "COM 11400", "COM 21700"}
    credits, seasons = {}, {}
    for c in db.offerings.find({"code": {"$in": sorted(codes)}, "classes.campus": on_campus(profile["campus"])},
                               {"code": 1, "credits": 1, "term": 1}):
        credits[c["code"]] = max(c["credits"] or 0, credits.get(c["code"], 0))
        seasons.setdefault(c["code"], set()).add(c["term"][4:])
    credits = {code: n for code, n in colleges.HOURS.items() if code in codes} | {code: n for code, n in credits.items() if n}
    credits |= {code: n for code, n in profile["hours"].items() if code in profile["completed"]}
    credits |= {c["code"]: c["credits"] for listed in chosen.values() for c in listed}
    if not (stand_in("999910") and stand_in("999920")):
        seasons = {code: found & {"30"} for code, found in seasons.items()}  # with only fall or spring loaded, we can't tell what the other one offers
    titles = {c["_id"]: c["title"] for c in db.catalog.find({"_id": {"$in": sorted(codes)}}, {"title": 1})}
    earned = other_credits(profile) + sum(credits.get(c, roadmap.CREDITS) for c in profile["completed"])
    pace = roadmap.make_pace(semesters, ahead, earned, profile["fast"], profile["maxCredits"], result["credits"] if result else roadmap.DEGREE)
    suggested, unplaced = suggest(profile, result, chosen, ahead, credits, seasons, titles, pace)
    if profile["auto"]:
        table = course_table(profile)
        for item in (i for items in suggested.values() for i in items if i["code"] in table):
            titles.setdefault(item["code"], table[item["code"]]["title"])
            credits.setdefault(item["code"], table[item["code"]]["credits"] or roadmap.CREDITS)
    return {"chosen": chosen, "result": result, "terms": semesters, "ahead": ahead, "credits": credits,
            "titles": titles, "suggested": suggested, "unplaced": unplaced, "pace": pace, "missing": missing_credits(profile, chosen, suggested, credits, result["credits"] if result else roadmap.DEGREE)}


def other_credits(profile):
    return sum(c["credits"] for c in profile["otherCredits"])


def missing_credits(profile, chosen, suggested, credits, degree):
    """How far the plan is from a degree's credits. One or two is only rounding."""
    codes = {*profile["completed"], *(c["code"] for listed in chosen.values() for c in listed)}
    codes = [*codes, *(i["code"] for items in suggested.values() for i in items)]
    left = degree - other_credits(profile) - sum(credits.get(c, roadmap.CREDITS) for c in codes)
    return math.ceil(left) if left >= roadmap.CREDITS else 0


def fits(plan):
    return not plan["unplaced"] and not plan["missing"]


def outcome(profile, plan):
    """When this plan finishes the degree, or the first graduation date that would."""
    last = max((n for n in plan["suggested"] if plan["suggested"][n] or plan["chosen"][n]), default=0)
    now = roadmap.current_term()
    finish = later = None
    if fits(plan):
        finish = plan["terms"][last - 1] if last else None
    else:
        needed = (plan["result"]["credits"] if plan["result"] else roadmap.DEGREE) - roadmap.CREDITS - other_credits(profile) - sum(plan["credits"].get(c, roadmap.CREDITS) for c in profile["completed"])
        for term in roadmap.graduations(profile["start"], now, not profile["summersOff"]):
            longer = profile | {"graduate": term}
            most = roadmap.make_pace(terms_of(longer), cap=profile["maxCredits"])["most"]
            if term <= plan["terms"][-1] or sum(most[n] for n in most if n >= plan["ahead"]) < needed:
                continue  # too few credits, whatever the courses are
            if fits(degree_plan(longer)):
                later = term
                break
    name = lambda t: t and {"code": t, "name": roadmap.term_name(t)}
    return {"finish": name(finish), "later": name(later), "missing": plan["missing"],
            "unplaced": [i["code"] or i["name"] for i in plan["unplaced"]]}


def by_then(profile, years):
    """(the profile as it should be when the open semester starts, {code: item} suggested for that semester)."""
    number = years["terms"].index(profile["term"]) + 1
    before = {c["code"] for n in range(1, number) for c in years["chosen"][n]}
    before |= {i["code"] for n in range(1, number) for i in years["suggested"][n] if i["code"]}
    passed = [c for c in profile["completed"] if c not in before]  # a planned retake replaces the low grade
    low = [c for c in profile["lowGrades"] if c not in before]
    return (profile | {"completed": sorted({*passed, *before}), "lowGrades": low},
            {i["code"]: i for i in years["suggested"][number] if i["code"]})


def sooner(profile, years):
    """{code: item} for later top picks that could be taken in the open semester instead."""
    if not profile["auto"]:
        return {}
    table = course_table(profile)
    number = years["terms"].index(profile["term"]) + 1
    found = {}
    for n in range(number + 1, len(years["terms"]) + 1):
        for item in years["suggested"][n]:
            if item.get("pick") and item["target"] <= years["pace"]["stage"][number] and item["code"] in table and autoplot.ready(
                    item["code"], profile["major"], table, set(profile["completed"])):
                when = roadmap.term_name(years["terms"][n - 1])
                found[item["code"]] = item | {"why": [*item["why"], f"Planned for {when}, but you could take it now"]}
            if len(found) == 4:
                return found
    return found


def flags(course, profile, important, suggested):
    """How the page marks a course: gold for important ones, blue for auto plot's top picks."""
    item = suggested.get(course["code"], {})
    why = why_important(course, profile, important)
    if item.get("before") and not item.get("pick") and prerequisites_met(course, profile) is not False:
        why = f"{why or 'Your degree guide needs it by now.'} Take it before {', '.join(item['before'][:4])}."
    return {"important": why, "pick": {"name": item["name"], "why": item["why"]} if item.get("pick") else None}


def important_courses(profile, needed):
    """{code: why} for the courses to take next in the student's major."""
    if not needed:
        return {}
    wanted = sorted({c for g, listed, _ in progression.required(needed) if g["status"] == "open" for c in listed})
    offered = db.offerings.distinct("code", {
        "term": stand_in(profile["term"]), "classes.campus": on_campus(profile["campus"]), "code": {"$in": wanted}})
    return progression.important(needed, profile["completed"], set(offered), spring=str(profile["term"]).endswith("20"))


def why_important(course, profile, important):
    """Purdue's own prerequisites, once checked, overrule the guide's."""
    return important.get(course["code"]) if prerequisites_met(course, profile) is not False else None


def requirements_json(result):
    if result:
        listed = {code for g in result["groups"] for option in g["options"] for code in requirements.codes(option)}
        listed |= {code for g in result["core"] for code in g["courses"]}
        titles = db.catalog.find({"_id": {"$in": sorted(listed)}}, {"title": 1})
        result["titles"] = {c["_id"]: c["title"] for c in titles}
        # "Any course outside engineering" is said in the note; fifty subjects would only be noise.
        result["groups"] = [g | {"options": []} if g.get("broad") else g for g in result["groups"]]
        # Some core lists run to hundreds of courses. The page browses those through /api/search.
        result["core"] = [g | {"options": g["options"] if len(g["options"]) <= 20 else [], "count": len(g["options"])}
                          for g in result["core"]]
    return result


def timetable(profile, courses):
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
        locked = locks(profile, course)
        return [s | {"locked": s["crn"] in locked} for s in sections.get(course["_id"], [])]

    return {
        "courses": [summary(c, profile["campus"]) | {"sections": picked(c)} for c in courses],
        "credits": sum(c["credits"] for c in courses),
        "problem": problem,
    }


def plan_json(profile):
    courses = selected_courses(profile)
    return timetable(profile, courses) | {"requirements": requirements_json(audit_plan(profile, chosen_courses(profile)))}


def semester_json(profile):
    """Which semester is open, and where its classes come from."""
    semesters = terms_of(profile)
    source = stand_in(profile["term"])
    return {
        "term": profile["term"],
        "name": roadmap.term_name(profile["term"]),
        "year": roadmap.years_of(semesters)[semesters.index(profile["term"])],
        "past": profile["term"] < roadmap.current_term(),
        "source": source and roadmap.term_name(source),
        "estimate": source != profile["term"],
        "terms": [{"code": t, "name": roadmap.term_name(t), "over": t < roadmap.current_term()} for t in semesters],
    }


def named(terms):
    return [{"code": t, "name": roadmap.term_name(t)} for t in terms]


def finished_terms(start, end):
    """Every semester that's over, summers too, for saying when a course was taken."""
    now = roadmap.current_term()
    return [t for t in roadmap.plan_terms(start, end or roadmap.usual_end(start, now), True) if t < now]


def goals_json(profile):
    """The choices for the first and last semester, and what depends on them."""
    now, start = roadmap.current_term(), profile["start"]
    year = int(start[:4])
    return {
        "starts": named(roadmap.starts(now)),
        "graduations": named(roadmap.graduations(start, now, not profile["summersOff"])),
        "usual": roadmap.term_name(roadmap.usual_end(start, now)),
        "usualIsFour": roadmap.usual_end(start, now) == roadmap.terms_from(start)[-1],
        "over": named(finished_terms(start, profile["graduate"])),
        "summerClasses": bool(stand_in("999930")),
        # A student normally follows the catalog of the year they start.
        "catalog": f"{year - 1}-{year}",
        "guides": requirements.PROGRAMS.get(profile["major"], requirements.UNLISTED)["catalog"],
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


def typed(*fields):
    """The text fields of a form."""
    body = request.get_json()
    values = [body.get(k) if isinstance(body, dict) else None for k in fields]
    if not all(isinstance(v, str) and v for v in values):
        abort(400, "Fill in every box.")
    return values


def enter(user):
    """Sign this account in."""
    token = accounts.start_session(user)
    response = jsonify(ok=True)
    response.set_cookie(COOKIE, token, max_age=accounts.STAY, **cookie_options())
    return response


@app.post("/api/signup")
def sign_up():
    return enter(accounts.sign_up(*typed("username", "email", "password")))


@app.post("/api/signin")
def sign_in():
    return enter(accounts.check_password(*typed("email", "password")))


def site():
    """This site's address for links in emails. The request's own Host can be faked, so it's only used locally."""
    hosted = os.environ.get("SITE_URL") or os.environ.get("VERCEL_PROJECT_PRODUCTION_URL")
    if hosted:
        return (hosted if "://" in hosted else f"https://{hosted}").rstrip("/")
    return f"http://{request.host}" if request.host.split(":")[0] in ("127.0.0.1", "localhost") else None


@app.post("/api/forgot")
def forgot():
    """Email a reset link. The answer is the same whether or not the account exists."""
    email, = typed("email")
    address = site()
    if not mailer.ready() or not address:
        abort(503, "This site can't send email yet, so passwords can't be reset.")
    found = accounts.start_reset(email)
    if found:
        to, token = found
        # After the #, so the secret never reaches server logs.
        mailer.send(to, "Reset your Plan My Course password", f"""Someone asked to reset the password for your Plan My Course account.

Choose a new password here:
{address}/#reset={token}

The link works once, for 30 minutes. If this wasn't you, ignore this email and nothing will change.
""")
    return jsonify(ok=True)


@app.post("/api/reset")
def reset():
    return enter(accounts.finish_reset(*typed("token", "password")))


@app.put("/api/email")
def change_email():
    accounts.set_email(g.user, *typed("email", "password"))
    return jsonify(email=accounts.names(g.user)[0])


@app.post("/api/signout")
def sign_out():
    accounts.end_session(request.cookies.get(COOKIE, ""))
    response = jsonify(ok=True)
    response.delete_cookie(COOKIE, **cookie_options())
    return response


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/privacy")
def privacy():
    return app.send_static_file("privacy.html")


@app.get("/api/state")
def state():
    profile = load_profile()
    email, username = accounts.names(g.user)
    return jsonify(
        email=email,
        username=username,
        visitor=accounts.visitor(g.user),
        profile=profile,
        semester=semester_json(profile),
        goals=goals_json(profile),
        campuses=sorted(c for c in db.offerings.distinct("classes.campus", {"term": stand_in(profile["term"])}) if c),
        majors=MAJORS,
        languages=list(autoplot.LANGUAGES),
        rewards=rewards_json(profile),
        gradedMajors=[name for name, p in requirements.PROGRAMS.items() if p["needs_c"]],
        checkedMajors={name: p["college"] for name, p in requirements.PROGRAMS.items()},
        plan=plan_json(profile),
    )


def mark_links(profile, semesters, earlier):
    """Give every course `before`: the courses in the plan that need it, however either one got there."""
    table = course_table(profile)
    placed = [(0, True, c) for c in earlier]
    for n, s in enumerate(semesters, 1):
        placed += [(n, True, c) for c in s["done"]]
        placed += [(n, False, c) for kind in ("chosen", "suggested") for c in s[kind] if c["code"]]
    needed = {}
    for _, _, c in placed:
        checked = table.get(c["code"], {}).get("prerequisites") or []  # if someone checked it with Purdue
        needed[c["code"]] = set().union(*autoplot.needs(c["code"], profile["major"], table), {r["code"] for r in checked}) - {c["code"]}
    for n, taken, c in placed:
        # A course that's already done didn't wait for one that comes after it.
        c["before"] = list(dict.fromkeys(later["code"] for m, done, later in placed
                                         if c["code"] in needed[later["code"]] and (taken or not done or m > n)))


def firm_courses(result):
    """(courses filling a place the major names, courses that could fill one that's open).

    A place with a long list, a range or nearly any course is an elective, so it isn't one of these."""
    firm = [i for i in (result["groups"] if result else []) if not autoplot.is_elective(i)]
    return ({c for i in firm for c in i["courses"]},
            {c for i in firm if i["status"] == "open" for o in i["options"] for c in requirements.codes(o)})


@app.get("/api/years")
def years():
    """The degree plan page: every semester with finished, chosen and suggested courses."""
    profile = load_profile()
    data = degree_plan(profile)
    result, titles, credits = data["result"], data["titles"], data["credits"]
    titles |= {c["_id"]: c["title"] for c in db.catalog.find({"_id": {"$in": [
        i["code"] for n in data["suggested"].values() for i in n if i["code"] and i["code"] not in titles]}}, {"title": 1})}
    taken = {c["code"] for listed in data["chosen"].values() for c in listed}
    finished = [c for c in profile["completed"] if c not in taken]
    credit = [c for c in finished if profile["taken"].get(c) == "credit"]
    when = {c: data["terms"].index(t) + 1 for c, t in profile["taken"].items() if t in data["terms"]}
    past = roadmap.place_completed(profile["major"], [c for c in finished if c not in credit], data["ahead"] - 1, when, data["pace"])

    filling, could_fill = firm_courses(result)

    def suggestion(item):
        code = item["code"]
        if code:
            return {"code": code, "title": titles.get(code, item["name"]), "or": item["or"], "credits": credits.get(code, roadmap.CREDITS),
                    "pick": item["name"] if item.get("pick") else None, "why": item.get("why", []), "before": item.get("before", []),
                    "required": code in could_fill and not item.get("pick")}
        return {"code": None, "title": item["name"], "note": item["note"], "count": len(item["options"]), "idea": item["idea"],
                "ideaTitle": titles.get(item["idea"]), "credits": roadmap.CREDITS}

    semesters = []
    numbers = roadmap.years_of(data["terms"])
    for n, term in enumerate(data["terms"], 1):
        done = [{"code": c, "title": titles.get(c, ""), "credits": credits.get(c, roadmap.CREDITS), "required": c in filling} for c in past.get(n, [])]
        chosen = [{k: c[k] for k in ("id", "code", "title", "credits")} | {"required": c["code"] in filling} for c in data["chosen"][n]]
        suggested = [suggestion(i) for i in data["suggested"][n]]
        semesters.append({
            "term": term, "name": roadmap.term_name(term), "year": numbers[n - 1], "past": n < data["ahead"], "next": n == data["ahead"],
            "beat": profile["beat"][term]["target"] if profile["rewards"] and term in profile["beat"] and profile["beat"][term]["week"] == fingerprint(profile, term) else None,
            "done": done, "chosen": chosen, "suggested": suggested,
            "credits": sum(c["credits"] for c in [*done, *chosen, *suggested]),
        })
    earlier = [{"code": c, "title": titles.get(c, ""), "credits": credits.get(c, roadmap.CREDITS)} for c in [*credit, *([] if past else (c for c in finished if c not in credit))]]
    mark_links(profile, semesters, earlier)
    # Course ids don't say which course they are, so look up the ones the plan leaves out.
    outside = {f"{stand_in(i[:6])}-{i.split('-', 1)[1]}" for i in profile["selected"] if i[:6] not in data["terms"]}
    return jsonify(
        semesters=semesters,
        otherCredits=profile["otherCredits"],
        earlier=earlier,
        credit=credit,
        before=[] if past else [c for c in finished if c not in credit],  # finished before the first semester
        guessed=bool(past) and any(c not in when for c in finished if c not in credit),
        outcome=outcome(profile, data),
        outside=sorted(db.offerings.distinct("code", {"_id": {"$in": sorted(outside)}})),
        checked=bool(result and result["checked"]),
    )


@app.put("/api/semester/<term>")
def open_semester(term):
    """Open another semester in the scheduler."""
    if term not in terms_of(load_profile()):
        abort(404, "That semester isn't in your plan.")
    db.profiles.update_one({"_id": g.user}, {"$set": {"term": term}}, upsert=True)
    return state()


@app.put("/api/profile")
def save_profile():
    body = request.get_json()
    completed, bad = [], []
    try:
        for text in body["completed"]:
            code = normalize_code(text)
            (completed if code else bad).append(code or text)
        changes = {
            "start": str(body["start"]),
            "graduate": str(body.get("graduate") or "") or None,
            "fast": bool(body.get("fast", False)),
            "summersOff": bool(body.get("summersOff", True)),
            "maxCredits": int(body["maxCredits"]) if body.get("maxCredits") is not None else None,
            "campus": str(body["campus"]),
            "major": str(body["major"]),
            "interests": [str(i).strip() for i in body["interests"] if str(i).strip()],
            "completed": sorted(set(completed)),
            "auto": bool(body.get("auto", True)),
            "taken": {normalize_code(c): str(t) for c, t in body.get("taken", {}).items()},
            "hours": {normalize_code(c): float(n) for c, n in body.get("hours", {}).items()},
            "otherCredits": [{"code": str(c["code"]), "title": str(c["title"])[:100], "credits": float(c["credits"])}
                             for c in body.get("otherCredits", [])],
            "lowGrades": sorted({normalize_code(c) for c in body.get("lowGrades", [])} & set(completed)),
            "daysOff": [int(d) for d in body["daysOff"]],
            "earliest": int(body["earliest"]),
            "latest": int(body["latest"]),
        }
    except (AttributeError, KeyError, TypeError, ValueError):
        abort(400, "Incomplete or invalid preferences.")
    if bad:
        abort(400, f"Not a course code: {', '.join(bad)}. Use the form CS 18000.")
    changes["hours"] = {c: n for c, n in changes["hours"].items() if c in completed}
    if not all(0 <= n <= 20 for n in [*changes["hours"].values(), *(c["credits"] for c in changes["otherCredits"])]) \
            or len(changes["otherCredits"]) > 60 or not all(GENERIC.fullmatch(c["code"]) for c in changes["otherCredits"]):
        abort(400, "Those transfer credits don't look right.")
    if changes["major"] and changes["major"] not in MAJORS:
        abort(400, "Choose a major from the list.")
    if changes["start"] not in roadmap.starts(roadmap.current_term()):
        abort(400, "Choose a first semester from the list.")
    if changes["maxCredits"] is not None and not roadmap.LEAST_CAP <= changes["maxCredits"] <= roadmap.MOST:
        abort(400, f"Choose a credit limit from {roadmap.LEAST_CAP} to {roadmap.MOST}.")
    # Moving the first semester, or taking summers off, can rule out the graduation date.
    if changes["graduate"] not in roadmap.graduations(changes["start"], roadmap.current_term(), not changes["summersOff"]):
        changes["graduate"] = None
    # Only courses still listed, in semesters that are over. Others go back to being placed by the guide.
    over = {*finished_terms(changes["start"], changes["graduate"]), "credit"}
    changes["taken"] = {c: t for c, t in changes["taken"].items() if c in completed and t in over}
    if changes["earliest"] >= changes["latest"]:
        abort(400, "The earliest time must be before the latest time.")
    db.profiles.update_one({"_id": g.user}, {"$set": changes}, upsert=True)
    return state()


@app.post("/api/transcript")
def read_transcript():
    """Find courses in a pasted or printed transcript, for the student to check. Saves nothing."""
    if request.mimetype == "application/pdf":
        if (request.content_length or 0) > 4_000_000:  # the host refuses more than 4.5 MB
            abort(400, "That file is too big. A transcript PDF is usually under 1 MB.")
        try:
            text = transcript.from_pdf(request.get_data())
        except ValueError as e:
            abort(400, str(e))
    else:
        text, = typed("text")
    if len(text) > 100_000:
        abort(400, "That's too much text. Paste only the course tables.")
    found = transcript.read(text)
    names = {c["_id"]: c["title"] for c in db.catalog.find({"_id": {"$in": [c["code"] for c in found["courses"]]}}, {"title": 1})}
    for c in found["courses"]:
        c["title"] = names.get(c["code"], c["title"])
    return jsonify(found)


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
    query = {"term": stand_in(profile["term"]), "classes.campus": on_campus(profile["campus"])} | (course_query(q) if q else {})
    years = degree_plan(profile)
    result = years["result"]
    if key:
        group = next((g for g in result["core"] if g["key"] == key), None) if result else None
        if not group:
            abort(404, "Choose a requirement from the list.")
        ways = [requirements.option_query(part) for option in group["options"] for part in requirements.codes(option)]
        query = {"$and": [query, {"$or": [
            {"code": {"$in": [w for w in ways if isinstance(w, str)]}}, *(w for w in ways if isinstance(w, dict)),
        ]}]}
    found = db.offerings.find(query).sort([("subject", 1), ("number", 1), ("title", 1)]).limit(60)
    profile, suggested = by_then(profile, years)
    suggested = sooner(profile, years) | suggested
    important = important_courses(profile, audit_plan(profile, years["chosen"]))
    return jsonify([summary(as_planned(c, profile["term"]), profile["campus"]) | flags(c, profile, important, suggested)
                    for c in found])


@app.get("/api/recommendations")
def recommendations():
    profile = load_profile()
    base = {"classes.campus": on_campus(profile["campus"])}
    plan = selected_courses(profile)
    years = degree_plan(profile)
    profile, suggested = by_then(profile, years)
    needed = audit_plan(profile, years["chosen"])
    subjects = {c.split()[0] for c in profile["completed"]}
    if needed:
        subjects |= {o.split()[0] for g in needed["groups"] if g["status"] == "open" and not g.get("broad")
                     for option in g["options"] for o in requirements.codes(option)}
    candidates = {}
    if needed:
        core = {code for g in needed["core"] if g["status"] == "open" for o in g["options"] for code in requirements.codes(o)}
        candidates |= {c["_id"]: c for c in find_offerings(profile["term"], base | {"code": {"$in": sorted(core)}})}
    if suggested:
        candidates |= {c["_id"]: c for c in find_offerings(profile["term"], base | {"code": {"$in": sorted(suggested)}})}
    if subjects:
        candidates |= {c["_id"]: c for c in find_offerings(profile["term"], base | {"subject": {"$in": sorted(subjects)}})}
    if profile["interests"]:
        text = {"$text": {"$search": " ".join(recommend.words(" ".join(profile["interests"])))}}
        candidates |= {c["_id"]: c for c in find_offerings(profile["term"], base | text)}
    # Search shows classes in the other city, but only suggest ones that don't need the trip.
    # Skip ones whose prerequisites, once checked with Purdue, aren't met.
    # Nor ones the degree plan has later, because something they build on isn't done by now.
    guide = progression.GUIDES.get(profile["major"], {})
    done = set(profile["completed"])
    early = {i["code"] for n in years["suggested"] if years["terms"][n - 1] > profile["term"] for i in years["suggested"][n]
             if i["code"] and not all(done & set(need) for need in guide.get(i["code"], {}).get("needs", ()))}
    elsewhere = early | {c["code"] for listed in years["chosen"].values() for c in listed}
    later = sooner(profile, years)
    for c in find_offerings(profile["term"], base | {"code": {"$in": sorted(later)}}):
        candidates[c["_id"]] = c
    flagged = later | suggested
    near = [c for c in candidates.values()
            if c["code"] not in elsewhere and prerequisites_met(c, profile) is not False and not (schedule.is_dual(c, profile["campus"]) and "Indianapolis" in schedule.places(c, profile["campus"]))]
    important = important_courses(profile, needed)
    results = recommend.recommend(
        near, profile["interests"], profile["completed"], plan, profile, needed, important={*important, *(c for c, i in suggested.items() if not i.get("pick"))},
        picks=[*(c for c, i in suggested.items() if i.get("pick")), *later],
    )
    return jsonify([
        summary(r["course"], profile["campus"]) | {
            "score": r["score"], **flags(r["course"], profile, important, flagged),
            "reasons": ["In your degree plan for this semester"] * (r["course"]["code"] in suggested) + r["reasons"],
        } for r in results
    ])


@app.get("/api/outline")
def outline():
    """Auto plot's suggestions for the open semester, in sections that fit around the plan as it stands. Saves nothing."""
    return jsonify(outline_json(load_profile()))


@app.put("/api/outline/<course_id>")
def set_outline(course_id):
    """Take a suggestion out of the week's outlines, or put it back, and fit the others again."""
    shown = (request.get_json(silent=True) or {}).get("shown")
    if not isinstance(shown, bool):
        abort(400, "Say whether to show it.")
    if not shown and not find_course(course_id):
        abort(404, "That course is no longer offered.")
    db.profiles.update_one({"_id": g.user}, {"$pull" if shown else "$addToSet": {"unoutlined": course_id}}, upsert=True)
    return jsonify(outline_json(load_profile()))


def outline_json(profile, suggested=None):
    empty = {"term": profile["term"], "courses": [], "left": [], "removed": []}
    if not profile["auto"]:
        return empty
    plan = selected_courses(profile)
    try:
        now = schedule.build(plan, profile)
    except schedule.TooManySteps:
        now = None
    ideas = (suggested_courses(profile) if suggested is None else suggested).get(profile["term"], []) if now is not None else []
    empty["removed"] = [{"id": i["id"], "code": i["code"]} for i in ideas if i["id"] in profile["unoutlined"]]
    ideas = [i for i in ideas if i["id"] not in profile["unoutlined"]]
    if not ideas:
        return empty
    # Nothing already in the plan moves to make room.
    held = [schedule.keep(c, [s["crn"] for s in now[c["_id"]]]) for c in plan]
    offered = {c["_id"]: c for c in find_offerings(profile["term"], {"_id": {"$in": [
        f"{stand_in(profile['term'])}-{i['id'].split('-', 1)[1]}" for i in ideas if i["id"]]}})}
    wanted = [offered[i["id"]] for i in ideas if i["id"] in offered]

    def arrange(courses):
        try:
            return schedule.build([*held, *courses], profile)
        except schedule.TooManySteps:
            return None
    built, placed = arrange(wanted), wanted
    if built is None:  # not all of them, so as many as fit, in the plan's order
        built, placed = now, []
        for c in wanted:
            more = arrange([*placed, c])
            if more is not None:
                built, placed = more, [*placed, c]
    drawn = {c["code"] for c in placed}
    return empty | {
        "courses": [summary(c, profile["campus"]) | {"sections": built[c["_id"]]} for c in placed],
        "left": [{"code": i["code"], "offered": i["id"] in offered} for i in ideas if i["code"] not in drawn],
    }


def asked_terms(profile):
    terms = sorted(set(filter(None, request.args.get("terms", "").split(","))))
    if not set(terms) <= set(terms_of(profile)):
        abort(400, "Choose semesters that are in your plan.")
    return terms


def timetables(profile, terms):
    """Each semester's timetable, with auto plot's outlines."""
    suggested, found = suggested_courses(profile), {}
    for term in terms:
        there = profile | {"term": term}
        ideas = outline_json(there, suggested)
        found[term] = timetable(there, selected_courses(there)) | {
            "suggested": ideas["courses"], "left": ideas["left"], "source": semester_json(there)["source"], "estimate": stand_in(term) != term}
    return found


@app.get("/api/export")
def export():
    """The timetables of the semesters asked for, as ?terms=202710,202720. Saves nothing."""
    profile = load_profile()
    terms = asked_terms(profile)
    if not terms:
        abort(400, "Choose at least one semester.")
    return jsonify(timetables(profile, terms))


@app.get("/api/export.xlsx")
def export_excel():
    """The same semesters as an Excel file. ideas=1, weeks=1 and earlier=1 add suggestions, class times and earlier credit."""
    import spreadsheet  # only this needs the Excel library, so other visits start faster
    profile = load_profile()
    terms = asked_terms(profile)
    ideas, weeks, earlier = (request.args.get(k) == "1" for k in ("ideas", "weeks", "earlier"))
    if not terms and not earlier:
        abort(400, "Choose at least one semester.")
    plan = years().json
    plan["semesters"] = [s for s in plan["semesters"] if s["term"] in terms]
    made = spreadsheet.build(plan, timetables(profile, terms) if weeks and terms else {}, profile["major"], ideas, earlier)
    return Response(made, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="Degree plan.xlsx"', "Cache-Control": "no-store"})


# --- Versions of a semester, and the challenges they're for ---------------------

MOST_VERSIONS = 6


def snapshot(profile):
    """The open semester's courses and where they sit, to come back to later."""
    courses = selected_courses(profile)
    try:
        built = schedule.build(courses, profile) or {}
    except schedule.TooManySteps:
        built = {}
    return {
        "courses": [i for i in profile["selected"] if i.startswith(f"{profile['term']}-")],
        "locked": {lock_key(c): locks(profile, c) for c in courses if locks(profile, c)},
        "placed": {lock_key(c): [s["crn"] for s in built[c["_id"]]] if built else profile["placed"].get(lock_key(c), []) for c in courses},
    }


def versions_of(profile):
    """(the open version's id, every version of the open semester). There's always at least one."""
    saved = profile["versions"].get(profile["term"])
    return (saved["open"], saved["list"]) if saved else ("1", [{"id": "1", "name": "Plan A", "courses": [], "locked": {}, "placed": {}}])


def with_version(profile, version):
    """The profile as it would be with this version open, and the ids of courses that are now in another semester."""
    term = profile["term"]
    others = [i for i in profile["selected"] if not i.startswith(f"{term}-")]
    elsewhere = {i.split("-", 1)[1] for i in others}
    kept = [i for i in version["courses"] if i.split("-", 1)[1] not in elsewhere]
    lost = [i for i in version["courses"] if i not in kept]
    here = lambda key: key.startswith(f"{term}-")
    return profile | {"selected": [*others, *kept]} | {
        field: {k: v for k, v in profile[field].items() if not here(k)} | {k: v for k, v in version[field].items() if k.partition("@")[0] in kept}
        for field in ("locked", "placed")}, lost


def save_versions(profile, opened, versions, also=None):
    db.profiles.update_one({"_id": g.user}, {"$set": {f"versions.{profile['term']}": {"open": opened, "list": versions}} | (also or {})}, upsert=True)


def version_name(text, versions, fallback):
    """A name nobody else in the list has."""
    name = " ".join(str(text or "").split())[:24] or fallback
    taken, n, base = {v["name"].lower() for v in versions}, 2, name
    while name.lower() in taken:
        name, n = f"{base[:21]} {n}", n + 1
    return name


def find_version(version_id):
    profile = load_profile()
    opened, versions = versions_of(profile)
    found = next((v for v in versions if v["id"] == version_id), None)
    if not found:
        abort(404, "That version isn't here any more.")
    return profile, opened, versions, found


@app.post("/api/versions")
def copy_version():
    """Copy the open version and open the copy. The original stays as it is."""
    profile = load_profile()
    opened, versions = versions_of(profile)
    if len(versions) >= MOST_VERSIONS:
        return jsonify(error=f"A semester can have {MOST_VERSIONS} versions. Delete one to make room."), 409
    now = snapshot(profile)
    versions = [v | now if v["id"] == opened else v for v in versions]
    names = {v["name"] for v in versions}
    fallback = next(f"Plan {x}" for x in "ABCDEFGHIJ" if f"Plan {x}" not in names)
    new = {"id": str(max(int(v["id"]) for v in versions) + 1), "name": version_name((request.get_json(silent=True) or {}).get("name"), versions, fallback)} | now
    save_versions(profile, new["id"], [*versions, new])
    return jsonify(plan_json(load_profile()) | {"lost": []})


@app.put("/api/versions/<version_id>")
def change_version(version_id):
    """Rename a version, or without a name, open it. The one that was open keeps its changes."""
    profile, opened, versions, found = find_version(version_id)
    name = (request.get_json(silent=True) or {}).get("name")
    if name is not None:
        rest = [v for v in versions if v is not found]
        new = version_name(name, rest, found["name"])
        save_versions(profile, opened, [v | {"name": new} if v is found else v for v in versions])
        return jsonify(plan_json(load_profile()) | {"lost": []})
    lost = []
    if version_id != opened:
        now = snapshot(profile)
        after, lost = with_version(profile, found)
        save_versions(profile, version_id, [v | now if v["id"] == opened else v for v in versions],
                      {k: after[k] for k in ("selected", "locked", "placed")})
    return jsonify(plan_json(load_profile()) | {"lost": [c["code"] for c in map(find_course, lost) if c]})


@app.delete("/api/versions/<version_id>")
def delete_version(version_id):
    """Delete a version. If it was open, the one before it opens."""
    profile, opened, versions, found = find_version(version_id)
    if len(versions) == 1:
        abort(400, "A semester needs at least one version.")
    at, rest, also, lost = versions.index(found), [v for v in versions if v is not found], {}, []
    if version_id == opened:
        following = rest[max(at - 1, 0)]
        after, lost = with_version(profile, following)
        opened, also = following["id"], {k: after[k] for k in ("selected", "locked", "placed")}
    save_versions(profile, opened, rest, also)
    return jsonify(plan_json(load_profile()) | {"lost": [c["code"] for c in map(find_course, lost) if c]})


def fingerprint(profile, term):
    """What a semester's schedule is made of. Any change to it gives something else."""
    here = lambda found: {k: sorted(v) for k, v in found.items() if k.startswith(f"{term}-")}
    return json.dumps([sorted(i for i in profile["selected"] if i.startswith(f"{term}-")), here(profile["locked"]), here(profile["placed"]),
                       profile["daysOff"], profile["earliest"], profile["latest"]], sort_keys=True)


weeks = {}  # recent answers about what's possible, because they only depend on the courses and times


def possible(courses, profile, credits):
    """What these courses allow, whatever sections are chosen now: {first, best, week, met, challenges}.

    `first` is what the first week that fits scores. `met` is every challenge the best week meets."""
    prefs = {k: profile[k] for k in ("campus", "daysOff", "earliest", "latest")}
    goals = {k: profile[k] for k in ("fast", "summersOff", "maxCredits")}
    key = json.dumps([sorted((c["_id"], c["term"]) for c in courses), prefs, goals, credits], sort_keys=True)
    if key not in weeks or time.monotonic() - weeks[key][0] > 600:
        if len(weeks) >= 200:
            weeks.clear()
        top, week = challenge.best(courses, prefs)
        every = challenge.listed({"fast": True, "summersOff": True, "maxCredits": roadmap.MOST}, profile["maxCredits"] or roadmap.MOST)
        weeks[key] = (time.monotonic(), {
            "first": challenge.score(challenge.flat(challenge.build(courses, prefs) or {})), "best": top,
            "week": week and {i: [s["crn"] for s in sections] for i, sections in week.items()},
            "parts": challenge.parts(challenge.flat(week or {})),
            "met": [c["key"] for c in every if week and credits >= c["credits"] and challenge.meets(challenge.flat(week), prefs, c)],
            "challenges": challenge.offered(courses, prefs, goals, credits, profile["maxCredits"] or roadmap.MOST)})
    return weeks[key][1]


def earned_in(profile):
    """What the student has earned in the open semester."""
    return {e.partition(":")[2] for e in profile["earned"] if e.startswith(f"{profile['term']}:")}


def optimizer(profile, found, now):
    """What the optimizer could do for the week, or None if it can't improve it: {gives up: [what can't be earned after]}."""
    if not found["week"] or now and challenge.score(now) >= found["best"]:
        return None
    gone = {*earned_in(profile), *profile["helped"].get(profile["term"], [])}
    numbers = [] if "score" in gone else [f"beating {t}" for t in challenge.TARGETS if found["first"] < t and str(t) not in gone]
    first, best = found["first"], found["best"]
    feats = [] if "score" in profile["helped"].get(profile["term"], []) else [f"the {rewards.AWARDS[k][0]}" for k in rewards.won([], best, first, best) if k not in profile["awards"]]
    return {"costs": [*numbers, *feats, *(c["name"] for c in found["challenges"] if c["key"] in found["met"] and c["key"] not in gone)] if profile["rewards"] else []}


def offered_now(profile):
    """The open semester's courses with all their sections, whatever the student chose."""
    ids = [f"{stand_in(profile['term'])}-{i.split('-', 1)[1]}" for i in profile["selected"] if i.startswith(f"{profile['term']}-")]
    return sorted(find_offerings(profile["term"], {"_id": {"$in": ids}}), key=lambda c: c["code"])


@app.post("/api/optimize")
def optimize():
    """Arrange the semester the best way found, in a version of its own. What it does can't be earned there any more."""
    profile = load_profile()
    courses = offered_now(profile)
    found = possible(courses, profile, sum(c["credits"] for c in courses)) if courses else {"week": None}
    now = challenge.flat(challenge.build(selected_courses(profile), profile) or {})
    if not found["week"]:
        return jsonify(error="These courses can't all fit in your days and times."), 409
    if now and challenge.score(now) >= found["best"]:
        return jsonify(error="This is already the best week I can find."), 409
    opened, versions = versions_of(profile)
    mine = next((v for v in versions if v["name"] == "Optimized"), None)
    saved = snapshot(profile)  # the student's own version stays as it is
    versions = [v | saved if v["id"] == opened else v for v in versions]
    if not mine:
        if len(versions) >= MOST_VERSIONS:
            return jsonify(error=f"A semester can have {MOST_VERSIONS} versions. Delete one to make room."), 409
        mine = {"id": str(max(int(v["id"]) for v in versions) + 1), "name": "Optimized"} | saved
        versions = [*versions, mine]
    keys = {c["_id"]: lock_key(c) for c in courses}
    db.profiles.update_one({"_id": g.user}, {
        "$set": {f"versions.{profile['term']}": {"open": mine["id"], "list": versions}} | {f"placed.{keys[i]}": crns for i, crns in found["week"].items()},
        "$unset": {f"locked.{k}": "" for k in keys.values()},
        "$addToSet": {f"helped.{profile['term']}": {"$each": ["score", *found["met"]]}},
    })
    return jsonify(plan_json(load_profile()) | {"lost": [], "why": [p["why"] for p in found["parts"]]})


def rewards_json(profile):
    return rewards.shown(profile["rewards"], profile["earned"], profile["accessories"], profile["wearing"], profile["awards"])


@app.put("/api/rewards")
def change_rewards():
    """Turn scores, challenges and accessories on or off, or put an accessory on or take it off."""
    body, profile = request.get_json(silent=True) or {}, load_profile()
    if isinstance(body.get("on"), bool):
        changes = {"rewards": body["on"]}
    elif body.get("item") in [*profile["accessories"], *profile["awards"]] and isinstance(body.get("wear"), bool):
        changes = {"wearing": rewards.wear(profile["wearing"], body["item"], body["wear"])}
    else:
        abort(400, "You don't have that accessory.")
    db.profiles.update_one({"_id": g.user}, {"$set": changes}, upsert=True)
    return jsonify(rewards_json(load_profile()))


@app.post("/api/roll")
def roll():
    """Use a roll on a random accessory, and put it on."""
    profile = load_profile()
    owned = profile["accessories"]
    if not profile["rewards"] or not rewards.rolls(profile["earned"], owned):
        return jsonify(error="You don't have a roll to use."), 409
    new = rewards.roll(owned)
    # Two quick presses can't use the same roll twice.
    done = db.profiles.update_one({"_id": g.user, "accessories": owned or {"$in": [None, []]}},
                                  {"$push": {"accessories": new}, "$set": {"wearing": rewards.wear(profile["wearing"], new)}})
    if not done.modified_count:
        return jsonify(error="That roll was just used."), 409
    return jsonify(rewards_json(load_profile()) | {"new": new})


@app.get("/api/challenge")
def show_challenge():
    """The open semester's versions, its score, and the challenges its courses can meet."""
    profile = load_profile()
    opened, versions = versions_of(profile)
    source, summer = stand_in(profile["term"]), profile["term"].endswith("30")
    now = {"id": opened, "courses": [i for i in profile["selected"] if i.startswith(f"{profile['term']}-")]}
    ids = {i.split("-", 1)[1] for v in [*versions, now] for i in v["courses"]}
    offered = {c["_id"]: c for c in find_offerings(profile["term"], {"_id": {"$in": [f"{source}-{i}" for i in sorted(ids)]}})}

    def look(version):
        """(sections, credits) of a version. No sections if it has a conflict."""
        there = profile if version["id"] == opened else with_version(profile, version)[0]
        courses = [offered[i] for i in sorted(there["selected"], key=lambda i: offered[i]["code"] if i in offered else "") if i in offered]
        built = challenge.build([schedule.keep(c, locks(there, c)) | {"placed": there["placed"].get(lock_key(c), [])} for c in courses], profile)
        return courses, challenge.flat(built or {}), sum(c["credits"] for c in courses)

    seen = {v["id"]: look(v) for v in versions}
    courses, sections, credits = seen[opened]
    # A light week is easy to arrange, so it has to be a real semester first.
    least = 0 if summer else min(challenge.FULL_TIME, profile["maxCredits"] or challenge.FULL_TIME)
    timed = lambda sections, courses: sum(any(challenge.times(s) for c in course["classes"] for s in c["sections"]) for course in courses) if sections else 0
    counts = lambda found: bool(found[1]) and found[2] >= least and timed(found[1], found[0]) >= (2 if summer else 3)
    points = {i: challenge.score(found[1]) if counts(found) and profile["rewards"] else None for i, found in seen.items()}
    can = possible(courses, profile, credits) if courses else {"week": None}
    answer = {
        "term": profile["term"], "on": profile["rewards"], "ready": profile["rewards"] and counts(seen[opened]), "score": points[opened], "parts": [], "best": None, "target": None, "targets": [], "beaten": 0, "challenges": [], "new": [], "awarded": [],
        "optimize": optimizer(profile, can, sections), "helped": "score" in profile["helped"].get(profile["term"], []),
        "need": "" if not courses or not sections or not profile["rewards"] else f"Add {least - credits:g} more credit{'' if least - credits == 1 else 's'} to get a score." if credits < least
        else "Add another class with set times to get a score.",
        "versions": [{"id": v["id"], "name": v["name"], "open": v["id"] == opened, "score": points[v["id"]]} for v in versions],
        "full": len(versions) >= MOST_VERSIONS,
    }
    if answer["ready"]:
        mine, earned, helped = points[opened], earned_in(profile), set(profile["helped"].get(profile["term"], []))
        # A number the first week that fits already beats is no achievement.
        targets = [t for t in challenge.TARGETS if can["first"] < t]
        beaten = [t for t in targets if mine >= t and ("score" not in helped or str(t) in earned)]
        answer |= {
            "parts": challenge.parts(sections), "best": max(can["best"], mine), "targets": targets,
            "beaten": max(beaten, default=0),
            "target": None if "score" in helped else next((t for t in targets if mine < t), None),
            "challenges": [{k: c[k] for k in ("key", "name", "detail", "goal")} | {
                "short": max(0, c["credits"] - credits), "earned": c["key"] in earned, "helped": c["key"] in helped and c["key"] not in earned,
                "done": [] if c["key"] in helped and c["key"] not in earned else [v["name"] for v in versions if counts(seen[v["id"]]) and seen[v["id"]][2] >= c["credits"]
                         and challenge.meets(seen[v["id"]][1], profile, c)],
            } for c in can["challenges"]],
        }
        # Each is worth one roll, once a semester, however often the schedule changes back and forth.
        answer["new"] = [k for k in [*map(str, beaten), *(c["key"] for c in answer["challenges"] if c["done"])] if k not in earned]
        for c in answer["challenges"]:
            c["earned"] = c["earned"] or bool(c["done"])
        if answer["new"]:
            db.profiles.update_one({"_id": g.user}, {"$addToSet": {"earned": {"$each": [f"{profile['term']}:{k}" for k in answer["new"]]}}})
            profile = load_profile()
        due = rewards.won(profile["earned"], None if "score" in helped else mine, can["first"], can["best"])
        answer["awarded"] = [k for k in due if k not in profile["awards"]]
        if answer["awarded"]:
            db.profiles.update_one({"_id": g.user}, {"$addToSet": {"awards": {"$each": answer["awarded"]}}})
            profile = load_profile()
    answer["rewards"] = rewards_json(profile)
    # The degree plan shows this too, until the schedule changes.
    mark = {"target": answer["beaten"], "week": fingerprint(profile, profile["term"])} if answer["beaten"] else None
    if profile["rewards"] and mark != profile["beat"].get(profile["term"]):
        db.profiles.update_one({"_id": g.user}, {"$set": {f"beat.{profile['term']}": mark}} if mark else {"$unset": {f"beat.{profile['term']}": ""}})
    return jsonify(answer)


@app.post("/api/plan/<course_id>")
def add_course(course_id):
    """Add a course. `placed` can name the sections it was outlined in, which it then keeps while they fit."""
    course = find_course(course_id)
    if not course:
        abort(404, "That course is no longer offered.")
    crns = (request.get_json(silent=True) or {}).get("placed") or []
    if not isinstance(crns, list) or not all(isinstance(c, str) for c in crns):
        abort(400, "Those sections don't look right.")
    profile = load_profile()
    if course_id[:6] in terms_of(profile):
        stay_put(profile | {"term": course_id[:6]})
    offered = {s["crn"] for cls in course["classes"] for s in cls["sections"]}
    keep = {"$set": {f"placed.{lock_key(course)}": [c for c in crns if c in offered]}} if crns else {}
    db.profiles.update_one({"_id": g.user}, {"$addToSet": {"selected": course_id}, "$pull": {"unoutlined": course_id}} | keep, upsert=True)
    return jsonify(plan_json(load_profile()))


@app.get("/api/preview/<course_id>")
def preview(course_id):
    """The timetable as it would be with this course added. Saves nothing."""
    profile = load_profile()
    profile["selected"] = [*profile["selected"], course_id]
    return jsonify(timetable(profile, selected_courses(profile)))


@app.delete("/api/plan/<course_id>")
def remove_course(course_id):
    profile = load_profile()
    if course_id[:6] in terms_of(profile):
        stay_put(profile | {"term": course_id[:6]}, course_id)
    db.profiles.update_one({"_id": g.user}, {"$pull": {"selected": course_id}, "$unset": forget(load_profile(), course_id)})
    return jsonify(plan_json(load_profile()))


def forget(profile, course_id):
    """What to unset when a course leaves the plan: its chosen sections and its professor."""
    chosen = [k for k in profile["locked"] if k.partition("@")[0] == course_id]
    return {f"professors.{course_id}": "", **{f"locked.{k}": "" for k in chosen}}


@app.put("/api/choice/<course_id>/<crn>")
def choose_section(course_id, crn):
    """Keep this section in the plan, adding the course if needed."""
    course = find_course(course_id)
    profile = load_profile()
    offered = {s["crn"] for cls in schedule.classes_for(course, profile["campus"]) for s in cls["sections"]} if course else set()
    if crn not in offered:
        abort(404, "That section is no longer offered on this campus.")
    if course_id[:6] in terms_of(profile):
        stay_put(profile | {"term": course_id[:6]})
    chosen = schedule.choose(course, locks(profile, course), crn)
    db.profiles.update_one({"_id": g.user}, {
        "$addToSet": {"selected": course_id}, "$set": {f"locked.{lock_key(course)}": chosen},
    }, upsert=True)
    return jsonify(plan_json(load_profile()))


@app.delete("/api/choice/<course_id>/<crn>")
def undo_choice(course_id, crn):
    course = find_course(course_id)
    if course:
        stay_put(in_term(load_profile(), course_id), course_id)
        db.profiles.update_one({"_id": g.user}, {"$pull": {f"locked.{lock_key(course)}": crn}})
    return jsonify(plan_json(load_profile()))


@app.get("/api/sections/<course_id>")
def sections(course_id):
    """Every section of a course on the student's campus, and whether it fits the plan."""
    course = find_course(course_id)
    if not course:
        abort(404, "That course is no longer offered.")
    return jsonify(sections_json(course, in_term(load_profile(), course_id)))


def sections_json(course, profile):
    locked = locks(profile, course)
    classes = schedule.section_fits(course, selected_courses(profile), profile, locked)
    checked = None if is_estimate(course) else course.get("checked")
    seats = checked["seats"] if checked else {}
    return {
        "estimate": is_estimate(course),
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
    course = find_course(course_id)
    if not course:
        abort(404, "That course is no longer offered.")
    if is_estimate(course):
        abort(400, "This semester isn't published yet, so there's nothing to check.")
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


STALE = timedelta(days=30)  # older answers are still shown, but looked up again
NO_RATINGS = "No ratings found on RateMyProfessors."


def is_stale(saved, age=STALE):
    return datetime.now(timezone.utc) - saved["fetchedAt"].replace(tzinfo=timezone.utc) > age


def looked_up(collection, key, fetch, fresh=False):
    """A saved answer, or a new one from fetch(), which returns the fields to save, or None to save nothing.

    Answers are kept for good. `fresh` asks again unless it's from today, and keeps the old one if that fails.
    """
    saved = collection.find_one({"_id": key})
    if saved and not (fresh and is_stale(saved, timedelta(days=1))):
        return saved
    try:
        fields = fetch()
    except (requests.RequestException, ratings.Unavailable):
        if saved:
            return saved
        raise
    if fields is None:
        return saved
    new = {"_id": key, **fields, "fetchedAt": datetime.now(timezone.utc)}
    collection.replace_one({"_id": key}, new, upsert=True)
    return new


@app.get("/api/instructors/<subject>/<number>")
def instructors(subject, number):
    return jsonify(looked_up(db.instructors, f"{subject} {number}", lambda: {"history": purdue.instructors_for(subject, number)}, "fresh" in request.args)["history"])


@app.get("/api/teachers")
def search_teachers():
    """Names of anyone at Purdue who matches, for choosing who teaches a course."""
    q = " ".join(request.args.get("q", "").split())
    if not 2 <= len(q) <= 80:
        return jsonify([])
    return jsonify(purdue.named(q)[:30])


@app.get("/api/professor")
def professor():
    """What one professor has taught, and their rating if we have it."""
    name, fresh = request.args.get("name", "").strip(), "fresh" in request.args

    def fetch():
        courses, people = purdue.taught_by(name)
        return {"courses": courses, "people": people} if people else None
    found = looked_up(db.professors, name, fetch, fresh)
    if not found:
        # Someone new, or a name typed a little differently.
        rating, note = professor_rating(name, 1, fresh)
        if note == NO_RATINGS:
            abort(404, "Nothing is listed under this name. Check the spelling.")
        return jsonify(name=name, courses=[], people=0, rating=rating, ratingNote=note)
    rating, note = professor_rating(name, found["people"], fresh)
    return jsonify(professor_json(found, rating, note))


def professor_json(found, rating, note):
    return {"name": found["_id"], "courses": found["courses"], "people": found["people"], "rating": rating, "ratingNote": note}


def professor_rating(name, people, fresh=False):
    """(rating, None), or (None, why there isn't one)."""
    if people > 1:
        return None, "Ratings aren't shown because we can't tell which person they're for."
    try:
        return rating_of(looked_up(db.ratings, name, lambda: {"found": ratings.find(name)}, fresh))
    except ratings.Unavailable:
        return None, "Ratings aren't available right now."


def rating_of(saved):
    return saved["found"], None if saved["found"] else NO_RATINGS


def saved_answers(codes, names):
    """Everything already looked up for these courses and people, so the page doesn't have to ask one by one.

    Covers the newest lecturers of each course too, because those are the ones a student chooses from.
    """
    history = {c["_id"]: c for c in db.instructors.find({"_id": {"$in": sorted(codes)}})}
    names = set(names)
    for c in history.values():
        names |= set(list(dict.fromkeys(p for t in c["history"] for p in t["instructors"]))[:15])
    found = {p["_id"]: p for p in db.professors.find({"_id": {"$in": sorted(names)}})}
    rated = {r["_id"]: r for r in db.ratings.find({"_id": {"$in": sorted(names)}})}
    people = {}
    for name, p in found.items():
        if p["people"] > 1:
            people[name] = professor_json(p, *professor_rating(name, p["people"]))
        elif name in rated:
            people[name] = professor_json(p, *rating_of(rated[name]))
    old = [n for n in people if is_stale(found[n]) or n in rated and is_stale(rated[n]) or any("years" not in c for c in found[n]["courses"])]
    return {"history": {code: c["history"] for code, c in history.items()}, "people": people,
            "oldPeople": old, "oldHistory": [code for code, c in history.items() if is_stale(c)]}


def teachers(sections):
    """[{name, types}] for the names Purdue gives these sections, lecturers first."""
    found = {}
    for s in sorted(sections, key=lambda s: s["type"] != "Lecture"):
        for name in sorted({p for m in s["meetings"] for p in m["instructors"]}):
            found.setdefault(name, []).append(s["type"])
    return [{"name": name, "types": types} for name, types in found.items()]


def finished_courses(profile):
    """[(term, code)] for finished courses whose semester the student has given. Another entry covers planned ones."""
    return [(t, c) for c, t in sorted(profile["taken"].items()) if t != "credit" and c in profile["completed"]]


def suggested_courses(profile):
    """{term: [course]} for what auto plot suggests, with the class to schedule, or no id if none is offered."""
    if not profile["auto"]:
        return {}
    data, found = degree_plan(profile), {}
    wanted = {term: [i["code"] for i in data["suggested"][n] if i["code"]] for n, term in enumerate(data["terms"], 1)}
    wanted = {term: codes for term, codes in wanted.items() if codes}
    if not wanted:
        return {}
    # One question for every semester, without the parts that only the timetable needs.
    listed = sorted(db.offerings.find({"$or": [{"term": stand_in(term), "code": {"$in": codes}} for term, codes in wanted.items()],
                                       "classes.campus": on_campus(profile["campus"])},
                                      {"code": 1, "title": 1, "credits": 1, "term": 1, "classes.campus": 1, "classes.sections.type": 1}), key=lambda c: c["title"])
    for term, codes in wanted.items():
        offered = {}
        for c in (as_planned(c, term) for c in listed if c["term"] == stand_in(term) and c["code"] in codes):
            types = {s["type"] for cls in schedule.classes_for(c, profile["campus"]) for s in cls["sections"]}
            if not types <= recommend.ARRANGED:
                offered.setdefault(c["code"], c)
        found[term] = [{
            "key": offered[code]["_id"] if code in offered else f"{term}-{code}", "id": offered[code]["_id"] if code in offered else None, "code": code,
            "title": offered[code]["title"] if code in offered else data["titles"].get(code, ""),
            "credits": offered[code]["credits"] if code in offered else data["credits"].get(code),
            "said": profile["professors"].get(offered[code]["_id"]) if code in offered else None, "listed": [], "sections": [], "suggested": True,
        } for code in codes]
    return found


@app.get("/api/professors")
def professors():
    """The professors page: each semester's courses and who teaches them, as far as anyone has said."""
    profile = load_profile()
    terms = terms_of(profile)
    done = finished_courses(profile)
    titles = {c["_id"]: c["title"] for c in db.catalog.find({"_id": {"$in": [c for _, c in done]}}, {"title": 1})}
    years = dict(zip(terms, roadmap.years_of(terms)))
    ideas = suggested_courses(profile)
    semesters = []
    for term in sorted({*terms, *(t for t, _ in done)}):
        courses, problem = [], None
        if term in years:
            there = profile | {"term": term}
            chosen = selected_courses(there)
            planned = timetable(there, chosen) if chosen else {"courses": [], "problem": None}
            problem = planned["problem"]
            for c in planned["courses"]:
                courses.append({"key": c["id"], "id": c["id"], "code": c["code"], "title": c["title"], "credits": c["credits"],
                                "said": profile["professors"].get(c["id"]), "listed": teachers(c["sections"]),
                                "sections": c["sections"]})
        codes = {c["code"] for c in courses}
        for t, code in done:
            if t == term and code not in codes:
                key = f"{term}-{code}"
                courses.append({"key": key, "id": None, "code": code, "title": titles.get(code, ""), "credits": None,
                                "said": profile["professors"].get(key), "listed": [], "sections": []})
        courses += [c for c in ideas.get(term, []) if c["code"] not in {x["code"] for x in courses}]
        source = stand_in(term)
        semesters.append({"problem": problem, "term": term, "name": roadmap.term_name(term), "year": years.get(term), "past": term < roadmap.current_term(),
                          "source": source and roadmap.term_name(source), "estimate": source != term, "courses": courses})
    listed = [c for s in semesters for c in s["courses"]]
    saved = saved_answers({c["code"] for c in listed}, {n for c in listed for n in (c["said"], *(p["name"] for p in c["listed"])) if n})
    return jsonify(semesters=semesters, saved=saved, auto=profile["auto"], undated=sorted(c for c in profile["completed"] if c not in profile["taken"]))


@app.put("/api/professors/<key>")
def set_professor(key):
    """Remember who teaches a course. An empty name forgets it. Moves to a section Purdue lists under that name, if one fits."""
    name = (request.get_json() or {}).get("name")
    if not isinstance(name, str) or len(name) > 80 or not re.fullmatch(r"[^\W\d_][\w .,'’()-]*|", name.strip()):
        abort(400, "Type the professor's name, such as Jane Smith.")
    name = " ".join(name.split())
    profile = load_profile()
    # A suggested course can have one before it's scheduled.
    course = find_course(key) if key.partition("-")[0] in terms_of(profile) else None
    if not course and key not in profile["selected"] and key not in {f"{t}-{c}" for t, c in finished_courses(profile)}:
        abort(404, "That course isn't in your plan any more.")
    if not name:
        db.profiles.update_one({"_id": g.user}, {"$unset": {f"professors.{key}": ""}})
        return jsonify(moved=None, plan=plan_json(load_profile()))
    changes, moved = {f"professors.{key}": name}, None
    if course and key in profile["selected"]:
        there = in_term(profile, key)
        fits = [(s, status) for cls in schedule.section_fits(course, selected_courses(there), there, locks(profile, course))
                for s, status, _ in cls if status in ("chosen", "fits") and any(name in m["instructors"] for m in s["meetings"])]
        fits.sort(key=lambda f: (f[0]["type"] != "Lecture", f[1] != "chosen"))
        if fits:
            stay_put(there)
            section, status = fits[0]
            changes[f"locked.{lock_key(course)}"] = schedule.choose(course, locks(profile, course), section["crn"])
            moved = section["type"] if status == "fits" else None
    db.profiles.update_one({"_id": g.user}, {"$set": changes})
    return jsonify(moved=moved, plan=plan_json(load_profile()))


def week_around(profile, course):
    """How the semester could be arranged around each section of one course.

    Returns a function: crn -> {works, why, moves, released, built, locked}. The other courses stay where they
    are when they can. If one must move although the student chose its section, that choice is given up.
    """
    kept = [c for c in selected_courses(profile) if c["_id"] != course["_id"]]
    free = {}
    for c in find_offerings(profile["term"], {"_id": {"$in": [f"{stand_in(profile['term'])}-{c['_id'].split('-', 1)[1]}" for c in kept]}}):
        free[c["_id"]] = c | {"placed": [*locks(profile, c), *profile["placed"].get(lock_key(c), [])]}
    held = [c["_id"] for c in kept if locks(profile, c)]
    try:
        now = schedule.build(selected_courses(profile), profile) or {}
    except schedule.TooManySteps:
        now = {}
    crns = lambda sections: {s["crn"] for s in sections}

    def plan(crn):
        locked = schedule.choose(course, locks(profile, course), crn)
        anchor = schedule.keep(course, locked) | {"placed": list(crns(now.get(course["_id"], [])))}
        section = next(s for cls in course["classes"] for s in cls["sections"] if s["crn"] == crn)
        no = {"works": False, "moves": [], "released": [], "built": None, "locked": locked}
        if not schedule.allowed(section, profile):
            return no | {"why": "Outside your days or times"}
        try:
            if schedule.build([anchor], profile) is None:
                return no | {"why": "No linked section fits with it"}
            # Give up as few choices as possible: none, then any one of them, then all.
            for release in [(), *((i,) for i in held), held] if held else [()]:
                built = schedule.build([anchor, *(free[c["_id"]] if c["_id"] in release else c for c in kept)], profile)
                if built:
                    moves = [c["code"] for c in kept if c["_id"] in now and crns(now[c["_id"]]) != crns(built[c["_id"]])]
                    released = [i for i in release if not set(locks(profile, free[i])) <= crns(built[i])]
                    return {"works": True, "why": "", "moves": moves, "released": released, "built": built, "locked": locked}
            clashing = [c["code"] for c in kept if schedule.build([anchor, free[c["_id"]]], profile) is None]
        except schedule.TooManySteps:
            return no | {"works": None, "why": "Too many combinations to check"}
        return no | {"why": f"Always overlaps {' and '.join(clashing)}" if clashing else "Your other courses can't all fit around it"}
    return plan


def planned_course(course_id):
    """(the profile with this course's semester open, the course), for a course in the student's plan."""
    profile = in_term(load_profile(), course_id)
    course = find_course(course_id)
    if not course or course_id not in profile["selected"]:
        abort(404, "That course isn't in your plan any more.")
    return profile, course


@app.get("/api/around/<course_id>")
def around(course_id):
    """The sections a professor could be teaching, and what building the week around each one would change."""
    profile, course = planned_course(course_id)
    name = request.args.get("name", "")
    listed = [s for cls in schedule.classes_for(course, profile["campus"]) for s in cls["sections"]]
    theirs = [s for s in listed if any(name in m["instructors"] for m in s["meetings"])]
    # Without a name on any section, it's one of the lectures, or whatever the course has instead.
    offered = theirs or [s for s in listed if s["type"] == "Lecture"] or listed
    plan, chosen = week_around(profile, course), locks(profile, course)
    options, stopped = [], False
    for s in offered:
        found = {"works": None, "why": "Not checked", "moves": [], "released": []} if stopped else plan(s["crn"])
        stopped = stopped or found["works"] is None  # the rest would be just as slow
        options.append({**{k: s[k] for k in ("crn", "type", "meetings")}, "chosen": s["crn"] in chosen,
                        **{k: found[k] for k in ("works", "why", "moves")}, "released": len(found["released"])})
    return jsonify(options=options, named=bool(theirs), estimate=is_estimate(course))


@app.post("/api/around/<course_id>/<crn>")
def build_around(course_id, crn):
    """Hold this section and arrange the semester's other courses around it."""
    profile, course = planned_course(course_id)
    if crn not in {s["crn"] for cls in schedule.classes_for(course, profile["campus"]) for s in cls["sections"]}:
        abort(404, "That section is no longer offered on this campus.")
    found = week_around(profile, course)(crn)
    if not found["works"]:
        return jsonify(error=f"This week can't be built around that section. {found['why']}."), 409
    keys = {c["_id"]: lock_key(c) for c in selected_courses(profile)}
    changes = {f"placed.{keys[i]}": [s["crn"] for s in sections] for i, sections in found["built"].items()}
    update = {"$set": changes | {f"locked.{lock_key(course)}": found["locked"]}}
    if found["released"]:
        update["$unset"] = {f"locked.{keys[i]}": "" for i in found["released"]}
    db.profiles.update_one({"_id": g.user}, update)
    return jsonify(plan=plan_json(load_profile()), moves=found["moves"])


@app.get("/api/swap/<course_id>")
def alternatives(course_id):
    """Courses to take instead of this one: others that meet the same requirement, or a search."""
    profile = in_term(load_profile(), course_id)
    course = find_course(course_id)
    if not course or course_id not in profile["selected"]:
        abort(404, "That course isn't in your plan any more.")
    q = request.args.get("q", "").strip()
    chosen = chosen_courses(profile)
    planned = {c["code"] for listed in chosen.values() for c in listed}
    others = [c for c in selected_courses(profile) if c["_id"] != course_id]
    result = audit_plan(profile, chosen)
    groups = [i for i in (result["groups"] + result["core"] if result else []) if course["code"] in i["courses"]]
    base = {"classes.campus": on_campus(profile["campus"])}
    if q:
        found = find_offerings(profile["term"], base | course_query(q))
    else:
        ways = [requirements.option_query(part) for i in groups if not i.get("broad") for o in i["options"] for part in requirements.codes(o)]
        either = [{"code": {"$in": [w for w in ways if isinstance(w, str)]}}, *(w for w in ways if isinstance(w, dict))]
        found = find_offerings(profile["term"], base | {"$or": either}) if ways else []
    found = [c for c in found if c["code"] not in planned and c["code"] not in profile["completed"] and prerequisites_met(c, profile) is not False]
    if q:
        found.sort(key=lambda c: (c["code"], c["title"]))
    else:
        without = audit_plan(profile, {n: [c for c in listed if c["code"] != course["code"]] for n, listed in chosen.items()})
        rank = {c["_id"]: recommend.score(c, profile["interests"], profile["completed"], without)[0] for c in found}
        found.sort(key=lambda c: (-rank[c["_id"]], c["code"], c["title"]))

    def works(c):
        try:
            return schedule.build([*others, c], profile) is not None
        except schedule.TooManySteps:
            return None
    listed = [summary(c, profile["campus"]) | {"fits": works(c)} for c in found[:30]]
    listed.sort(key=lambda c: c["fits"] is False)
    return jsonify(courses=listed[:20], more=max(0, len(found) - 20), needs=[i.get("name") or course["code"] for i in groups])


@app.post("/api/swap/<course_id>/<new_id>")
def swap(course_id, new_id):
    """Put another course from the same semester in this one's place."""
    profile = in_term(load_profile(), course_id)
    if new_id.partition("-")[0] != profile["term"] or not find_course(new_id):
        abort(404, "That course is no longer offered.")
    if course_id not in profile["selected"]:
        abort(404, "That course isn't in your plan any more.")
    stay_put(profile, course_id)
    selected = [new_id if i == course_id else i for i in profile["selected"] if i != new_id]
    db.profiles.update_one({"_id": g.user}, {"$set": {"selected": selected}, "$unset": forget(profile, course_id)})
    return jsonify(plan_json(load_profile()))


@app.errorhandler(accounts.Refused)
def refused(e):
    return jsonify(error=str(e)), e.status


@app.errorhandler(mailer.NotSent)
def no_mail(e):
    app.logger.error("Email not sent: %s", e)
    return jsonify(error="The email couldn't be sent. Try again in a few minutes."), 502


@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(404)
@app.errorhandler(503)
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
    app.run(host="127.0.0.1", port=5000, use_reloader=True)  # restarts when the code changes

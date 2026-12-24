"""Plan My Course web app. Run with: python app.py"""
import json
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests
from flask import Flask, abort, g, jsonify, request
from pymongo.errors import ServerSelectionTimeoutError

import accounts
import autoplot
import colleges
import mailer
import progression
import purdue
import ratings
import purdue_live
import recommend
import requirements
import roadmap
import schedule
import transcript
from core import audit_core
from db import db, ensure_indexes
from majors import MAJORS

app = Flask(__name__)

COOKIE = "session"
OPEN = {"index", "static", "sign_in", "sign_up", "sign_out", "forgot", "reset"}  # everything else needs an account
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
    "locked": {},  # sections the student chose: {offering _id: [crn]}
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
    ids = [f"{source}-{i.split('-', 1)[1]}" for i in profile["selected"] if i.startswith(f"{profile['term']}-")]
    found = sorted(find_offerings(profile["term"], {"_id": {"$in": ids}}), key=lambda c: c["code"])
    return [schedule.keep(c, profile["locked"].get(c["_id"], [])) for c in found]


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
        locked = profile["locked"].get(course["_id"], [])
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
    return enter(accounts.sign_up(*typed("email", "password")))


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


@app.get("/api/state")
def state():
    profile = load_profile()
    email, username = accounts.names(g.user)
    return jsonify(
        email=email,
        username=username,
        profile=profile,
        semester=semester_json(profile),
        goals=goals_json(profile),
        campuses=sorted(c for c in db.offerings.distinct("classes.campus", {"term": stand_in(profile["term"])}) if c),
        majors=MAJORS,
        languages=list(autoplot.LANGUAGES),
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

    def suggestion(item):
        code = item["code"]
        if code:
            return {"code": code, "title": titles.get(code, item["name"]), "or": item["or"], "credits": credits.get(code, roadmap.CREDITS),
                    "pick": item["name"] if item.get("pick") else None, "why": item.get("why", []), "before": item.get("before", [])}
        return {"code": None, "title": item["name"], "note": item["note"], "count": len(item["options"]), "idea": item["idea"],
                "ideaTitle": titles.get(item["idea"]), "credits": roadmap.CREDITS}

    semesters = []
    numbers = roadmap.years_of(data["terms"])
    for n, term in enumerate(data["terms"], 1):
        done = [{"code": c, "title": titles.get(c, ""), "credits": credits.get(c, roadmap.CREDITS)} for c in past.get(n, [])]
        chosen = [{k: c[k] for k in ("id", "code", "title", "credits")} for c in data["chosen"][n]]
        suggested = [suggestion(i) for i in data["suggested"][n]]
        semesters.append({
            "term": term, "name": roadmap.term_name(term), "year": numbers[n - 1], "past": n < data["ahead"], "next": n == data["ahead"],
            "done": done, "chosen": chosen, "suggested": suggested,
            "credits": sum(c["credits"] for c in [*done, *chosen, *suggested]),
        })
    earlier = [{"code": c, "title": titles.get(c, "")} for c in [*credit, *([] if past else (c for c in finished if c not in credit))]]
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
    """Find courses in a pasted transcript, for the student to check. Saves nothing."""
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


@app.post("/api/plan/<course_id>")
def add_course(course_id):
    if not find_course(course_id):
        abort(404, "That course is no longer offered.")
    db.profiles.update_one({"_id": g.user}, {"$addToSet": {"selected": course_id}}, upsert=True)
    return jsonify(plan_json(load_profile()))


@app.get("/api/preview/<course_id>")
def preview(course_id):
    """The timetable as it would be with this course added. Saves nothing."""
    profile = load_profile()
    profile["selected"] = [*profile["selected"], course_id]
    return jsonify(timetable(profile, selected_courses(profile)))


@app.delete("/api/plan/<course_id>")
def remove_course(course_id):
    db.profiles.update_one({"_id": g.user}, {"$pull": {"selected": course_id}, "$unset": {f"locked.{course_id}": ""}})
    return jsonify(plan_json(load_profile()))


@app.put("/api/choice/<course_id>/<crn>")
def choose_section(course_id, crn):
    """Keep this section in the plan, adding the course if needed."""
    course = find_course(course_id)
    profile = load_profile()
    offered = {s["crn"] for cls in schedule.classes_for(course, profile["campus"]) for s in cls["sections"]} if course else set()
    if course and is_estimate(course):
        abort(400, "This semester's sections aren't published yet, so there's nothing to choose.")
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
    course = find_course(course_id)
    if not course:
        abort(404, "That course is no longer offered.")
    profile = load_profile()
    return jsonify(sections_json(course, profile))


def sections_json(course, profile):
    locked = profile["locked"].get(course["_id"], [])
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


@app.get("/api/professor")
def professor():
    """What one professor has taught, and their rating if we have it."""
    name = request.args.get("name", "").strip()
    found = db.professors.find_one({"_id": name})
    if not found:
        courses, people = purdue.taught_by(name)
        if not people:
            abort(404, "Purdue.io doesn't list this professor.")
        found = {"_id": name, "courses": courses, "people": people, "fetchedAt": datetime.now(timezone.utc)}
        db.professors.replace_one({"_id": name}, found, upsert=True)
    rating, note = professor_rating(name, found["people"])
    return jsonify(name=name, courses=found["courses"], people=found["people"], rating=rating, ratingNote=note)


def professor_rating(name, people):
    """(rating, None), or (None, why there isn't one)."""
    if people > 1:
        return None, "Ratings aren't shown because we can't tell which person they're for."
    saved = db.ratings.find_one({"_id": name})
    if not saved:
        try:
            saved = {"_id": name, "found": ratings.find(name), "fetchedAt": datetime.now(timezone.utc)}
        except ratings.Unavailable:
            return None, "Ratings aren't available right now."
        db.ratings.replace_one({"_id": name}, saved, upsert=True)
    return saved["found"], None if saved["found"] else "No ratings found on RateMyProfessors."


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

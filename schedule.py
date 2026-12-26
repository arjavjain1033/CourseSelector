"""Pick one section of each type for every course so that nothing overlaps."""
from itertools import combinations

MAX_STEPS = 50_000

# Purdue.io files Indianapolis classes under "Indianapolis and W Lafayette" (PIN).
# These buildings are in Indianapolis, but a listed room can be wrong, so it only
# labels a course and never blocks it.
MAIN, DUAL = "PWL", "PIN"
INDIANAPOLIS = {"BS", "CA", "CSQR", "ES", "ET", "HM", "HR", "IO", "IP", "IT", "LD", "LE", "NU", "SHSE", "SL"}
NO_PLACE = {"", "TBA", "TBD", "ASYNC", "SYNC", "OFFCMP", "UNIV"}


class TooManySteps(Exception):
    """The search was cut off before it reached an answer."""


def place(meeting):
    """The city a meeting is in, or None if it's online or has no room yet."""
    building = meeting["room"].split(" ")[0]
    return None if building in NO_PLACE else "Indianapolis" if building in INDIANAPOLIS else "West Lafayette"


def classes_for(course, campus):
    """The classes a student can take: their own campus's, or dual-campus ones if there are no others."""
    own = [c for c in course["classes"] if c["campus"] == campus and c["sections"]]
    if own or campus != MAIN:
        return own
    return [c for c in course["classes"] if c["campus"] == DUAL and c["sections"]]


def is_dual(course, campus):
    """Is this course only open to the student through a dual-campus class?"""
    return campus == MAIN and any(c["campus"] == DUAL for c in classes_for(course, campus))


def places(course, campus):
    """The cities its sections meet in."""
    return {place(m) for c in classes_for(course, campus) for s in c["sections"] for m in s["meetings"]} - {None}


def overlaps(a, b):
    if a["start"] is None or b["start"] is None or not set(a["days"]) & set(b["days"]):
        return False
    if a["from"] and b["to"] and a["from"] > b["to"]:
        return False
    if b["from"] and a["to"] and b["from"] > a["to"]:
        return False
    return a["start"] < b["end"] and b["start"] < a["end"]


def clash(s, t):
    return any(overlaps(a, b) for a in s["meetings"] for b in t["meetings"])


def allowed(section, prefs):
    """Does a section respect the student's days off and earliest/latest times?"""
    for m in section["meetings"]:
        # One-off meetings (evening exams) shouldn't rule out a whole course.
        if m["start"] is None or not m["days"] or (m["from"] and m["from"] == m["to"]):
            continue
        if set(m["days"]) & set(prefs["daysOff"]):
            return False
        if m["start"] < prefs["earliest"] or m["end"] > prefs["latest"]:
            return False
    return True


def class_options(course, prefs):
    """Ways to take a course: each is a list of groups, and you need one section per group.

    A Purdue "class" is a set of linked sections, so a lecture and its lab must
    come from the same class.
    """
    options, placed = [], set(course.get("placed", ()))
    for cls in classes_for(course, prefs["campus"]):
        groups = {}
        # The section the student already has comes first, so it only moves if it must.
        for section in sorted(cls["sections"], key=lambda s: s["crn"] not in placed):
            groups.setdefault(section["type"], {})
            if allowed(section, prefs):
                # Sections at identical times are interchangeable; keep the first.
                key = repr([(m["days"], m["start"], m["end"], m["from"], m["to"], place(m)) for m in section["meetings"]])
                groups[section["type"]].setdefault(key, section)
        if all(groups.values()):
            options.append(sorted((list(g.values()) for g in groups.values()), key=len))
    options.sort(key=lambda groups: not any(s["crn"] in placed for g in groups for s in g))
    return options


def build(courses, prefs, most=None):
    """Return {course _id: [sections]} without conflicts, or None if impossible."""
    options = {c["_id"]: class_options(c, prefs) for c in courses}
    order = sorted(options, key=lambda cid: sum(len(g) for groups in options[cid] for g in groups))
    steps = 0

    def fill(index, groups, chosen):
        """Fill the remaining groups of the current course, then move to the next."""
        nonlocal steps
        if not groups:
            if index == len(order):
                return chosen
            for option in options[order[index]]:
                found = fill(index + 1, option, chosen)
                if found is not None:
                    return found
            return None
        for section in groups[0]:
            steps += 1
            if steps > (most or MAX_STEPS):
                raise TooManySteps
            if not any(clash(section, other) for _, other in chosen):
                found = fill(index, groups[1:], chosen + [(order[index - 1], section)])
                if found is not None:
                    return found
        return None

    chosen = fill(0, [], [])
    if chosen is None:
        return None
    result = {cid: [] for cid in order}
    for cid, section in chosen:
        result[cid].append(section)
    return result


def explain(courses, prefs):
    """Say why build() found nothing."""
    blocked = [c["code"] for c in courses if not build([c], prefs)]
    if blocked:
        return f"No section of {', '.join(blocked)} fits your campus, days, times and chosen sections."
    pairs = [f"{a['code']} and {b['code']}" for a, b in combinations(courses, 2) if not build([a, b], prefs)]
    if pairs:
        return f"These always overlap: {'; '.join(pairs)}."
    return "These courses fit in pairs, but not all together."


def keep(course, crns):
    """The course, limited to the sections the student chose. Ones no longer offered are ignored."""
    crns = {s["crn"] for cls in course["classes"] for s in cls["sections"]} & set(crns)
    classes = []
    for cls in course["classes"]:
        types = {s["type"] for s in cls["sections"] if s["crn"] in crns}
        if crns <= {s["crn"] for s in cls["sections"]}:
            classes.append(cls | {"sections": [s for s in cls["sections"] if s["crn"] in crns or s["type"] not in types]})
    return course | {"classes": classes}


def choose(course, crns, crn):
    """Add a section to the student's choices, dropping any it replaces or can't be linked with."""
    cls = next(c for c in course["classes"] if any(s["crn"] == crn for s in c["sections"]))
    here = {s["crn"]: s for s in cls["sections"]}
    return [c for c in crns if c in here and here[c]["type"] != here[crn]["type"] and not clash(here[c], here[crn])] + [crn]


def section_fits(course, plan, prefs, locked=()):
    """Check each section on the student's campus against the other courses in the plan.

    Returns [[(section, status, reason)]], one list per class. A section fits if
    the whole plan still works with it, even if other courses have to switch
    sections. Pass the plan already limited by keep(), so that sections the
    student chose don't move. `locked` are the ones chosen for this course.
    Status is "chosen", "fits", "blocked" or "unknown".
    """
    others = [c for c in plan if c["_id"] != course["_id"]]
    chosen, stopped = set(), ""
    try:
        if build(others, prefs) is None:
            stopped = "Your other courses already conflict"
        elif len(others) < len(plan):
            chosen = {s["crn"] for s in (build(plan, prefs) or {}).get(course["_id"], [])}
    except TooManySteps:
        stopped = "Too many combinations to check"

    def check(cls, section):
        nonlocal stopped
        if section["crn"] in chosen:
            return "chosen", ""
        if not allowed(section, prefs):
            return "blocked", "Outside your days or times"
        if stopped:
            return "unknown", stopped
        one = keep(course, choose(course, locked, section["crn"]))
        try:
            if build([*others, one], prefs) is not None:
                # Choosing from another group, or at the same time, can't keep the lecture or lab chosen before.
                here = {s["crn"] for s in cls["sections"]}
                kept = choose(course, locked, section["crn"])
                lost = [s for c in course["classes"] for s in c["sections"]
                        if s["crn"] in locked and s["crn"] not in kept and s["type"] != section["type"]]
                why = "At the same time" if all(s["crn"] in here for s in lost) else "In another group"
                return "fits", f"{why}, so this replaces your {' and '.join(s['type'] for s in lost)}" if lost else ""
            if build([one], prefs) is None:
                return "blocked", "No linked section fits with it"
            clashing = [c["code"] for c in others if build([c, one], prefs) is None]
        except TooManySteps:
            stopped = "Too many combinations to check"  # the rest would be just as slow
            return "unknown", stopped
        return "blocked", f"Conflicts with {', '.join(clashing)}" if clashing else "Doesn't fit with your whole plan"

    return [[(s, *check(cls, s)) for s in cls["sections"]]
            for cls in classes_for(course, prefs["campus"])]

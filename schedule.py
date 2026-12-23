"""Pick one section of each type for every course so that nothing overlaps."""
from itertools import combinations

MAX_STEPS = 50_000


class TooManySteps(Exception):
    """The search was cut off before it reached an answer."""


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
    options = []
    for cls in course["classes"]:
        if cls["campus"] != prefs["campus"] or not cls["sections"]:
            continue
        groups = {}
        for section in cls["sections"]:
            groups.setdefault(section["type"], {})
            if allowed(section, prefs):
                # Sections at identical times are interchangeable; keep the first.
                key = repr([(m["days"], m["start"], m["end"], m["from"], m["to"]) for m in section["meetings"]])
                groups[section["type"]].setdefault(key, section)
        if all(groups.values()):
            options.append(sorted((list(g.values()) for g in groups.values()), key=len))
    return options


def build(courses, prefs):
    """Return {course _id: [sections]} without conflicts, or None if impossible."""
    options = {c["_id"]: class_options(c, prefs) for c in courses}
    order = sorted(options, key=lambda cid: sum(len(g) for groups in options[cid] for g in groups))
    steps = 0

    def place(index, groups, chosen):
        """Fill the remaining groups of the current course, then move to the next."""
        nonlocal steps
        if not groups:
            if index == len(order):
                return chosen
            for option in options[order[index]]:
                found = place(index + 1, option, chosen)
                if found is not None:
                    return found
            return None
        for section in groups[0]:
            steps += 1
            if steps > MAX_STEPS:
                raise TooManySteps
            if not any(clash(section, other) for _, other in chosen):
                found = place(index, groups[1:], chosen + [(order[index - 1], section)])
                if found is not None:
                    return found
        return None

    chosen = place(0, [], [])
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
        return f"No section of {', '.join(blocked)} fits your campus, days and times."
    pairs = [f"{a['code']} and {b['code']}" for a, b in combinations(courses, 2) if not build([a, b], prefs)]
    if pairs:
        return f"These always overlap: {'; '.join(pairs)}."
    return "These courses fit in pairs, but not all together."

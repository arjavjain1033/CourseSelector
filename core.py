"""Core requirements on top of a major: Purdue's university core for everyone, and the College of Science's.

Rules: https://www.purdue.edu/science/Current_Students/curriculum_and_degree_requirements/college-of-science-core-requirements.html
Long course lists come from core_lists.json (see core_lists.py). Short ones and
the rules are copied by hand from the pages linked there.

A course may count here and for the major, and for several of these at once.
The exception is the three in SEPARATE, which can't use the same course.
"""
import json
import re
from collections import Counter
from itertools import combinations, product
from pathlib import Path

LISTS = json.loads(Path(__file__).with_name("core_lists.json").read_text(encoding="utf-8"))
SOURCE = ("https://www.purdue.edu/science/Current_Students/curriculum_and_degree_requirements/"
          "college-of-science-core-requirements.html")
SEPARATE = ("culture", "general_education", "great_issues")

# Only one general education course may come from these subjects.
BUSINESS = {"ACCT", "AGEC", "DSB", "IBE", "REAL", "ECON", "ENTR", "FIN", "MIS", "MKTG", "OBHR", "QM", "STRT", "SCOM"}
# The language courses MyPurduePlan accepts as a two-course sequence. Later ones count as culture courses.
LANGUAGE = {f"{subject} {number}"
            for subject in "ARAB ASL CHNS FR GER HEBR ITAL JPNS KOR LATN PTGS RUSS SPAN".split()
            for number in ("10100", "10200")} | {"HEBR 12100", "HEBR 12200"}
CULTURE = set(LISTS["culture"])
GENERAL = set(LISTS["general_education"])
ISSUES = set(LISTS["great_issues"]) | {"ME 49200"}  # MyPurduePlan takes it whatever the topic

MA_LABS = ["+".join(three) for three in combinations(["MA 16290", "MA 26190", "MA 34990", "MA 41690"], 3)]
LABS = [
    "BIOL 11000+BIOL 11100",
    "BIOL 12100+BIOL 13100+BIOL 13500",
    *(f"CHM 11510+{a}+CHM 11610+{b}" for a, b in product(("CHM 11520", "CHM 11530"), ("CHM 11620", "CHM 11630"))),
    "CHM 11500+CHM 11520+CHM 12901",
    "CHM 11500+CHM 11530+CHM 12901",
    "CHM 12500+CHM 12600",
    "EAPS 11100+EAPS 11200",
    *(f"{a}+{b}" for a, b in product(("PHYS 17200", "PHYS 22000", "PHYS 23300"),
                                     ("PHYS 22100", "PHYS 27200", "PHYS 23400", "PHYS 24100+PHYS 25200"))),
]


def codes(option):
    return re.split(r"[+/]", option)


def group(name, *options, pick=1, note="", shared=False):
    return {"name": name, "pick": pick, "options": list(options), "note": note, "shared": shared}


def fits(code, option):
    """Is a course (part of) an option?"""
    span = re.match(r"^(\w+) (\d{5})-(\d{5})$", option)
    if span:
        subject, number = code.split()
        return subject == span[1] and span[2] <= number <= span[3]
    return code in codes(option)


def item(key, name, options, note="", pick=1, university=False):
    return {"key": key, "name": name, "options": list(options), "note": note, "pick": pick, "university": university}


def requirements_for(groups):
    """The core requirements for a program with these major groups."""
    # The lab sequence has to be outside the major's own science.
    subjects = Counter(g["options"][0].split()[0] for g in groups)
    home = max(("BIOL", "CHM", "EAPS", "PHYS"), key=lambda s: subjects[s])
    if not subjects[home]:
        home = None
    labs = [o for o in LABS if o.split()[0] != home]
    if "CHM 12901" in certain(groups, []):  # enough by itself, for biology majors only
        labs.insert(0, "CHM 12901")
    statistics = ["STAT 30100", "STAT 35000", "STAT 35500", "STAT 50300", "STAT 51100", "BIOL 51905"]
    computing = ["CS 17700", "CS 15900", "CS 17600", "CS 18000", "ENGR 14200", "ENGR 16200", "ECE 49500",
                 "TDM 10100+TDM 10200", *MA_LABS]
    either = "Can be one of your general education or culture courses."
    items = [
        *(item(key, name, LISTS[key], note, pick, university=True) for key, name, note, pick in [
            ("written_communication", "Written communication", "", 1),
            ("information_literacy", "Information literacy", "Most written communication courses cover it.", 1),
            ("oral_communication", "Oral communication",
             "Also the presentation half of technical writing and presentation. COM 21700 covers both halves.", 1),
            ("science", "Science", "Your lab science sequence usually covers it.", 2),
            ("humanities", "Humanities", either, 1),
            ("social_science", "Behavioral and social science", either, 1),
            ("quantitative_reasoning", "Quantitative reasoning", "", 1),
            ("science_technology_society", "Science, technology and society", "", 1),
            ("ai_competency", "AI working competency",
             "In the fall 2026 catalog. If yours is older, check whether MyPurduePlan lists it.", 1),
        ]),
        item("technical_writing", "Technical writing", [
            "COM 21700", "CHM 46200", "EDCI 49800", "ENGL 30400", "ENGL 30900", "ENGL 41900", "ENGL 42100", "ENGL 42201",
            "ENGL 42400", "ENGL 43400", "OBHR 33500",
        ], "The presentation half is met by oral communication, in the university core."),
        item("teaming", "Teambuilding and collaboration", [
            "CS 18000", "CS 17700", "CS 30700", "CS 40800", "BIOL 32800", "EAPS 32700", "EAPS 36000", "EAPS 36400", "EDCI 49800",
            "PHYS 17200", "STAT 47201", "TECH 39900", "ENGR 13000", "ENGR 13100", "ENGR 13200", "ENGR 13300", "ENGR 14100", "ENGR 16100",
            "EPCS 10000-49999", "ENTR 10000-45999", "ENTR 46001-69999", *MA_LABS,
        ], "Transfer, AP and IB credit doesn't count. An approved internship, co-op, research or Data Mine project can."),
        item("great_issues", "Great issues in science", sorted(ISSUES),
             "AP and IB credit doesn't count. BIOL 31300 is on the college's list but not in MyPurduePlan's fall 2026 audit, so ask first."),
        item("culture", "Language and culture", sorted(CULTURE | LANGUAGE),
             "Either two courses in one language plus a culture course, or three culture courses that build on each other, "
             "with at most one at the 10000 level. Study abroad or a waiver, for example for international students, can replace part of this.", 3),
        item("general_education", "General education", LISTS["general_education"],
             "At most one from business and economics subjects. Can't reuse a language and culture or great issues course.", 3),
        item("lab", "Laboratory science", labs, "One sequence, outside your major's own science."),
    ]
    # Most majors name their own statistics and programming courses; listing these again would only confuse.
    for key, name, options in (("statistics", "Statistics", statistics), ("computing", "Computing", computing)):
        if not any(meets(certain(groups, options), o) for o in options):
            items.append(item(key, name, options))
    return items


def culture_ok(courses):
    """Can these courses all count toward one way of meeting language and culture?"""
    if len(courses) > 3:
        return False
    if all(c in CULTURE for c in courses) and sum(c.split()[1] < "20000" for c in courses) <= 1:
        return True
    for subject in {c.split()[0] for c in courses if c in LANGUAGE}:
        language = [c for c in courses if c in LANGUAGE and c.split()[0] == subject][:2]
        others = [c for c in courses if c not in language]
        if len(others) <= 1 and all(c in CULTURE for c in others):
            return True
    return False


def separate(completed, courses):
    """Split courses among the three that can't share, filling as many places as possible."""
    done = set(completed)
    cultural = [c for c in courses if c in CULTURE or c in LANGUAGE]
    issues = [(), *((c,) for c in courses if c in ISSUES)]
    best, best_score = None, (-1, -1)
    for size in range(min(3, len(cultural)), -1, -1):
        for culture in combinations(cultural, size):
            if not culture_ok(culture):
                continue
            for issue in issues:
                if set(issue) & set(culture):
                    continue
                left = [c for c in courses if c in GENERAL and c not in culture and c not in issue]
                business = [c for c in left if c.split()[0] in BUSINESS][:1]
                general = [c for c in left if c.split()[0] not in BUSINESS or c in business][:3]
                used = [*culture, *general, *issue]
                score = (len(used), sum(c in done for c in used))
                if score > best_score:
                    best_score = score
                    best = {"culture": list(culture), "general_education": general, "great_issues": list(issue)}
    return best


def still_useful(key, counted, options):
    """The options that would fill another place, given what already counts."""
    options = [o for o in options if o not in counted]
    if key == "culture":
        return [o for o in options if culture_ok([*counted, o])]
    if key == "general_education" and any(c.split()[0] in BUSINESS for c in counted):
        return [o for o in options if o.split()[0] not in BUSINESS]
    return options


def certain(groups, options):
    """Courses the major will have you take anyway, whichever choices you make."""
    found = []
    for g in groups:
        if len(g["options"]) == 1 or "+" in g["options"][0] or all(o in options for o in g["options"]):
            found += g["options"][0].split("+")
    return found


def meets(courses, option):
    """The courses that complete an option, or None. Options are written as in requirements.py."""
    found = [next((c for c in courses if fits(c, part)), None) for part in codes(option)]
    return None if None in found else found


def fill(completed, courses, g):
    """(courses that count, places still open). Finished courses are used before planned ones."""
    found = []
    for have in (completed, courses):
        for option in g["options"]:
            used = meets(have, option)
            if used and len(found) < g["pick"] and not set(used) & set(found):
                found += used
                if g["pick"] == 1:
                    return found, 0
    return found, g["pick"] - len(found)


def audit_core(groups, completed, planned, university=False):
    """Check courses against the core for a program with these major groups. `university` leaves out the college's part."""
    courses = list(dict.fromkeys([*completed, *planned]))
    split = {} if university else separate(completed, courses)
    results = []
    for g in requirements_for(groups):
        if university and not g["university"]:
            continue
        key, options = g["key"], g["options"]
        if key in SEPARATE:
            found, missing = split[key], g["pick"] - len(split[key])
        else:
            found, missing = fill(completed, courses, g)
            if not found and key == "lab":  # show the sequence already started
                parts = lambda o: [c for c in o.split("+") if c in courses]
                closest = max(options, key=lambda o: len(parts(o)) / len(o.split("+")))
                if parts(closest):
                    found, options = parts(closest), [closest]
                    missing = len(closest.split("+")) - len(found)
        status = "open" if missing else "done" if all(c in completed for c in found) else "planned"
        note = g["note"]
        if status == "open" and key not in SEPARATE:
            major = certain(groups, g["options"])
            sure, short = fill(major, major, g)
            if not short:
                status, note = "covered", f"Your major's {' and '.join(sure)} will cover this."
        topics = [c for c in courses if c in LISTS["topics"].get(key, ()) and c not in found]
        if missing and topics:
            note = f"{', '.join(topics)} may count, depending on its topic. Ask your advisor. {note}"
        # Once something counts, only the warning about AP and transfer credit still matters.
        if status in ("done", "planned"):
            note = g["note"].split(". ")[0].rstrip(".") + "." if key in ("teaming", "great_issues") else ""
        results.append(g | {"courses": found, "missing": missing, "status": status, "note": note,
                            "options": still_useful(key, found, options) if missing else options})
    return results


def core_help(results, code):
    """How a course would help with the core: (points, reason, names), or None."""
    names, used_separate = [], False
    for g in results:
        if g["status"] != "open" or code in g["courses"] or (g["key"] in SEPARATE and used_separate):
            continue
        # The long lists are all plain codes, so look there before taking options apart.
        if code in g["options"] or any(fits(code, part) for o in g["options"] if len(o) > 11 for part in codes(o)):
            names.append(g["name"])
            used_separate |= g["key"] in SEPARATE
    if not names:
        return None
    # One course that covers several requirements is worth more than one that covers one.
    return 1.5 + 0.5 * len(names), f"Counts toward {', '.join(names)} (core)", names

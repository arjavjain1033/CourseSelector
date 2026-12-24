"""Rank courses for a student. Every score comes with its reasons.

Purdue.io has no prerequisites or ratings, so ranking uses major and core
requirements, interests, the subjects and levels already completed, and whether the course
fits the plan.
"""
import re
from collections import Counter

import schedule
from core import LANGUAGE, core_help
from requirements import why_needed

# Courses made up only of these are arranged with a professor, not picked from a list.
ARRANGED = {"Research", "Individual Study", "Experiential"}
# Core lists are long, so without a limit they would crowd out the major.
MAX_CORE = 4
STOPWORDS = {"a", "an", "and", "the", "of", "in", "to", "for", "with", "on"}


def words(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]


def match(interest, course):
    """Share of the interest's words found in the title or subject, from 0 to 1.

    Words match on a shared beginning, because titles are abbreviated
    ("Intro To Data Sci") and vary ("statistics", "statistical").
    """
    wanted = words(interest)
    have = words(f"{course['title']} {course['subjectName']}")

    def same(a, b):
        short, long = sorted((a, b), key=len)
        if len(short) < 3:
            return a == b
        return long.startswith(short) or (len(short) > 6 and short[:6] == long[:6])

    if not wanted:
        return 0
    return sum(any(same(w, h) for h in have) for w in wanted) / len(wanted)


def score(course, interests, completed, requirements=None):
    """Return (points, reasons)."""
    points, reasons = 0, []

    needed = why_needed(requirements, course["code"])
    if needed:
        points += needed[0]
        reasons.append(needed[1])
        if course["code"] in requirements["retake"]:
            reasons.append("Retake for a C or better")

    core = core_help(requirements["core"], course["code"]) if requirements else None
    if core:
        points += core[0]
        reasons.append(core[1])

    for interest in interests:
        share = match(interest, course)
        # Squared, so half of "machine learning" is worth much less than all of it.
        points += 5 * share ** 2
        if share == 1:
            reasons.append(f"Matches “{interest}”")

    subjects = Counter(code.split()[0] for code in completed)
    taken = subjects[course["subject"]]
    if taken:
        points += 1 + 2 * taken / len(completed)
        reasons.append(f"Builds on {taken} {course['subject']} course{'s' if taken > 1 else ''}")

    highest = max((c.split()[1] for c in completed if c.split()[0] == course["subject"]), default="0")
    step = course["level"] - int(highest[0])
    if needed:
        pass  # already ordered by the degree guide, which knows better than course numbers
    elif course["number"] < highest:
        points -= 2  # e.g. College Algebra after Calculus
    elif step == 1:
        points += 2
        reasons.append("Next level up" if taken else "Introductory level")
    elif step == 0:
        points += 1
        reasons.append("Same level as your latest")
    else:
        points -= step - 1
    return points, reasons


def recommend(candidates, interests, completed, plan, prefs, requirements=None, limit=12, important=(), picks=()):
    """Best-scoring courses that still leave a conflict-free timetable, starting with any important ones,
    then the picks for this semester."""
    # A course below the grade the major needs can be taken again.
    again = {c for c in (requirements or {}).get("retake", ()) if why_needed(requirements, c)}
    skip = (set(completed) - again) | {c["code"] for c in plan}
    ranked = []
    for course in candidates:
        types = {s["type"] for cls in course["classes"] for s in cls["sections"]}
        if course["code"] in skip or types <= ARRANGED:
            continue
        # Level II of a language needs level I: SPAN 10200 after SPAN 10100.
        first = f"{course['code'][:-3]}100"
        pick = course["code"] in picks
        if not pick and course["code"] in LANGUAGE and course["code"] != first and first not in completed:
            continue
        points, reasons = score(course, interests, completed, requirements)
        if pick or (points > 0 and reasons):
            ranked.append((points, reasons, course))
    ranked.sort(key=lambda r: (0 if r[2]["code"] in important else 1 if r[2]["code"] in picks else 2,
                               picks.index(r[2]["code"]) if r[2]["code"] in picks else 0, -r[0], r[2]["code"], r[2]["title"]))

    results, shown = [], []
    for points, reasons, course in ranked:
        # Courses that only help with the core: a few, each for something different.
        core = core_help(requirements["core"], course["code"]) if requirements else None
        extra = core and course["code"] not in picks and not why_needed(requirements, course["code"]) and not any(match(i, course) == 1 for i in interests)
        if extra and (len(shown) == MAX_CORE or core[2] in shown):
            continue
        try:
            if schedule.build(plan + [course], prefs) is None:
                continue
        except schedule.TooManySteps:
            continue
        results.append({"course": course, "score": round(points, 1), "reasons": reasons})
        if extra:
            shown.append(core[2])
        if len(results) == limit:
            break
    return results

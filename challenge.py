"""Scores a week out of 100, and sets challenges it can be rearranged to meet.

Nothing here counts clicks or visits. Everything is worked out from the sections themselves.
"""
import random
from itertools import combinations

import schedule

TARGETS = (70, 80)  # the numbers to beat, one after the other
FULL_TIME = 12
NOON = 12 * 60
STEPS = 8000  # how long to look for a week that meets a challenge before leaving it out
WEEKDAYS = range(5)


def times(section):
    """[(day, start, end)] for a section's weekly classes. One-off exams don't count."""
    return [(day, m["start"], m["end"]) for m in section["meetings"]
            if m["start"] is not None and not (m["from"] and m["from"] == m["to"]) for day in m["days"]]


def week(sections):
    """{day: [(start, end)]} in order."""
    days = {}
    for day, start, end in (t for s in sections for t in times(s)):
        days.setdefault(day, []).append((start, end))
    return {day: sorted(listed) for day, listed in sorted(days.items())}


def share(value, best, worst):
    """1 at the best value, 0 at the worst, and in between for the rest."""
    return min(1, max(0, (worst - value) / (worst - best)))


def parts(sections):
    """[{name, points, of, why}] for a week. They add up to its score."""
    days = week(sections)
    if not days:
        return []
    waiting = 0
    for listed in days.values():
        end = listed[0][1]
        for start, stop in listed[1:]:
            if start - end > 20:  # less than that is walking to the next class
                waiting += start - end
            end = max(end, stop)
    starts = [listed[0][0] for listed in days.values()]
    ends = [max(end for _, end in listed) for listed in days.values()]
    # The average day matters, so one early lab doesn't sink a good week.
    hours = sum(share(s, 10 * 60, 7.5 * 60) * .6 + share(e, 15.5 * 60, 20 * 60) * .4 for s, e in zip(starts, ends)) / len(days)
    free = sum(day not in days for day in WEEKDAYS)
    early = sum(s < 9 * 60 for s in starts)
    return [
        {"name": "Short gaps", "of": 40, "points": round(40 * share(waiting, 60, 12 * 60)),
         "why": f"{waiting / 60:.1f} hours a week between classes" if waiting else "No waiting between classes"},
        {"name": "Good hours", "of": 30, "points": round(30 * hours),
         "why": f"{early or 'No'} {'day starts' if early == 1 else 'days start'} before 9, and the latest class ends at {clock(max(ends))}"},
        {"name": "Free days", "of": 30, "points": [6, 20, 30, 30, 30, 30][free],
         "why": f"{free or 'No'} weekday{'' if free == 1 else 's'} without class"},
    ]


def clock(minutes):
    return f"{(minutes // 60 - 1) % 12 + 1}:{minutes % 60:02d} {'AM' if minutes < NOON else 'PM'}"


def score(sections):
    return sum(p["points"] for p in parts(sections))


def flat(built):
    return [s for sections in built.values() for s in sections]


def build(courses, prefs):
    try:
        return schedule.build(courses, prefs, STEPS)
    except schedule.TooManySteps:
        return None


def best(courses, prefs, tries=8, looks=12000):
    """(score, {course _id: [sections]}) of the best week found. A quick search, so a better one might exist."""
    options = {c["_id"]: schedule.class_options(c, prefs) for c in courses}
    pick, top, week = random.Random(1), 0, None
    for attempt in range(tries):
        crns = [s["crn"] for found in options.values() for groups in found for g in groups for s in g]
        some = set(pick.sample(crns, len(crns) // 3)) if attempt else set()
        now = build([c | {"placed": some} for c in courses], prefs)
        if now is None:
            continue
        points, better = score(flat(now)), True
        while better and looks > 0:
            better = False
            for i in options:
                others = [s for j, sections in now.items() if j != i for s in sections]
                for groups in options[i]:
                    held = now[i] if {s["crn"] for s in now[i]} <= {s["crn"] for g in groups for s in g} else None
                    if held is None:  # another group of linked sections: start from its first that fits
                        held = []
                        for g in groups:
                            held += [s for s in g if not any(schedule.clash(s, o) for o in [*others, *held])][:1]
                        if len(held) < len(groups):
                            continue
                    for g in groups:
                        rest = [s for s in held if s["type"] != g[0]["type"]]
                        for section in g:
                            looks -= 1
                            if any(schedule.clash(section, o) for o in [*others, *rest]):
                                continue
                            found = score([*others, *rest, section])
                            if found > points:
                                points, better, held = found, True, [*rest, section]
                                now = now | {i: held}
        if week is None or points > top:
            top, week = points, now
    return top, week


def listed(goals, most):
    """Every challenge: [{key, name, detail, goal, credits, ways}]. A week meets it when it respects one of
    the `ways`, which are the same limits students set on their own times, and has the credits."""
    off = lambda *days: {"daysOff": list(days)}
    found = []
    if goals["fast"]:
        n = min(16, most)
        found.append({"key": "fast", "name": "Fast lane", "detail": f"{n} credits or more, with a weekday free",
                      "goal": "Graduate fast", "credits": n, "ways": [off(d) for d in WEEKDAYS]})
    if goals["summersOff"]:
        n = min(15, most)
        found.append({"key": "summer", "name": "Earn your summer", "detail": f"{n} credits or more, home by 4 every day",
                      "goal": "Summers off", "credits": n, "ways": [{"latest": 16 * 60}]})
    if goals["maxCredits"] is not None:
        found.append({"key": "job", "name": "Room for a job", "detail": "Two weekdays with no class",
                      "goal": "Limited funds", "credits": 0, "ways": [off(*pair) for pair in combinations(WEEKDAYS, 2)]})
    return [{"goal": None, "credits": 0} | c for c in [
        *found,
        {"key": "friday", "name": "Long weekends", "detail": "No class on Fridays", "ways": [off(4)]},
        {"key": "late", "name": "Sleep in", "detail": "Nothing before 10", "ways": [{"earliest": 10 * 60}]},
        {"key": "early", "name": "Early finish", "detail": "Done by 3 every day", "ways": [{"latest": 15 * 60}]},
        {"key": "both", "name": "Easy life", "detail": "No Fridays, and nothing before 10", "ways": [off(4) | {"earliest": 10 * 60}]},
    ]]


def tighter(prefs, way):
    """The student's own limits together with a challenge's."""
    return prefs | {"daysOff": sorted({*prefs["daysOff"], *way.get("daysOff", [])}),
                    "earliest": max(prefs["earliest"], way.get("earliest", 0)), "latest": min(prefs["latest"], way.get("latest", 24 * 60))}


def meets(sections, prefs, challenge):
    return any(all(schedule.allowed(s, tighter(prefs, way)) for s in sections) for way in challenge["ways"])


def offered(courses, prefs, goals, credits, most):
    """The challenges worth trying: possible with these courses, and not already met by the first
    week that fits. Ones that ask for credits stay, because the load is the hard part."""
    first = build(courses, prefs)
    if first is None:
        return []
    return [c for c in listed(goals, most)
            if (c["credits"] or not meets(flat(first), prefs, c))
            and any(build(courses, tighter(prefs, way)) for way in c["ways"])]

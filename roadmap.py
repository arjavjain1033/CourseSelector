"""A suggested plan for eight semesters, from the degree guides and what's already done.

Semesters are numbered 1 (fall of year 1) to 8. Term codes are Purdue's: 202710 is
fall 2026 and 202720 is spring 2027, both in the academic year that ends in 2027.
"""
import math
from datetime import date

import autoplot
import recommend
from core import audit_core, codes, fits
from progression import CALCULUS, GUIDES

SEMESTERS = range(1, 9)
FULL_TIME = 12  # credits; a semester the student has filled this far gets no more suggestions
USUAL = 15
MOST = 18
DEGREE = 120
CREDITS = 3  # for a course we have no credit hours for
USUAL_CORE = {
    "ENGL 10600": "The usual choice, and it also covers information literacy",
    "COM 21700": "Covers technical writing and oral communication in one course",
    "COM 11400": "The usual choice, with many sections",
}


# --- Terms -------------------------------------------------------------------

def current_term(today=None):
    """The semester under way or about to start. Finals are over by these dates."""
    today = today or date.today()
    if (today.month, today.day) < (5, 10):
        return f"{today.year}20"
    if (today.month, today.day) < (12, 20):
        return f"{today.year + 1}10"
    return f"{today.year + 1}20"


def terms_from(start):
    """The eight fall and spring terms from a first fall."""
    year = int(start[:4])
    return [f"{year + n // 2}{'20' if n % 2 else '10'}" for n in range(8)]


def term_name(code):
    year = int(code[:4])
    return f"Fall {year - 1}" if code.endswith("10") else f"Spring {year}"


def starts(current):
    """The first semesters a student can choose from: up to three years ago, or next fall."""
    year = int(current[:4])
    return [f"{y}10" for y in range(year - 3, year + 2)]


def guess_start(current, completed):
    """About ten courses a year."""
    return f"{int(current[:4]) - min(len(completed) // 10, 3)}10"


def stand_in(term, synced):
    """The term whose classes to show: its own, or the newest one in the same season. None if there isn't one."""
    return term if term in synced else max((t for t in synced if t[4:] == term[4:]), default=None)


# --- What's left to take -----------------------------------------------------

def course(code, target, name="", other=()):
    return {"code": code, "name": name, "target": target, "or": list(other)}


def slot(name, target, note="", options=()):
    """A place for a course the student picks."""
    return {"code": None, "name": name, "target": target, "note": note, "options": list(options)}


def major_items(result, offered):
    """(courses the major names, places for its electives)."""
    guide = GUIDES.get(result["major"], {})
    firm, electives = [], []
    for g in result["groups"]:
        if g["status"] != "open":
            continue
        listed = [c for o in g["options"] for c in codes(o)]
        target = min((guide[c]["term"] for c in listed if c in guide), default=None)
        if autoplot.is_elective(g):
            left = [o for o in g["options"] if o not in g["courses"]]
            electives += [slot(g["name"], target or 5, options=left)] * g["missing"]
            continue
        # The option already started, or else the first one that's offered.
        best = max(g["options"], key=lambda o: (sum(c in g["courses"] for c in codes(o)), all(c in offered for c in codes(o))))
        parts = codes(best) if "+" in best else codes(best)[:1]  # "A/B" is either one
        other = [c for o in g["options"] for c in codes(o) if c not in parts] if len(parts) == 1 else []
        firm += [course(c, guide.get(c, {}).get("term") or target or 5, g["name"], other) for c in parts if c not in g["courses"]]
    return firm, electives


def core_items(core):
    """(courses to suggest for the core, places for the rest)."""
    left = {g["key"]: g for g in core if g["status"] == "open"}
    firm, slots = [], []
    if "written_communication" in left:
        firm.append(course("ENGL 10600", 1, "Written communication", ["ENGL 10800", "SCLA 10100"]))
        left.pop("information_literacy", None)  # those cover it too
    if "technical_writing" in left and "oral_communication" in left:
        firm.append(course("COM 21700", 4, "Technical writing and presentation"))
        del left["technical_writing"], left["oral_communication"]
    elif "oral_communication" in left:
        firm.append(course("COM 11400", 2, "Oral communication", ["SCLA 10200"]))
    if "lab" in left:
        g = left["lab"]
        started = codes(g["options"][0]) if g["courses"] else []
        if started:
            firm += [course(c, 2, g["name"]) for c in started if c not in g["courses"]]
        else:
            slots += [slot(g["name"], 2, "Two courses with labs, in one science")] * 2
        left.pop("science", None)
    general = left.get("general_education", {"missing": 0})["missing"]
    culture = left.get("culture", {"missing": 0})["missing"]
    # These two are usually met by a general education or culture course, so they don't need their own place.
    double = [left.pop(k)["name"].lower() for k in ("humanities", "social_science") if k in left and general + culture]
    for i in range(general):
        slots.append(slot("General education", 1, f"Pick one that also counts as {double[i]}" if i < len(double) else ""))
    for i in range(culture):
        also = double[general + i:general + i + 1]
        slots.append(slot("Language and culture", 1, f"Pick one that also counts as {also[0]}" if also else ""))
    late = {"great_issues": 6, "technical_writing": 4}
    done = {"written_communication", "oral_communication", "lab", "general_education", "culture"}
    for key, g in left.items():
        if key not in done:
            slots += [slot(g["name"], late.get(key, 1), options=g["options"] if len(g["options"]) <= 20 else ())] * g["missing"]
    return firm, slots


# --- Putting it into semesters -----------------------------------------------

def suggest(result, completed, chosen, now, credits, seasons, interests=(), titles=None, auto=None):
    """({semester: [item]}, [items that didn't fit]).

    `result` comes from audit() with every chosen course counted as planned, or is
    None for a major without requirements. `chosen` is {semester: [code]}. `now` is
    the first semester that can still be planned. `seasons` is {code: {"10", "20"}}
    for the terms we have classes for.

    `auto` turns on auto plot, which names a course for the places the guide leaves open:
    {"table": from autoplot.course_table(), "check": audit with more courses planned,
    "usual": the major's own interests}.
    """
    titles = titles or {}
    if result:
        firm, slots = major_items(result, seasons)
        more, core_slots = core_items(result["core"])
    else:
        planned = [c for listed in chosen.values() for c in listed]
        firm, slots = [], []
        more, core_slots = core_items([g for g in audit_core([], completed, planned) if g["university"]])
    worth = lambda item: credits.get(item["code"], CREDITS)
    taken = {c for listed in chosen.values() for c in listed}
    firm = list({i["code"]: i for i in reversed([*firm, *more]) if i["code"] not in taken}.values())[::-1]
    slots += core_slots
    major = result["major"] if result else ""
    plotter = None
    if auto:
        table = auto["table"]
        for item in more:  # the usual courses for the core are top picks too
            item |= {"pick": True, "why": [USUAL_CORE.get(item["code"], f"The next course in your {item['name'].lower()}")]}
        plotter = autoplot.Plotter(major, table, interests, auto["usual"], {*completed, *taken, *(i["code"] for i in firm)})
        named = [i["code"] for i in firm]
        picks, after = plotter.requirements(lambda more: auto["check"]([*named, *more]))
        # Whatever has no suitable course stays the student's choice.
        slots = [*picks, *major_items(after, seasons)[1], *core_items(after["core"])[1]]
        credits = {c["code"]: c["credits"] for c in table.values() if c["credits"]} | credits

    guide = GUIDES.get(major, {})
    plan = {n: [] for n in SEMESTERS}
    load = {n: sum(credits.get(c, CREDITS) for c in chosen.get(n, ())) for n in SEMESTERS}
    free = [n for n in SEMESTERS if n >= now and load[n] < FULL_TIME]
    known = {i["code"] for i in firm} | taken

    def waiting(item):
        """How many of the other courses can't be taken until this one is."""
        found, look = set(), [item["code"]]
        while look:
            before = look.pop()
            for i in firm:
                if i["code"] not in found and any(before in need for need in guide.get(i["code"], {}).get("needs", ())):
                    found.add(i["code"])
                    look.append(i["code"])
        return len(found)

    def target(item):
        """The guide's semester, moved if the course isn't offered in that season."""
        when, season = item["target"], seasons.get(item["code"])
        if season and ("20" if when % 2 == 0 else "10") not in season:
            when += -1 if when == 8 else 1
        return when

    firm.sort(key=lambda i: (target(i), -waiting(i)))
    have = set(completed) - set(result["retake"] if result else ())
    for n in SEMESTERS:
        before = set(have)
        for level in (2, 1):  # finishing a calculus course covers the ones before it
            if before & CALCULUS[level]:
                before |= CALCULUS[level - 1]
        if n in free:
            for item in list(firm):
                needs = guide.get(item["code"], {}).get("needs", ())
                # A prerequisite the app knows nothing about can't be waited for.
                ready = all(before & set(need) or not known & set(need) for need in needs)
                season = seasons.get(item["code"])
                offered = not season or ("20" if n % 2 == 0 else "10") in season
                if target(item) <= n and ready and offered and load[n] + worth(item) <= MOST:
                    plan[n].append(item)
                    load[n] += worth(item)
                    have.add(item["code"])
                    firm.remove(item)
        have |= set(chosen.get(n, ()))

    unplaced = list(firm)
    def spread(items):
        """Give each one the lightest semester it can go in, away from others like it."""
        needed = {c for i in items if i["code"] for need in autoplot.needs(i["code"], major, table) for c in need} if auto else set()
        codes_here = {i["code"] for i in items if i["code"]}
        sequence = lambda i: bool(i["code"]) and (i["code"] in needed or any(
            need & codes_here for need in autoplot.needs(i["code"], major, table)))
        for item in sorted(items, key=lambda i: not sequence(i)):  # sequences first, so both halves fit
            code = item["code"]
            size = worth(item)
            can = [n for n in free if load[n] + size <= MOST and (not code or fits_in(code, n))]
            can = [n for n in can if n >= item["target"]] or (can if code else [])
            if not can and code:  # keep the place, without the course
                item = slot(item["name"], 1)
                code, size, can = None, CREDITS, [n for n in free if load[n] + CREDITS <= MOST]
            if not can:
                unplaced.append(item)
                continue
            if sequence(item) or item.get("early"):  # sequences, and ones the guide dates, go early and close together
                n = min((n for n in can if load[n] + size <= USUAL + 1), default=min(can))
            else:
                n = min(can, key=lambda n: (load[n] + 2 * sum(i["name"] == item["name"] for i in plan[n]), n))
            plan[n].append(item)
            load[n] += size

    def fits_in(code, n):
        season = seasons.get(code) or table[code]["seasons"]
        before = {*completed, *(c for m in range(1, n) for c in chosen.get(m, ())), *(i["code"] for m in range(1, n) for i in plan[m] if i["code"])}
        for level in (2, 1):
            if before & CALCULUS[level]:
                before |= CALCULUS[level - 1]
        both = len({x for c in table.values() for x in c["seasons"]}) > 1 if auto else False
        return (not both or ("20" if n % 2 == 0 else "10") in season) and autoplot.ready(code, major, table, before)

    spread(slots)
    behind = sum(credits.get(c, CREDITS) for c in set(completed) - taken) + sum(load.values())
    room = sum(max(0, int(USUAL - load[n] + 1) // CREDITS) for n in free)
    electives = min(max(0, math.ceil((DEGREE - behind) / CREDITS)), room)
    named = plotter.electives(electives) if auto else []
    spread(named + [slot("Elective" if result else "Major or elective course", 1)] * (electives - len(named)))
    if auto:
        mark_prerequisites(plan, chosen, major, table)
    ideas(plan, interests, titles, known | set(completed))
    return plan, unplaced


def mark_prerequisites(plan, chosen, major, table):
    """Note on each suggested course what later in the plan can't be taken without it."""
    for n, items in plan.items():
        later = [c for m in range(n + 1, 9) for c in [*(i["code"] for i in plan[m] if i["code"]), *chosen.get(m, ())]]
        for i, item in enumerate(items):
            if item["code"]:
                items[i] = item | {"before": [c for c in later if any(item["code"] in need for need in autoplot.needs(c, major, table))]}


def ideas(plan, interests, titles, used):
    """For places with a short list of courses, name one that matches the student's interests."""
    used = set(used)
    for n, items in plan.items():
        for i, item in enumerate(items):
            if item["code"]:
                continue
            ranked = []
            for o in item["options"]:
                code = codes(o)[0]
                if "+" in o or code in used or code not in titles:
                    continue
                points = max((recommend.match(x, {"title": titles[code], "subjectName": ""}) for x in interests), default=0)
                if points == 1:
                    ranked.append(code)
            items[i] = item | {"idea": min(ranked) if ranked else None}
            if ranked:
                used.add(min(ranked))


def place_completed(major, completed, count, taken=None):
    """{semester: [code]} for finished courses. `taken` has the semesters the student gave.

    The rest are spread over the past in the degree guide's order, only for showing them.
    """
    taken = taken or {}
    places = {n: [] for n in range(1, count + 1)}
    if not count:
        return {}
    guide = GUIDES.get(major, {})
    rest = []
    for code in completed:
        n = taken.get(code) or guide.get(code, {}).get("term", 9)
        if n <= count:
            places[n].append(code)
        else:
            rest.append(code)
    for code in sorted(rest, key=lambda c: (c.split()[1], c)):
        places[min(places, key=lambda n: (len(places[n]), n))].append(code)
    return places

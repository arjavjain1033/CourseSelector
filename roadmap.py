"""A suggested plan from the first semester to graduation, from the degree guides and what's already done.

The student's semesters are numbered from 1, whichever term they start in, and summers count
when they're used. The guides have eight semesters, 1 being fall of year 1; make_pace() says
how far along the guide each of the student's semesters is, and how much fits in it.
Term codes are Purdue's: 202710 is fall 2026, 202720 is spring 2027 and 202730 is summer
2027, all in the academic year that ends in 2027, so they sort by date.
"""
import math
from datetime import date

import autoplot
import recommend
from core import audit_core, codes, fits
from progression import CALCULUS, GUIDES

SEMESTERS = range(1, 9)  # the guides' semesters
FULL_TIME = 12  # credits; a semester the student has filled this far gets no more suggestions
USUAL = 15
MOST = 18
SUMMER_USUAL, SUMMER_MOST = 6, 9
LEAST_CAP = 6  # the lowest credit limit a student can set, so that a 5-credit course still fits
DEGREE = 120  # credits, for a student without a major
CREDITS = 3  # for a course we have no credit hours for
USUAL_CORE = {
    "ENGL 10600": "The usual choice, and it also covers information literacy",
    "COM 21700": "Covers technical writing and oral communication in one course",
    "COM 11400": "The usual choice, with many sections",
}


# --- Terms -------------------------------------------------------------------

def current_term(today=None):
    """The fall, spring or summer under way or about to start. Finals are over by these dates."""
    today = today or date.today()
    if (today.month, today.day) < (5, 10):
        return f"{today.year}20"
    if (today.month, today.day) < (8, 8):
        return f"{today.year}30"
    if (today.month, today.day) < (12, 20):
        return f"{today.year + 1}10"
    return f"{today.year + 1}20"


def is_summer(term):
    return term.endswith("30")


def terms_from(start, count=8):
    """This many fall and spring terms, from either one."""
    first = 2 * int(start[:4]) + start.endswith("20")
    return [f"{n // 2}{'20' if n % 2 else '10'}" for n in range(first, first + count)]


def plan_terms(start, end, summers=False, extra=()):
    """Every term from the first to graduation. Without summers, only the summers in `extra` are kept."""
    regular = [t for t in terms_from(start, 40) if t <= end]
    between = {f"{t[:4]}30" for t in regular if t.endswith("20")}
    return sorted([*regular, *(t for t in between if t <= end and (summers or t in extra))])


def years_of(terms):
    """The student's year, from 1, for each term. A summer belongs to the year before it."""
    found, regular = [], 0
    for t in terms:
        regular += not is_summer(t)
        found.append((regular + 1) // 2)
    return found


def term_name(code):
    year = int(code[:4])
    return f"Fall {year - 1}" if code.endswith("10") else f"{'Summer' if is_summer(code) else 'Spring'} {year}"


def starts(current):
    """The first semesters a student can choose from: up to six years ago, or two years ahead."""
    return terms_from(f"{int(current[:4]) - 6}10", 17)


def guess_start(current, completed):
    """About ten courses a year."""
    return f"{int(current[:4]) + is_summer(current) - min(len(completed) // 10, 3)}10"


def usual_end(start, current):
    """Graduation after four years, or the next spring for someone who is past that."""
    end = terms_from(start)[-1]
    return end if end >= current else f"{int(current[:4]) + is_summer(current)}20"


def graduations(start, current, summers=False):
    """The last semesters a student can choose from: not over yet, and up to eight years after starting or six from now."""
    regular = terms_from(start, 16)
    latest = max(regular[-1], f"{int(current[:4]) + 6}20")
    return [t for t in plan_terms(start, latest, summers) if t >= max(regular[1], current)]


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
        target = min((guide[c]["term"] for c in listed if c in guide), default=None) or g.get("term")
        if autoplot.is_elective(g):
            left = [o for o in g["options"] if o not in g["courses"]]
            electives += [slot(g["name"], target or 5, options=() if g.get("broad") else left)] * g["missing"]
            continue
        # The option already started, or else the first one that's offered.
        best = max(g["options"], key=lambda o: (sum(c in g["courses"] for c in codes(o)), all(c in offered for c in codes(o))))
        parts = codes(best) if "+" in best else codes(best)[:1]  # "A/B" is either one
        other = [c for o in g["options"] for c in codes(o) if c not in parts] if len(parts) == 1 else []
        firm += [course(c, guide.get(c, {}).get("term") or target or 5, g["name"], other) for c in parts if c not in g["courses"]]
    return firm, electives


def share(core, slots, result):
    """(core requirements, places) once the major's general education places also cover what they can of the core."""
    wide = [i for i, s in enumerate(slots) if s["name"] == "General education"]
    also = [g for g in core if g["key"] in ("humanities", "social_science", "science_technology_society") and g["status"] == "open"][:len(wide)]
    slots = list(slots)
    for i, g in zip(wide, also):
        slots[i] = slots[i] | {"note": f"Pick one that also counts as {g['name'].lower()}"}
    return ([g for g in core if g not in also], slots) if result["college"] != "College of Science" else (core, slots)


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

def make_pace(terms, now=1, done=0, fast=False, cap=None, degree=DEGREE):
    """How much each semester holds, and how far along the degree guide it is.

    `done` is the credits already earned. `fast` fills every semester. `cap` is the most
    credits a semester the student can pay for.
    """
    numbers = range(1, len(terms) + 1)
    summer = {n: is_summer(t) for n, t in zip(numbers, terms)}
    most = {n: min(SUMMER_MOST if summer[n] else MOST, cap or MOST) for n in numbers}
    usual = most if fast else {n: min(SUMMER_USUAL if summer[n] else USUAL, most[n]) for n in numbers}
    # Someone in a hurry only stops adding to a semester when no other course would fit.
    full = {n: most[n] - 2 if fast else min(SUMMER_USUAL if summer[n] else FULL_TIME, most[n]) for n in numbers}
    regular = sum(not s for s in summer.values())
    stage, count = {}, 0
    for n in numbers:  # the guide's eight semesters, stretched or squeezed into the student's
        count += not summer[n]
        stage[n] = min(8, math.ceil(count * 8 / regular) + summer[n])
    if fast:  # by credits instead, as if one semester further along
        for n in numbers:
            if n >= now:
                done += most[n]
                stage[n] = max(stage[n], min(8, math.ceil(done * 8 / degree) + 1))
    return {"seasons": {n: t[4:] for n, t in zip(numbers, terms)}, "stage": stage, "usual": usual, "most": most, "full": full, "fast": fast}


def runs(season, seasons):
    """Is a course taught in this season? `seasons` are the ones we've seen it in.

    Not knowing is fine for fall and spring, but few courses run in summer.
    """
    if season == "30":
        return "30" in (seasons or ())
    regular = set(seasons or ()) - {"30"}
    return not regular or season in regular


def suggest(result, completed, chosen, now, credits, seasons, interests=(), titles=None, auto=None, pace=None, extra=0):
    """({semester: [item]}, [items that didn't fit]).

    `result` comes from audit() with every chosen course counted as planned, or is
    None for a major without requirements. `chosen` is {semester: [code]}. `now` is
    the first semester that can still be planned. `seasons` is {code: {"10", "20", "30"}}
    for the terms we have classes for. `pace` comes from make_pace(), and is four years
    from a fall if it's left out. `extra` is credits earned without a course number.

    `auto` turns on auto plot, which names a course for the places the guide leaves open:
    {"table": from autoplot.course_table(), "check": audit with more courses planned,
    "usual": the major's own interests}.
    """
    titles = titles or {}
    pace = pace or make_pace(terms_from("202710"))
    season_of, stage, usual, most = pace["seasons"], pace["stage"], pace["usual"], pace["most"]
    numbers = list(season_of)
    if result:
        firm, slots = major_items(result, seasons)
        core, slots = share(result["core"], slots, result)
        more, core_slots = core_items(core)
    else:
        planned = [c for listed in chosen.values() for c in listed]
        firm, slots = [], []
        more, core_slots = core_items([g for g in audit_core([], completed, planned) if g["university"]])
    worth = lambda item: credits.get(item["code"], CREDITS)
    taken = {c for listed in chosen.values() for c in listed}
    firm = list({i["code"]: i for i in reversed([*firm, *more]) if i["code"] not in taken}.values())[::-1]
    slots += core_slots
    known_major = bool(result and result["checked"])
    major = result["major"] if known_major else ""
    plotter = None
    if auto:
        table = auto["table"]
        for item in more:  # the usual courses for the core are top picks too
            item |= {"pick": True, "why": [USUAL_CORE.get(item["code"], f"The next course in your {item['name'].lower()}")]}
        plotter = autoplot.Plotter(major, table, interests, auto["usual"], {*completed, *taken, *(i["code"] for i in firm)})
        named = [i["code"] for i in firm]
        picks, after = plotter.requirements(lambda more: auto["check"]([*named, *more]))
        # Whatever has no suitable course stays the student's choice.
        core, left = share(after["core"], major_items(after, seasons)[1], after) if known_major else (after["core"], [])
        slots = [*picks, *left, *core_items(core)[1]]
        credits = {c["code"]: c["credits"] for c in table.values() if c["credits"]} | credits

    guide = GUIDES.get(major, {})
    plan = {n: [] for n in numbers}
    load = {n: sum(credits.get(c, CREDITS) for c in chosen.get(n, ())) for n in numbers}
    summer_known = any("30" in s for s in seasons.values())  # otherwise there's nothing to suggest in one
    free = [n for n in numbers if n >= now and load[n] < pace["full"][n] and (season_of[n] != "30" or summer_known)]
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
        """The student's semester that matches the guide's, moved if the course isn't offered in that season."""
        offered = [n for n in numbers if runs(season_of[n], seasons.get(item["code"]))]
        return next((n for n in offered if stage[n] >= item["target"]), offered[-1] if offered else numbers[-1])

    # In a hurry, the longest chain of prerequisites decides how soon it all ends.
    firm.sort(key=lambda i: (-waiting(i), target(i)) if pace["fast"] else (target(i), -waiting(i)))
    have = set(completed) - set(result["retake"] if result else ())
    for n in numbers:
        before = set(have)
        for level in (2, 1):  # finishing a calculus course covers the ones before it
            if before & CALCULUS[level]:
                before |= CALCULUS[level - 1]
        if n in free:
            for item in list(firm):
                needs = guide.get(item["code"], {}).get("needs", ())
                # A prerequisite the app knows nothing about can't be waited for.
                ready = all(before & set(need) or not known & set(need) for need in needs)
                offered = runs(season_of[n], seasons.get(item["code"]))
                if target(item) <= n and ready and offered and load[n] + worth(item) <= most[n]:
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
            can = [n for n in free if load[n] + size <= most[n] and (not code or fits_in(code, n))]
            can = [n for n in can if stage[n] >= item["target"]] or can  # earlier than the guide is better than not at all
            if not can and code:  # keep the place, without the course
                item = slot(item["name"], 1)
                code, size, can = None, CREDITS, [n for n in free if load[n] + CREDITS <= most[n]]
            if not can:
                unplaced.append(item)
                continue
            if sequence(item) or item.get("early"):  # sequences, and ones the guide dates, go early and close together
                n = min((n for n in can if load[n] + size <= usual[n] + 1), default=min(can))
            elif pace["fast"]:
                n = min(can)
            else:  # the lightest for its season
                n = min(can, key=lambda n: ((load[n] + 2 * sum(i["name"] == item["name"] for i in plan[n])) / usual[n], n))
            plan[n].append(item)
            load[n] += size

    def fits_in(code, n):
        season = seasons.get(code) or table[code]["seasons"]
        before = {*completed, *(c for m in range(1, n) for c in chosen.get(m, ())), *(i["code"] for m in range(1, n) for i in plan[m] if i["code"])}
        for level in (2, 1):
            if before & CALCULUS[level]:
                before |= CALCULUS[level - 1]
        both = len({x for c in table.values() for x in c["seasons"]} - {"30"}) > 1 if auto else False
        here = season_of[n] in season if both or season_of[n] == "30" else True
        return here and autoplot.ready(code, major, table, before)

    spread(slots)
    behind = extra + sum(credits.get(c, CREDITS) for c in set(completed) - taken) + sum(load.values())
    room = sum(max(0, int(min(usual[n] + 1, most[n]) - load[n]) // CREDITS) for n in free)
    electives = min(max(0, math.ceil(((result["credits"] if result else DEGREE) - behind) / CREDITS)), room)
    named = plotter.electives(electives) if auto else []
    spread(named + [slot("Elective" if known_major else "Major or elective course", 1)] * (electives - len(named)))
    if auto:
        mark_prerequisites(plan, chosen, major, table)
    ideas(plan, interests, titles, known | set(completed))
    return plan, unplaced


def mark_prerequisites(plan, chosen, major, table):
    """Note on each suggested course what later in the plan can't be taken without it."""
    for n, items in plan.items():
        later = [c for m in plan if m > n for c in [*(i["code"] for i in plan[m] if i["code"]), *chosen.get(m, ())]]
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


def place_completed(major, completed, count, taken=None, pace=None):
    """{semester: [code]} for finished courses. `taken` has the semesters the student gave.

    The rest are spread over the past in the degree guide's order, only for showing them.
    """
    taken = taken or {}
    pace = pace or make_pace(terms_from("202710"))
    places = {n: [] for n in range(1, count + 1)}
    if not count:
        return {}
    guide = GUIDES.get(major, {})
    regular = [n for n in places if pace["seasons"][n] != "30"]
    rest = []
    for code in completed:
        n = taken.get(code) or next((n for n in regular if code in guide and pace["stage"][n] >= guide[code]["term"]), None)
        if n in places:
            places[n].append(code)
        else:
            rest.append(code)
    for code in sorted(rest, key=lambda c: (c.split()[1], c)):
        places[min(regular, key=lambda n: (len(places[n]), n))].append(code)
    return places

"""Auto plot: name a real course for every place in the degree the guides leave open.

Each pick comes from the approved list for its requirement and is offered on the student's
campus. The best pick matches their interests, covers more than one requirement, and has
many sections. After every pick the whole degree is checked again, so rules such as "a
general education course can't also be a culture course" always hold.
"""
import re
from functools import lru_cache
from os.path import commonprefix

import recommend
from core import CULTURE, LANGUAGE, SEPARATE, codes, fits
from progression import GUIDES
from purdue_live import prerequisites_met

LANGUAGES = {"American Sign Language": "ASL", "Arabic": "ARAB", "Chinese": "CHNS", "French": "FR", "German": "GER",
             "Hebrew": "HEBR", "Italian": "ITAL", "Japanese": "JPNS", "Korean": "KOR", "Latin": "LATN",
             "Portuguese": "PTGS", "Russian": "RUSS", "Spanish": "SPAN"}
SOONEST = {0: 1, 1: 1, 2: 2, 3: 4, 4: 5}  # the first semester a course of each level is suggested; 7 for graduate courses
# Changing topics, or only open to some students.
NOT_FOR_ALL = re.compile(r"topics|seminar|research|internship|honors|independent|study abroad|co-?op\b|thesis|special|"
                         r"practicum|student teaching|orientation|capstone|senior design|for .*(?:majors|engineers)|learning community", re.I)
CLOSED = {"HONR", "AFT", "MSL", "NS", "NUR", "PHRM", "PHPR", "NUPH", "CLPH", "VM", "VCS", "BMS", "CPB", "SA", "EPCS", "AT"}
SAME = [{"CS 25100", "CS 25300"}]  # data structures: the CS version, and the data science and AI one


def course_table(docs, campus):
    """{code: facts} for courses the student could be told to take. `docs` are offerings from each season's newest term."""
    table, titles = {}, {}
    for d in docs:
        types = [t for c in d["classes"] if c["campus"] == campus for t in c["types"] if t not in recommend.ARRANGED]
        if not types:
            continue
        titles.setdefault((d["code"], d["term"]), set()).add(d["title"])
        c = table.setdefault(d["code"], {
            "code": d["code"], "subject": d["code"].split()[0], "number": d["code"].split()[1], "title": d["title"],
            "subjectName": d.get("subjectName") or "", "level": d.get("level") or 0, "credits": d["credits"] or 0,
            "seasons": set(), "sections": 0, "prerequisites": None})
        c["seasons"].add(d["term"][4:])
        c["sections"] += len(types)
        c["prerequisites"] = d.get("prerequisites") or c["prerequisites"]
    for (code, _), names in titles.items():
        if len(names) > 1:  # a number used for changing topics
            table.pop(code, None)
    by_name = {(c["subject"], c["title"].lower()): c["code"] for c in table.values()}
    for c in table.values():
        numeral = re.search(r" (II|III)$", c["title"], re.I)
        first = by_name.get((c["subject"], c["title"][:-1].lower())) if numeral else None
        c["follows"] = first if first and first < c["code"] else None
    return table


def _known_needs():
    """Prerequisites named by any degree guide, for courses the student's own guide doesn't cover."""
    found = {}
    for guide in GUIDES.values():
        for code, facts in guide.items():
            if len(facts["needs"]) > len(found.get(code, ())):
                found[code] = facts["needs"]
    return found


KNOWN_NEEDS = _known_needs()


def needs(code, major, table):
    """[one of each of these sets is needed first], as far as we know."""
    guide = GUIDES.get(major, {})
    found = [set(n) for n in (guide[code]["needs"] if code in guide else KNOWN_NEEDS.get(code, ()))]
    if table.get(code, {}).get("follows"):
        found.append({table[code]["follows"]})
    if code in LANGUAGE and code.endswith("200"):
        found.append({f"{code[:-3]}100"})
    return [n | {c for same in SAME if n & same for c in same} for n in found]


def ready(code, major, table, have):
    if any(not n & have for n in needs(code, major, table)):
        return False
    rows = table.get(code, {}).get("prerequisites")  # only for courses someone checked with Purdue
    return not rows or prerequisites_met(rows, have) is not False


@lru_cache(maxsize=100_000)
def _match(interest, title, subject):
    """Share of the interest's words in the title or subject. Stricter than search: endings may differ, but not much else."""
    wanted, have = recommend.words(interest), recommend.words(f"{title} {subject}")

    def same(a, b):
        shared = len(commonprefix((a, b)))
        return a == b or (shared >= 4 and shared >= .7 * max(len(a), len(b)))

    return sum(any(same(w, h) for h in have) for w in wanted) / len(wanted) if wanted else 0


def matching(course, interests):
    """(the interest that suits a course best, how well from 0 to 1)."""
    return max(((i, _match(i, course["title"], course["subjectName"])) for i in interests), key=lambda m: m[1], default=("", 0))


class Plotter:
    def __init__(self, major, table, interests, usual, have):
        self.major, self.table = major, table
        self.languages = {LANGUAGES[i] for i in interests if i in LANGUAGES}
        self.interests = [i for i in interests if i not in LANGUAGES]
        self.usual = usual  # the major's own interests, for a student who hasn't chosen any
        self.have = set(have)
        self.refused = set()

    def item(self, code, name, why, target=1):
        level = self.table[code]["level"]
        return {"code": code, "name": name, "or": [], "pick": True, "why": why, "target": max(target, SOONEST.get(level, 7))}

    def suits(self, course):
        """(points, reasons) for how well a course suits the student."""
        interest, share = matching(course, self.interests)
        points = 6 * share ** 2 if share >= .5 else 0
        if share == 1:
            return points, [f"Matches “{interest}”"]
        interest, share = matching(course, self.usual)
        return points + (2 if share == 1 else 0), ["Close to your major"] if share == 1 else []

    def usable(self, code, named=False):
        """`named` is for courses the student's own major asks for, which are open to them."""
        c = self.table.get(code)
        return bool(c) and code not in self.have and code not in self.refused and (named or c["subject"] not in CLOSED)

    def with_prerequisite(self, code):
        """[courses to add], including one missing prerequisite if that is all it takes; None if it can't be taken."""
        if ready(code, self.major, self.table, self.have):
            return [code]
        for n in needs(code, self.major, self.table):
            for first in sorted(n - self.have):
                if self.usable(first) and ready(first, self.major, self.table, self.have) and ready(code, self.major, self.table, self.have | {first}):
                    return [first, code]
        return None

    def for_group(self, g, left):
        """The best items for one open requirement, or None. `left` are all the open core requirements."""
        elective = "key" not in g  # a place in the major rather than the core
        others = [o for o in left if o["key"] != g.get("key") and o["key"] not in SEPARATE]
        lists = [(o["name"], {part for x in o["options"] for part in codes(x) if "-" not in part},
                  [x for x in o["options"] if "-" in x]) for o in others]
        started = next((c for c in g["courses"] if c in LANGUAGE), None) if g.get("key") == "culture" else None
        best = None
        for option in g["options"]:
            span = "-" in option
            if span:
                ways = [[c] for c in self.table if fits(c, option)]
            elif "+" in option:
                ways = [[c for c in codes(option) if c not in self.have]]
            else:
                ways = [[c] for c in codes(option)] if not set(codes(option)) & self.have else []
            for way in ways:
                if not way or not all(self.usable(c, elective and not g.get("broad")) for c in way):
                    continue
                facts = [self.table[c] for c in way]
                points, why = 0, []
                if len(way) == 1 and (facts[0]["credits"] < 3 or NOT_FOR_ALL.search(facts[0]["title"])):
                    if not elective:
                        continue
                    points = -5 if NOT_FOR_ALL.search(facts[0]["title"]) else -1  # the major lists it, so only if there's nothing better
                for c in facts:
                    more, reasons = self.suits(c)
                    points += more / len(facts)
                    why += [r for r in reasons if r not in why]
                    points += min(c["sections"], 20) / 20 / len(facts)
                also = [name for name, singles, spans in lists if any(c in singles or any(fits(c, x) for x in spans) for c in way)]
                points += 2 * min(len(also), 2)
                if also and not elective:
                    why.append(f"Also covers {' and '.join(also[:2])}")
                top = max(c["level"] for c in facts)
                points -= (max(0, top - 4) * 5 if elective else [0, 0, .3, 1.5, 3][min(top, 4)] + 3 * (top > 4)) + (len(way) - 1) * .5
                if g.get("key") == "culture" and way[0] in LANGUAGE:
                    code, subject = way[0], facts[0]["subject"]
                    second = f"{code[:-3]}200"
                    if started:
                        if subject != started.split()[0] or code != second:
                            continue
                        points, why = points + 20, [f"Continues {started}"]
                    elif code == second or second not in self.table:
                        continue
                    else:
                        points += 8 * (subject in self.languages) + 2 + min(self.table[second]["sections"] + facts[0]["sections"], 40) / 20
                        why = ["The language you chose" if subject in self.languages else "Has the most classes to choose from. Add a language to your interests for a different one"]
                adding = []
                have = set(self.have)
                for code in way:
                    parts = self.with_prerequisite(code) if elective else [code] if ready(code, self.major, self.table, have | set(way)) else None
                    if parts is None:
                        break
                    adding += parts
                else:
                    points -= 2 * (len(adding) - len(way))
                    rank = (points, [-ord(x) for x in way[0]])
                    if best is None or rank > best[0]:
                        best = rank, way, adding, why or ["On the approved list, with many sections"]
        if not best:
            return None
        _, way, adding, why = best
        target = min((GUIDES[self.major][c]["term"] for o in g["options"] for c in codes(o) if c in GUIDES.get(self.major, {})), default=g.get("term", 5)) if elective else {
            "great_issues": 6, "technical_writing": 4}.get(g["key"], 1)
        dated = elective and any(c in GUIDES.get(self.major, {}) for o in g["options"] for c in codes(o))
        return [self.item(c, g["name"], why, target) | {"early": dated} if c in way else self.prerequisite(c, way[0]) for c in adding]

    def prerequisite(self, code, later):
        return self.item(code, "Prerequisite", [f"{later} needs it first"])

    def requirements(self, check):
        """Picks for every open requirement. `check(codes)` audits the degree with those added."""
        added, stuck = [], set()
        short = lambda r: sum(g["missing"] for g in [*r["groups"], *r["core"]])
        result = check([])
        order = {"culture": 0, "general_education": 1, "great_issues": 2, "lab": 3}
        while len(added) < 40:
            left = [g for g in result["core"] if g["status"] == "open"]
            groups = [(("major", i), g) for i, g in enumerate(result["groups"]) if g["status"] == "open"]
            groups += sorted(((g["key"], g) for g in left), key=lambda x: order.get(x[0], 4))
            at = next(((k, g) for k, g in groups if k not in stuck), None)
            if not at:
                break
            items = self.for_group(at[1], left)
            if not items:
                stuck.add(at[0])
                continue
            after = check([i["code"] for i in [*added, *items]])
            if short(after) >= short(result):
                self.refused.add(items[-1]["code"])  # it didn't count after all
                continue
            added += items
            self.have |= {i["code"] for i in items}
            result = after
        return added, result

    def electives(self, count):
        """Courses for free choices: the student's interests, then the major's, then popular introductions."""
        items = self.by_interest(self.interests, count, "Matches “{}”")
        if self.major:
            items += self.by_interest([i for i in self.usual if i not in self.interests], count - len(items), "“{}” goes well with your major")
            items += self.by_interest([""], count - len(items), "A popular introduction to something new")
        return items

    def by_interest(self, wanted, count, reason):
        """One course for each interest in turn. An empty interest is any introductory course."""
        if count <= 0:
            return []
        highest, top = {}, {}
        for code in self.have:
            subject, number = code.split()
            highest[subject] = max(highest.get(subject, ""), number)
            top[subject] = max(top.get(subject, 0), int(number[0]))
        ranked = {i: [] for i in wanted}
        for c in self.table.values():
            if not self.usable(c["code"]) or not 3 <= c["credits"] <= 4 or NOT_FOR_ALL.search(c["title"]):
                continue
            # Later in the same subject than what they have, and no big jump.
            if c["number"] <= highest.get(c["subject"], "") or c["level"] > min(max(2, top.get(c["subject"], 0) + 1), 4):
                continue
            for i in wanted:
                if c["level"] == 1 if not i else _match(i, c["title"], c["subjectName"]) == 1:
                    named = _match(i, c["title"], "") == 1
                    ranked[i].append((2 * named + min(c["sections"], 20) / 20 - .3 * max(0, c["level"] - 2), c["code"]))
        items = []
        subjects = set()
        lists = [sorted(r, key=lambda x: (-x[0], x[1])) for r in ranked.values()]
        while any(lists) and len(items) < count:
            for interest, options in zip(wanted, lists):
                while options and len(items) < count:
                    code = options.pop(0)[1]
                    if wanted is not self.interests and code.split()[0] in subjects:
                        continue  # variety, when it isn't the student's own interest
                    parts = self.with_prerequisite(code) if self.usable(code) else None
                    if not parts or len(items) + len(parts) > count:
                        continue
                    subjects.add(code.split()[0])
                    items += [self.item(c, "Elective", [reason.format(interest)]) if c == code else self.prerequisite(c, code) for c in parts]
                    self.have |= set(parts)
                    break
        return items


def is_elective(g):
    """Does the major leave this one to the student?"""
    return len(g["options"]) > 3 or g["pick"] > 1 or any("-" in o for o in g["options"])

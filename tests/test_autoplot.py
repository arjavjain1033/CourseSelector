import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import autoplot
import colleges
import core
import roadmap
from requirements import PROGRAMS, audit


def offering(code, title=None, term="202710", sections=5, credits=3):
    return {"code": code, "title": title or f"Course {code}", "subjectName": "", "credits": credits, "level": int(code.split()[1][0]),
            "term": term, "classes": [{"campus": "PWL", "types": ["Lecture"] * sections}]}


def everything():
    """Every course the lists name, in both seasons."""
    listed = {c for k, v in core.LISTS.items() if isinstance(v, list) for c in v if isinstance(c, str) and " " in c} | core.LANGUAGE
    for major, p in PROGRAMS.items():
        for g in [*p["groups"], *core.requirements_for(p["groups"])]:
            listed |= {c for o in g["options"] for c in core.codes(o) if "-" not in c}
    listed |= {f"{o.split()[0]} {n}" for p in PROGRAMS.values() for g in p["groups"] for o in g["options"] if "-" in o and not g.get("broad")
               for n in range(int(o.split()[1][:5]), int(o[-5:]), 700)}
    listed |= {f"{s} {n}00" for s in ("CS", "PHYS", "ASTR", "MA", "EAPS") for n in range(101, 600, 7)} | {f"ZOO {n}000" for n in range(10, 30)}
    return [offering(c, term=t, credits=colleges.HOURS.get(c, 3)) for c in sorted(listed) if core.re.fullmatch(r"\w+ \d{5}", c) for t in ("202710", "202720")]


TABLE = autoplot.course_table(everything(), "PWL")


def plot(major, completed=(), interests=(), chosen=None, now=1, table=TABLE, usual=()):
    chosen = chosen or {}
    planned = [c for listed in chosen.values() for c in listed]

    def check(more):
        return audit(major, list(completed), [*planned, *more]) or {
            "major": "", "groups": [], "retake": [], "core": [g for g in core.audit_core([], list(completed), [*planned, *more]) if g["university"]]}
    return roadmap.suggest(audit(major, list(completed), planned), list(completed), chosen, now, dict(colleges.HOURS), {c: f["seasons"] for c, f in table.items()},
                           list(interests), {}, {"table": table, "check": check, "usual": list(usual)})


def items(years):
    return {i["code"]: i | {"semester": n} for n, listed in years.items() for i in listed if i["code"]}


@pytest.mark.parametrize("major", PROGRAMS)
def test_every_degree_is_filled_in(major):
    years, left = plot(major)
    found = items(years)
    listed = [i["code"] for n in years.values() for i in n if i["code"]]
    assert not left and len(listed) == len(set(listed))
    result = audit(major, listed, [])
    assert not [g["name"] or g["options"] for g in [*result["groups"], *result["core"]] if g["status"] == "open"]
    for code, item in found.items():
        assert not item.get("pick") or item["why"]
        before = {c for c, i in found.items() if i["semester"] < item["semester"]}
        if item.get("pick"):
            for level in (2, 1):
                if before & roadmap.CALCULUS[level]:
                    before |= roadmap.CALCULUS[level - 1]
            assert autoplot.ready(code, major, TABLE, before), code


def test_interests_decide():
    docs = [*everything(), *(offering("CS 47500", "Human Robot Interaction", t) for t in ("202710", "202720")),
            *(offering("ZOO 25500", "Robot Zoology", t) for t in ("202710", "202720"))]
    found = items(plot("Computer Science", interests=["Robot", "Spanish"], table=autoplot.course_table([d for d in docs if d["title"] != "Course CS 47500"], "PWL"))[0])
    assert found["CS 47500"]["why"] == ["Matches “Robot”"] and found["CS 47500"]["name"] == "CS track courses"
    assert found["ZOO 25500"]["name"] == "Elective"
    assert found["SPAN 10200"]["semester"] > found["SPAN 10100"]["semester"]


def test_a_started_language_is_continued():
    found = items(plot("Computer Science", completed=["FR 10100"], interests=["Spanish"], now=2)[0])
    assert found["FR 10200"]["why"] == ["Continues FR 10100"] and "SPAN 10100" not in found


def test_prerequisites_are_pointed_out():
    found = items(plot("Computer Science")[0])
    assert {"CS 18200", "CS 24000"} <= set(found["CS 18000"]["before"]) and found["CS 25200"]["before"] == []


def test_only_suitable_courses():
    table = autoplot.course_table([offering("ZOO 10000", "Topics A"), offering("ZOO 10000", "Topics B"), offering("ZOO 20000"),
                                   {**offering("ZOO 30000"), "classes": [{"campus": "PIN", "types": ["Lecture"]}]},
                                   {**offering("ZOO 40000"), "classes": [{"campus": "PWL", "types": ["Research"]}]}], "PWL")
    assert set(table) == {"ZOO 20000"}


def test_matching_is_strict():
    assert autoplot._match("Disease", "The Age Of Mis/Dis/Malinformation", "") == 0
    assert autoplot._match("Databases", "Product Data Management", "") == 0
    assert autoplot._match("Genetics", "Genetic Biology", "") == 1


def test_no_courses_to_pick_from_leaves_the_places_open():
    years, _ = plot("Computer Science", table={})
    assert "General education" in {i["name"] for n in years.values() for i in n if not i["code"]}


def test_without_a_major_only_the_core_and_interests():
    years, _ = plot("")
    assert "Major or elective course" in {i["name"] for n in years.values() for i in n if not i["code"]}


def test_when_a_course_was_taken():
    done = ["CS 18000", "CS 18200", "HIST 10300"]
    places = roadmap.place_completed("Computer Science", done, 3, {"CS 18000": 3, "HIST 10300": 2})
    assert "CS 18000" in places[3] and "HIST 10300" in places[2] and "CS 18200" in places[2]

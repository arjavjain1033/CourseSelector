import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import pytest

import colleges
import roadmap
from core import codes
from majors import MAJORS
from requirements import SCIENCE, audit, why_needed
from test_requirements import find

SEASONS = {}  # nothing known, so every course is taken to run in fall and spring


def plan(major, completed=(), degree=None):
    result = audit(major, list(completed), [])
    pace = roadmap.make_pace(roadmap.terms_from("202710"), degree=result["credits"])
    return roadmap.suggest(result, list(completed), {}, 1, dict(colleges.HOURS), SEASONS, pace=pace)


@pytest.mark.parametrize("major", colleges.PROGRAMS)
def test_every_plan_keeps_prerequisites_in_order(major):
    suggested, unplaced = plan(major)
    when = {i["code"]: n for n, items in suggested.items() for i in items if i["code"]}
    assert not [i["code"] for i in unplaced if i["code"]]
    for code, n in when.items():
        for need in colleges.GUIDES[major].get(code, {"needs": []})["needs"]:
            before = [when[c] for c in need if c in when]
            assert not before or min(before) < n, (code, need)


@pytest.mark.parametrize("major", colleges.PROGRAMS)
def test_prerequisites_can_be_met_within_the_major(major):
    listed = {c for g in colleges.PROGRAMS[major]["groups"] for o in g["options"] if "-" not in o for c in codes(o)}
    for code, facts in colleges.GUIDES[major].items():
        assert code in listed and 1 <= facts["term"] <= 8
        for need in facts["needs"]:
            assert set(need) & listed, (code, need)
            assert any(colleges.GUIDES[major][c]["term"] <= facts["term"] for c in need if c in colleges.GUIDES[major]), (code, need)


def test_only_science_majors_get_the_science_core():
    science = audit("Computer Science", [], [])
    engineer = audit("Mechanical Engineering", [], [])
    assert science["college"] == SCIENCE and any(not g["university"] for g in science["core"])
    assert engineer["core"] and all(g["university"] for g in engineer["core"])
    assert audit("Pharmacy (PharmD)", [], [])["core"] == []


def test_a_major_without_a_list_still_has_the_university_core():
    result = audit("Nursing", ["COM 11400"], [])
    assert (result["checked"], result["groups"]) == (False, [])
    assert find({"groups": result["core"]}, "Oral communication")["status"] == "done"
    assert "Nursing" in MAJORS


def test_each_degree_has_its_own_credits():
    assert audit("Mechanical Engineering", [], [])["credits"] == 128
    assert audit("Computer Science", [], [])["credits"] == 120
    suggested, _ = plan("Mechanical Engineering")
    items = [i for n in suggested.values() for i in n]
    assert 3 * len(items) >= 128 - 3


def test_general_education_places_cover_the_core_instead_of_adding_to_it():
    suggested, _ = plan("Mechanical Engineering")
    names = [i["name"] for n in suggested.values() for i in n]
    assert names.count("General education") == 5
    assert "Humanities" not in names
    notes = [i["note"] for n in suggested.values() for i in n if i["name"] == "General education"]
    assert any("humanities" in note for note in notes)


def test_a_general_education_course_counts_once():
    result = audit("Mechanical Engineering", ["ENGL 10600", "PHIL 11000"], [])
    assert find(result, "Written communication")["courses"] == ["ENGL 10600"]
    assert find(result, "General education")["courses"] == ["PHIL 11000"]


def test_earlier_language_levels_are_not_pushed_after_a_later_one():
    result = audit("History", ["SPAN 20100"], [])
    status = [find(result, f"World language, level {n}")["status"] for n in ("I", "II", "III", "IV")]
    assert status == ["likely", "likely", "done", "open"]


def test_a_required_course_outranks_a_place_for_almost_anything():
    result = audit("Mechanical Engineering", [], [])
    assert why_needed(result, "ME 27000")[0] > why_needed(result, "PHIL 11000")[0] + 2

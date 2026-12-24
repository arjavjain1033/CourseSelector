import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import colleges
import roadmap
from progression import CALCULUS, GUIDES
from requirements import PROGRAMS, audit


def hours(major):
    """The science majors are checked at 3 credits a course; Physics Education has more than eight semesters' worth at its real ones."""
    return colleges.HOURS if major in colleges.PROGRAMS else {}


def plan(major, completed=(), chosen=None, now=1, seasons=None, credits=None, low=(), interests=(), titles=None):
    chosen = chosen or {}
    result = audit(major, list(completed), [c for listed in chosen.values() for c in listed], list(low))
    return roadmap.suggest(result, list(completed), chosen, now, hours(major) | (credits or {}), seasons or {}, interests, titles)


def where(years):
    return {i["code"]: n for n, items in years.items() for i in items if i["code"]}


@pytest.mark.parametrize("day, term", [
    ((2026, 9, 1), "202710"), ((2026, 12, 19), "202710"), ((2026, 12, 23), "202720"),
    ((2027, 1, 5), "202720"), ((2027, 5, 9), "202720"), ((2027, 5, 10), "202730"),
    ((2027, 8, 7), "202730"), ((2027, 8, 8), "202810"),
])
def test_current_term(day, term):
    assert roadmap.current_term(date(*day)) == term


def test_terms():
    terms = roadmap.terms_from("202710")
    assert [roadmap.term_name(t) for t in terms[:3]] == ["Fall 2026", "Spring 2027", "Fall 2027"]
    assert terms[-1] == "203020" and len(terms) == 8
    for current in ("202710", "202720"):
        for done in (0, 12, 25, 60):
            start = roadmap.guess_start(current, ["X"] * done)
            assert start in roadmap.starts(current) and current in roadmap.terms_from(start)


def test_classes_come_from_the_newest_term_in_the_same_season():
    synced = ["202610", "202710", "202720"]
    assert roadmap.stand_in("202720", synced) == "202720"
    assert roadmap.stand_in("202910", synced) == "202710"
    assert roadmap.stand_in("202910", ["202720"]) is None


def test_follows_the_guide():
    at = where(plan("Computer Science")[0])
    assert (at["CS 18000"], at["CS 18200"], at["CS 25000"], at["CS 25200"]) == (1, 2, 3, 4)
    assert at["MA 16100"] == 1 and at["ENGL 10600"] == 1


def test_a_late_start_keeps_prerequisites_in_order():
    at = where(plan("Computer Science", now=3)[0])
    assert at["CS 18000"] == 3 and at["CS 18200"] == 4 and at["CS 25100"] == 5 and at["CS 25200"] == 6


def test_moving_a_course_moves_what_depends_on_it():
    years, _ = plan("Computer Science", chosen={3: ["CS 18000"]})
    at = where(years)
    assert "CS 18000" not in at and at["CS 18200"] >= 4 and at["CS 25000"] > at["CS 18200"]


def test_only_in_a_season_it_is_offered():
    at = where(plan("Computer Science", seasons={"CS 25200": {"10"}, "CS 18000": {"10", "20"}})[0])
    assert at["CS 25200"] == 5


def test_a_full_semester_is_left_alone():
    years, _ = plan("Computer Science", chosen={2: ["SPAN 10100", "HIST 10300", "PHIL 11000", "SOC 10000"]})
    assert years[2] == []


def test_a_low_grade_is_planned_again():
    done = ["CS 18000", "MA 16100"]
    assert "CS 18000" not in where(plan("Computer Science", done, now=2)[0])
    at = where(plan("Computer Science", done, now=2, low=["CS 18000"])[0])
    assert at["CS 18200"] > at["CS 18000"] == 2


def test_part_credits():
    years, _ = plan("Computer Science", chosen={1: ["MUS 10000"]}, credits={"CS 18000": 4.0, "MUS 10000": .5})
    assert years[8]


def test_ideas_match_interests():
    years, _ = plan("Computer Science", interests=["Data Mining"], titles={"CS 37300": "Data Mining And Machine Learning"})
    assert [i["idea"] for items in years.values() for i in items if not i["code"] and i["idea"]] == ["CS 37300"]


def test_a_major_without_requirements_gets_the_university_core():
    years, left = roadmap.suggest(None, [], {}, 1, {}, {})
    assert not left and "ENGL 10600" in where(years)
    assert "General education" not in {i["name"] for items in years.values() for i in items}


def test_nothing_is_suggested_for_the_past():
    years, left = plan("Biology", now=9)
    assert not any(years.values()) and left


def test_completed_courses_fill_the_past():
    done = ["CS 18000", "CS 18200", "HIST 10300", "MA 16100"]
    places = roadmap.place_completed("Computer Science", done, 2)
    assert sorted(c for listed in places.values() for c in listed) == done
    assert "CS 18000" in places[1] and "CS 18200" in places[2]
    assert roadmap.place_completed("Computer Science", done, 0) == {}


@pytest.mark.parametrize("major", PROGRAMS)
def test_every_major(major):
    years, left = plan(major)
    assert not [i["code"] or i["name"] for i in left]
    listed = [i["code"] for items in years.values() for i in items if i["code"]]
    assert len(listed) == len(set(listed))
    at, before = where(years), set()
    for n in roadmap.SEMESTERS:
        assert (6 if major in colleges.PROGRAMS else 9) <= sum(hours(major).get(i["code"], 3) for i in years[n]) <= roadmap.MOST, (n, years[n])
        for i in years[n]:
            for need in GUIDES[major].get(i["code"], {}).get("needs", ()):
                assert set(need) & before or not set(need) & set(at), (i["code"], need)
        before |= {i["code"] for i in years[n]}
        for level in (2, 1):
            if before & CALCULUS[level]:
                before |= CALCULUS[level - 1]
    # Taking everything it names leaves none of the major's named courses open.
    after = audit(major, listed, [])
    for g in after["groups"]:
        elective = len(g["options"]) > 3 or g["pick"] > 1 or any("-" in o for o in g["options"])
        # The audit may count a named course toward an elective instead, when both list it.
        assert g["status"] != "open" or elective or any(set(o.split("+")) <= set(listed) for o in g["options"]), g


def test_required_groups_never_share_a_course():
    """Otherwise one suggestion would have to fill two places."""
    for major, program in PROGRAMS.items():
        firm = [c for g in program["groups"] if len(g["options"]) <= 3 and g["pick"] == 1 and not any("-" in o for o in g["options"])
                for c in {c for o in g["options"] for c in roadmap.codes(o)}]
        assert len(firm) == len(set(firm)), major


# --- Other starts, dates and goals ---------------------------------------------

def paced(major, start="202710", end=None, summers=False, now=1, seasons=None, **goals):
    terms = roadmap.plan_terms(start, end or roadmap.terms_from(start)[-1], summers)
    pace = roadmap.make_pace(terms, now, **goals)
    years, left = roadmap.suggest(audit(major, [], []), [], {}, now, {}, seasons or {}, pace=pace)
    return terms, pace, years, left


def last(years):
    return max(n for n in years if years[n])


def summer_seasons(major):
    return {c: {"10", "20", "30"} for c in GUIDES[major]}


def test_terms_from_either_season_with_summers():
    assert roadmap.terms_from("202720", 3) == ["202720", "202810", "202820"]
    terms = roadmap.plan_terms("202720", "202830", True)
    assert terms == ["202720", "202730", "202810", "202820", "202830"]
    assert roadmap.years_of(terms) == [1, 1, 1, 2, 2]
    assert roadmap.plan_terms("202710", "202820", False, {"202730"}) == ["202710", "202720", "202730", "202810", "202820"]
    assert roadmap.term_name("202730") == "Summer 2027"


@pytest.mark.parametrize("current", ["202710", "202720", "202730"])
def test_every_start_has_a_graduation_that_is_not_over(current):
    choices = roadmap.starts(current)
    assert {t[4:] for t in choices} == {"10", "20"} and choices[0] < current < choices[-1]
    for start in choices:
        assert roadmap.usual_end(start, current) >= current
        assert roadmap.usual_end(start, current) in roadmap.graduations(start, current)
        assert min(roadmap.graduations(start, current, True)) >= current


def test_the_guide_is_unchanged_over_four_years_and_scaled_otherwise():
    stage = lambda count: list(roadmap.make_pace(roadmap.terms_from("202710", count))["stage"].values())
    assert stage(8) == list(range(1, 9))
    for count in (4, 6, 10, 12):
        assert stage(count) == sorted(stage(count)) and stage(count)[-1] == 8


@pytest.mark.parametrize("major", ["Computer Science", "Biology"])
def test_faster_with_full_semesters_and_faster_still_with_summers(major):
    usual = last(paced(major)[2])
    terms, _, years, left = paced(major, fast=True)
    quick = terms[last(years) - 1]
    assert not left and last(years) < usual
    terms, _, years, left = paced(major, fast=True, summers=True, seasons=summer_seasons(major))
    assert not left and terms[last(years) - 1] <= quick
    assert any(years[n] for n, t in enumerate(terms, 1) if t.endswith("30"))


@pytest.mark.parametrize("start", ["202710", "202720"])
@pytest.mark.parametrize("goals", [{}, {"fast": True}, {"cap": 12}, {"cap": 9, "fast": True}])
@pytest.mark.parametrize("summers", [False, True])
def test_limits_and_prerequisites_always_hold(start, goals, summers):
    major = "Computer Science"
    _, pace, years, _ = paced(major, start, summers=summers, seasons=summer_seasons(major), **goals)
    everything, before = set(where(years)), set()
    for n, items in years.items():
        assert 3 * len(items) <= min(pace["most"][n], goals.get("cap", 18))
        for i in items:
            for need in GUIDES[major].get(i["code"], {}).get("needs", ()):
                assert set(need) & before or not set(need) & everything, (i["code"], need)
        before |= {i["code"] for i in items}
        for level in (2, 1):
            if before & CALCULUS[level]:
                before |= CALCULUS[level - 1]


def test_summers_need_classes_known_to_run_then():
    terms, _, years, _ = paced("Computer Science", summers=True)
    assert not any(years[n] for n, t in enumerate(terms, 1) if t.endswith("30"))


def test_a_spring_start_waits_for_a_fall_course():
    terms, _, years, _ = paced("Computer Science", "202720", seasons={"CS 18000": {"10"}})
    assert terms[where(years)["CS 18000"] - 1] == "202810"


def test_too_little_time_is_reported():
    assert paced("Computer Science", end="202820", cap=12)[3]

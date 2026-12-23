import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import purdue
import schedule
from recommend import match, recommend

PREFS = {"campus": "PWL", "daysOff": [], "earliest": 0, "latest": 1440}


def section(crn, days, start, end, type="Lecture", dates=("2027-01-11", "2027-05-01")):
    return {"crn": crn, "type": type, "meetings": [{
        "days": days, "start": start, "end": end, "from": dates[0], "to": dates[1],
        "room": "", "instructors": [],
    }]}


def course(code, *classes, title="", subject_name=""):
    subject, number = code.split()
    return {
        "_id": code, "code": code, "subject": subject, "number": number, "level": int(number[0]),
        "title": title, "subjectName": subject_name,
        "classes": [{"campus": "PWL", "sections": list(c)} for c in classes],
    }


def crns(built):
    return {cid: [s["crn"] for s in sections] for cid, sections in built.items()}


def test_picks_the_section_that_avoids_a_conflict():
    a = course("CS 10000", [section("1", [0], 600, 650), section("2", [0], 700, 750)])
    b = course("MA 10000", [section("3", [0], 620, 670)])
    assert crns(schedule.build([a, b], PREFS)) == {"CS 10000": ["2"], "MA 10000": ["3"]}


def test_lecture_and_lab_come_from_the_same_class():
    a = course(
        "CS 10000",
        [section("1", [0], 600, 650), section("2", [1], 600, 650, "Laboratory")],
        [section("3", [0], 800, 850), section("4", [1], 800, 850, "Laboratory")],
    )
    busy = course("MA 10000", [section("5", [1], 600, 650)])
    assert sorted(crns(schedule.build([a, busy], PREFS))["CS 10000"]) == ["3", "4"]


def test_impossible_plan_is_explained():
    a = course("CS 10000", [section("1", [0], 600, 650)])
    b = course("MA 10000", [section("2", [0], 640, 690)])
    assert schedule.build([a, b], PREFS) is None
    assert "CS 10000 and MA 10000" in schedule.explain([a, b], PREFS)


def test_no_conflict_back_to_back_or_in_different_halves_of_the_term():
    a = section("1", [0], 600, 650, dates=("2027-01-11", "2027-03-01"))
    assert not schedule.clash(a, section("2", [0], 650, 700))
    assert not schedule.clash(a, section("3", [0], 600, 650, dates=("2027-03-08", "2027-05-01")))


def test_days_off_and_times_are_respected():
    a = course("CS 10000", [section("1", [4], 600, 650), section("2", [0], 480, 530)])
    assert schedule.build([a], PREFS | {"daysOff": [4], "earliest": 540}) is None


def test_evening_exam_does_not_rule_out_a_course():
    a = course("CS 10000", [section("1", [0], 600, 650)])
    exam = section("", [2], 1200, 1320, dates=("2027-03-03", "2027-03-03"))
    a["classes"][0]["sections"][0]["meetings"] += exam["meetings"]
    assert schedule.build([a], PREFS | {"latest": 1080})


def test_easier_course_than_one_completed_ranks_below_the_next_one():
    slot = [section("1", [0], 600, 650)]
    results = recommend([course("MA 15300", slot), course("MA 16200", slot), course("MA 26100", slot)],
                        [], ["MA 16100"], [], PREFS)
    assert [r["course"]["code"] for r in results][:2] == ["MA 26100", "MA 16200"]
    assert all("level" not in " ".join(r["reasons"]) for r in results if r["course"]["code"] == "MA 15300")


def test_empty_plan_is_valid():
    assert schedule.build([], PREFS) == {}


def test_interest_matching_handles_abbreviations():
    ds = course("STAT 24200", title="Intro To Data Sci", subject_name="Statistics")
    assert match("data science", ds) == 1
    assert match("machine learning", ds) == 0


def test_recommendations_skip_completed_and_conflicting_courses():
    lecture = [section("1", [0], 600, 650)]
    plan = [course("MA 10000", lecture)]
    free = [section("2", [1], 600, 650)]
    results = recommend(
        [course("CS 18000", free), course("CS 24000", lecture), course("CS 25100", free), course("CS 69000", free)],
        [], ["CS 18000"], plan, PREFS,
    )
    assert [r["course"]["code"] for r in results] == ["CS 25100"]


def test_parsing():
    assert purdue.minutes("09:30:00.0000000") == 570
    assert purdue.minutes(None) is None
    assert purdue.duration("PT1H50M") == 110
    assert purdue.duration("PT50M") == 50

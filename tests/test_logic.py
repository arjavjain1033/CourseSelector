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


def test_important_courses_come_first():
    slots = [section(str(i), [0], 540 + 60 * i, 590 + 60 * i) for i in range(3)]
    courses = [course(code, [slot]) for code, slot in zip(("MA 26100", "MA 26200", "MA 26500"), slots)]
    results = recommend(courses, [], ["MA 16200"], [], PREFS, important={"MA 26500"})
    assert [r["course"]["code"] for r in results][0] == "MA 26500"


def test_parsing():
    assert purdue.minutes("09:30:00.0000000") == 570
    assert purdue.minutes(None) is None
    assert purdue.duration("PT1H50M") == 110
    assert purdue.duration("PT50M") == 50


def fits(course, plan, prefs=PREFS):
    return {s["crn"]: (status, reason) for cls in schedule.section_fits(course, plan, prefs) for s, status, reason in cls}


def test_section_fits_marks_each_section():
    a = course("CS 10000", [section("1", [0], 600, 650), section("2", [0], 700, 750), section("3", [4], 600, 650)])
    b = course("MA 10000", [section("4", [0], 620, 670)])
    assert fits(a, [b], PREFS | {"daysOff": [4]}) == {
        "1": ("blocked", "Conflicts with MA 10000"), "2": ("fits", ""), "3": ("blocked", "Outside your days or times")}
    assert fits(a, [a, b])["2"] == ("chosen", "")


def test_a_section_fits_if_another_course_can_move():
    a = course("CS 10000", [section("1", [0], 600, 650)])
    b = course("MA 10000", [section("2", [0], 600, 650), section("3", [1], 600, 650)])
    assert fits(a, [b])["1"] == ("fits", "")


def test_section_fits_checks_linked_sections_and_the_whole_plan():
    lab = course("CS 10000", [section("1", [1], 600, 650), section("2", [0], 600, 650, "Laboratory")])
    assert fits(lab, [], PREFS | {"daysOff": [0]})["1"] == ("blocked", "No linked section fits with it")
    one = course("CS 20000", [section("3", [0], 600, 650)])
    pair = [section("4", [0], 600, 650), section("5", [1], 600, 650)]
    plan = [course("MA 10000", pair), course("MA 20000", [section("6", [1], 600, 650)])]
    assert fits(one, plan)["3"] == ("blocked", "Doesn't fit with your whole plan")
    broken = [course("MA 10000", [section("7", [2], 600, 650)]), course("MA 20000", [section("8", [2], 600, 650)])]
    assert fits(one, broken)["3"] == ("unknown", "Your other courses already conflict")


def test_section_fits_gives_up_once(monkeypatch):
    monkeypatch.setattr(schedule, "MAX_STEPS", 1)
    a = course("CS 10000", [section("1", [0], 600, 650), section("2", [1], 600, 650)])
    assert {status for status, _ in fits(a, [course("MA 10000", [section("3", [3], 600, 650)])]).values()} == {"unknown"}


def at(room, crn, days, start, end):
    s = section(crn, days, start, end)
    s["meetings"][0]["room"] = room
    return s


def dual(code, *sections):
    c = course(code, list(sections))
    c["classes"][0]["campus"] = "PIN"
    return c


def test_dual_campus_is_used_only_without_a_home_section():
    only_dual = dual("CS 17300", at("ET 202", "1", [0], 930, 980))
    assert crns(schedule.build([only_dual], PREFS)) == {"CS 17300": ["1"]}
    assert schedule.is_dual(only_dual, "PWL") and schedule.places(only_dual, "PWL") == {"Indianapolis"}
    both = course("CS 18000", [at("WALC 1", "2", [0], 600, 650)])
    both["classes"] += dual("CS 18000", at("ET 1", "3", [1], 600, 650))["classes"]
    assert crns(schedule.build([both], PREFS)) == {"CS 18000": ["2"]} and not schedule.is_dual(both, "PWL")
    assert schedule.build([both], PREFS | {"daysOff": [0]}) is None
    assert crns(schedule.build([both], PREFS | {"campus": "PIN"})) == {"CS 18000": ["3"]}


def test_dual_campus_conflicts_only_when_times_overlap():
    away = dual("CS 17300", at("ET 202", "1", [0], 930, 980))
    near = lambda start: course("CS 24000", [at("BHEE 129", "2", [0], start, start + 50)])
    assert schedule.build([away, near(1050)], PREFS)
    assert fits(near(980), [away])["2"] == ("fits", "")
    assert fits(near(940), [away])["2"] == ("blocked", "Conflicts with CS 17300")


def test_other_campuses_do_not_get_dual_classes():
    c = dual("CS 17300", at("ET 202", "1", [0], 930, 980))
    assert schedule.build([c], PREFS | {"campus": "TKO"}) is None


def two_groups():
    return course(
        "CS 10000",
        [section("1", [0], 600, 650), section("2", [1], 600, 650, "Laboratory"), section("3", [0], 620, 670, "Laboratory")],
        [section("4", [2], 600, 650), section("5", [3], 600, 650, "Laboratory")],
    )


def test_a_chosen_section_is_kept():
    c = two_groups()
    assert crns(schedule.build([schedule.keep(c, ["5"])], PREFS)) == {"CS 10000": ["4", "5"]}
    assert schedule.keep(c, []) == c and schedule.keep(c, ["gone"]) == c
    busy = course("MA 10000", [section("6", [3], 600, 650)])
    assert schedule.build([schedule.keep(c, ["5"]), busy], PREFS) is None


def test_choosing_replaces_the_same_type_and_other_groups():
    c = two_groups()
    assert schedule.choose(c, [], "1") == ["1"]
    assert schedule.choose(c, ["1"], "2") == ["1", "2"]
    assert schedule.choose(c, ["1", "2"], "3") == ["3"]  # at the same time as the lecture
    assert schedule.choose(c, ["1", "2"], "5") == ["5"]


def test_choices_block_sections_that_overlap_them():
    a = course("CS 10000", [section("1", [0], 600, 650)], [section("2", [1], 600, 650)])
    b = course("MA 10000", [section("3", [0], 600, 650)], [section("4", [1], 600, 650)])
    assert fits(b, [a])["3"] == ("fits", "")  # CS can still move
    assert fits(b, [schedule.keep(a, ["1"])]) == {"3": ("blocked", "Conflicts with CS 10000"), "4": ("fits", "")}


def test_choices_within_a_course():
    c = course(
        "CS 10000",
        [section("1", [0], 600, 650), section("6", [4], 600, 650), section("2", [1], 600, 650, "Laboratory"),
         section("3", [0], 620, 670, "Laboratory")],
        [section("4", [2], 600, 650), section("5", [3], 600, 650, "Laboratory")],
    )
    marks = {s["crn"]: (status, why) for cls in schedule.section_fits(c, [schedule.keep(c, ["1"])], PREFS, ["1"]) for s, status, why in cls}
    assert marks["1"][0] == marks["2"][0] == "chosen"
    assert marks["3"] == ("fits", "At the same time, so this replaces your Lecture")
    assert marks["4"] == marks["6"] == ("fits", "")  # another lecture simply replaces this one
    assert marks["5"] == ("fits", "In another group, so this replaces your Lecture")
    assert schedule.choose(c, ["1"], "3") == ["3"]

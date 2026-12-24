import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest

from core import BUSINESS, CULTURE, GENERAL, ISSUES, LISTS, core_help, culture_ok
from core_lists import parse_page, parse_university
from requirements import PROGRAMS, audit


def core(completed, planned=(), major="Computer Science"):
    return {g["key"]: g for g in audit(major, list(completed), list(planned))["core"]}


@pytest.mark.parametrize("name", [m for m, p in PROGRAMS.items() if p["core"] == "science"])
def test_every_program_has_an_open_core(name):
    groups = core([], major=name)
    assert 15 <= len(groups) <= 17
    assert {g["status"] for g in groups.values()} <= {"open", "covered"}
    assert all(groups[k]["status"] == "open" for k in ("culture", "general_education", "great_issues"))


def test_language_and_culture_routes():
    assert core(["SPAN 10100", "SPAN 10200", "ANTH 20500"])["culture"]["status"] == "done"
    assert core(["SPAN 10100", "SPAN 10200"])["culture"]["missing"] == 1
    assert culture_ok(["HEBR 12100", "HEBR 12200", "ANTH 20500"])
    assert not culture_ok(["SPAN 10100", "FR 10100", "GER 10100"])


def test_only_one_introductory_culture_course():
    intro = [c for c in sorted(CULTURE) if c.split()[1] < "20000" and c.split()[0] in ("ANTH", "PHIL", "HIST", "AAS", "MUS")][:2]
    assert len(intro) == 2 and not culture_ok(intro)
    assert intro[1] not in core(intro[:1])["culture"]["options"]


def test_after_one_language_course_the_next_still_helps():
    left = core(["SPAN 10100"])["culture"]["options"]
    assert "SPAN 10200" in left
    # A second language can only be the culture course beside a finished sequence.
    assert "GER 10100" not in core(["SPAN 10100", "FR 10100"])["culture"]["options"]
    assert "SPAN 10200" in core(["SPAN 10100", "FR 10100"])["culture"]["options"]


def test_culture_general_education_and_great_issues_do_not_share():
    both = sorted(c for c in CULTURE & GENERAL if c.split()[1] >= "20000" and c.split()[0] not in BUSINESS)[:6]
    groups = core(both)
    assert groups["culture"]["status"] == groups["general_education"]["status"] == "done"
    assert not set(groups["culture"]["courses"]) & set(groups["general_education"]["courses"])
    one = core(both[:1])
    assert len(one["culture"]["courses"] + one["general_education"]["courses"]) == 1


def test_one_business_course_in_general_education():
    general = core(["ECON 25100", "ECON 25200", "ACCT 20000"])["general_education"]
    assert (len(general["courses"]), general["missing"]) == (1, 2)
    assert not any(c.split()[0] in BUSINESS for c in general["options"])


def test_one_course_covers_writing_and_presentation():
    groups = core(["COM 21700"])
    assert groups["technical_writing"]["status"] == groups["oral_communication"]["status"] == "done"
    groups = core(["ENGL 30900"])
    assert groups["technical_writing"]["status"] == "done" and groups["oral_communication"]["status"] == "open"


def test_a_major_course_also_counts_for_the_core():
    assert core([])["teaming"]["status"] == "covered"
    assert core(["CS 18000"])["teaming"]["status"] == "done"
    assert core([], ["CS 18000"])["teaming"]["status"] == "planned"


def test_a_purdue_course_is_used_for_teaming_before_one_often_from_ap():
    teaming = core(["CS 17700", "CS 18000"])["teaming"]
    assert teaming["courses"] == ["CS 18000"] and "AP" in teaming["note"]


def test_statistics_and_computing_are_left_to_majors_that_name_them():
    assert not {"statistics", "computing"} & set(core([]))
    assert "computing" in core([], major="Biology") and "statistics" in core([], major="Atmospheric Science")


def test_university_science_needs_two_courses():
    assert (core(["CHM 11520"])["science"]["missing"], core(["CHM 11520", "CHM 11620"])["science"]["status"]) == (1, "done")
    assert core(["CHM 11520"], ["CHM 11620"])["science"]["status"] == "planned"


def test_ai_competency_and_quantitative_reasoning():
    groups = core([], ["CS 17300"])
    assert groups["ai_competency"]["status"] == "planned" and groups["quantitative_reasoning"]["status"] == "covered"


def test_below_c_counts_for_the_core_but_not_a_major_that_needs_a_c():
    def calc3(*args, major="Computer Science"):
        result = audit(major, *args)
        return result, next(g for g in result["groups"] if g["name"] == "Calculus III")
    result, group = calc3(["MA 26100"], [], ["MA 26100"])
    assert group["status"] == "open" and "C or better" in group["note"]
    assert next(g for g in result["core"] if g["key"] == "quantitative_reasoning")["status"] == "done"
    assert calc3(["MA 26100"], ["MA 26100"], ["MA 26100"])[1]["status"] == "planned"
    assert calc3(["MA 26100"], [], ["MA 26100"], major="Core Mathematics")[1]["status"] == "done"


def test_a_low_grade_can_be_recommended_again():
    from recommend import recommend
    course = {"_id": "x", "code": "MA 26100", "subject": "MA", "number": "26100", "level": 2, "title": "", "subjectName": "",
              "classes": [{"campus": "PWL", "sections": [{"crn": "1", "type": "Lecture", "meetings": []}]}]}
    prefs = {"campus": "PWL", "daysOff": [], "earliest": 0, "latest": 1440}
    run = lambda low: recommend([course], [], ["MA 26100"], [], prefs, audit("Computer Science", ["MA 26100"], [], low))
    assert "Retake for a C or better" in run(["MA 26100"])[0]["reasons"]
    assert run([]) == []


def test_second_language_course_waits_for_the_first():
    from recommend import recommend
    course = {"_id": "x", "code": "ARAB 10200", "subject": "ARAB", "number": "10200", "level": 1, "title": "", "subjectName": "",
              "classes": [{"campus": "PWL", "sections": [{"crn": "1", "type": "Lecture", "meetings": []}]}]}
    prefs = {"campus": "PWL", "daysOff": [], "earliest": 0, "latest": 1440}
    run = lambda done: recommend([course], [], done, [], prefs, audit("Computer Science", done, []))
    assert run([]) == [] and len(run(["ARAB 10100"])) == 1


def test_lab_sequences():
    assert core(["CHM 12901"], major="Biology")["lab"]["status"] == "done"
    assert core(["CHM 12901"])["lab"]["status"] == "open"
    started = core(["PHYS 17200"])["lab"]
    assert (started["courses"], started["missing"]) == (["PHYS 17200"], 1)
    assert core(["PHYS 17200", "PHYS 24100", "PHYS 25200"])["lab"]["status"] == "done"
    assert core(["PHYS 17200", "PHYS 27200"], major="Physics")["lab"]["status"] != "done"


def test_teaming_leaves_out_the_one_excluded_course():
    assert core(["ENTR 46000"], major="Biology")["teaming"]["status"] == "open"
    assert core(["ENTR 20000"], major="Biology")["teaming"]["status"] == "done"


def test_topics_courses_are_flagged_not_counted():
    general = core(["AMST 30100"])["general_education"]
    assert general["courses"] == [] and "AMST 30100 may count" in general["note"]


def test_core_help():
    results = audit("Computer Science", [], [])["core"]
    assert "Great issues" in core_help(results, "CS 36100")[1]
    assert core_help(results, "CS 25100") is None
    names = core_help(results, "PHIL 20700")[2]
    assert not {"Language and culture", "General education"} <= set(names)


def test_biology_accepts_its_own_calculus():
    calc = [g for g in audit("Biology", ["MA 16010", "MA 16020"], [])["groups"] if g["name"].startswith("Calculus")]
    assert [g["status"] for g in calc] == ["done", "done"]
    calc = [g for g in audit("Computer Science", ["MA 16010"], [])["groups"] if g["name"] == "Calculus I"]
    assert calc[0]["status"] == "open"


def test_list_parsing():
    row = "<tr><td>HIST  - History</td><td>{}</td><td>{}</td><td></td><td></td><td></td><td></td></tr>"
    page = row.format("10300", "Medieval") + row.format("30200", "Topic A") + row.format("30200", "Topic B")
    assert parse_page(page) == (["HIST 10300"], ["HIST 30200"])
    text = ('CAMPUS_LIST,Course ,LAST_TERM_WITH_ATTR_DESC,UCC Requirement\n'
            '"PWL, PNW",COM11400 - Speech,The End of Time,UCC03 - Oral\n'
            'PNW,COM21700 - Sci,The End of Time,UCC03 - Oral\n'
            'PWL,COM31500 - Old,Fall 2020,UCC03 - Oral\n')
    assert parse_university(text)["oral_communication"] == ["COM 11400"]


def test_lists_are_filled_and_clean():
    for name, codes in LISTS.items():
        if isinstance(codes, list):
            assert codes and all(len(c.split()) == 2 and "  " not in c for c in codes), name
    assert ISSUES

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest

import requirements
from requirements import PROGRAMS, assign, audit, codes, fits, group, why_needed


def find(result, text):
    return next(g for g in result["groups"] if g["name"] == text or g["options"] == [text])


@pytest.mark.parametrize("name", PROGRAMS)
def test_every_program_is_complete_once_every_option_is_taken(name):
    everything = []
    for g in PROGRAMS[name]["groups"]:
        for option in g["options"]:
            if "-" in option:
                subject, span = option.split()
                everything += [f"{subject} {int(span[:5]) + 990 + n}" for n in range(g["pick"])]
            else:
                everything += codes(option)
    assert [g for g in audit(name, everything, [])["groups"] if g["status"] != "done"] == []


@pytest.mark.parametrize("name", PROGRAMS)
def test_every_program_starts_with_nothing_done(name):
    assert all(g["status"] == "open" for g in audit(name, [], [])["groups"])


def test_status_separates_done_from_planned():
    result = audit("Computer Science", ["CS 18000"], ["CS 18200"])
    assert find(result, "CS 18000")["status"] == "done"
    assert find(result, "CS 18200")["status"] == "planned"
    assert find(result, "CS 24000")["status"] == "open"


def test_a_course_counts_once_and_moves_to_make_room():
    groups = [(0, group("either", "CS 1", "CS 2")), (1, group("only", "CS 1"))]
    assert assign(groups, ["CS 1", "CS 2"]) == {0: ["CS 2"], 1: ["CS 1"]}
    cmdb = audit("Cell, Molecular and Developmental Biology", ["BIOL 41500"], [])
    assert sum("BIOL 41500" in g["courses"] for g in cmdb["groups"]) == 1


def test_shared_groups_may_reuse_a_course():
    result = audit("Biology", ["BIOL 58215"], [])
    for name in ("Group B selective", "500-level biology lecture", "Base lab course"):
        assert find(result, name)["status"] == "done"


def test_either_or_options_count_once():
    result = audit("Data Science (Statistics)", ["CS 30700", "CS 40800"], [])
    assert find(result, "CS selective")["missing"] == 1


def test_sequences_need_every_part():
    partial = find(audit("Physics", ["CHM 11510"], []), "General chemistry I")
    assert (partial["status"], partial["missing"]) == ("open", 1)
    assert find(audit("Physics", ["CHM 11510", "CHM 11530"], []), "General chemistry I")["status"] == "done"


def test_ranges():
    assert fits("PHYS 53600", "PHYS 30000-69999")
    assert not fits("PHYS 17200", "PHYS 30000-69999")
    assert not fits("CS 53600", "PHYS 30000-69999")


def test_why_needed():
    result = audit("Computer Science", ["CS 18000"], [])
    assert why_needed(result, "CS 18200")[1] == "Required for your major"
    assert why_needed(result, "CS 37300")[1] == "Counts toward CS track courses"
    assert why_needed(result, "CS 18000") is None
    assert why_needed(result, "FLM 24100") is None
    assert audit("Film and Video", [], []) is None


def test_interests_exist_for_every_program():
    from majors import MAJORS
    assert all(MAJORS[name] for name in requirements.PROGRAMS)


def test_earlier_calculus_is_not_pushed_after_calculus_iii():
    result = audit("Computer Science", ["MA 26100"], [])
    assert find(result, "Calculus I")["status"] == find(result, "Calculus II")["status"] == "likely"
    assert why_needed(result, "MA 16100") is None
    assert find(audit("Computer Science", ["MA 16100"], []), "Calculus II")["status"] == "open"


def test_required_courses_follow_the_guide_order():
    from recommend import recommend
    prefs = {"campus": "PWL", "daysOff": [], "earliest": 0, "latest": 1440}
    slot = [{"campus": "PWL", "sections": [{"crn": "1", "type": "Lecture", "meetings": []}]}]
    courses = [{"_id": c, "code": c, "subject": "CS", "number": c[3:], "level": int(c[3]), "title": "", "subjectName": "",
                "classes": slot} for c in ("CS 25200", "CS 24000", "CS 18200", "CS 24200")]
    completed = ["CS 18000", "CS 19300"]
    ranked = recommend(courses, [], completed, [], prefs, audit("Computer Science", completed, []))
    assert [r["course"]["code"] for r in ranked] == ["CS 18200", "CS 24000", "CS 25200", "CS 24200"]


def test_narrow_choices_outrank_long_elective_lists():
    result = audit("Computer Science", ["CS 18000"], [])
    assert why_needed(result, "MA 26500")[0] > why_needed(result, "CS 30700")[0] + 2

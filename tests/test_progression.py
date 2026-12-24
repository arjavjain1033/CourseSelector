import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from progression import GUIDES, LIMIT, important
from requirements import PROGRAMS, audit

FIRST = ["CS 18000", "MA 16100"]
SECOND = [*FIRST, "CS 18200", "CS 24000", "MA 16200"]


def pick(major, completed, planned=(), low=(), offered=None, spring=False):
    offered = set(GUIDES[major]) if offered is None else offered
    return important(audit(major, completed, list(planned), low), completed, offered, spring)


def test_new_student_starts_at_the_beginning():
    why = pick("Computer Science", [])
    assert set(why) == {"CS 18000", "MA 16100", "MA 16500"}
    assert why["CS 18000"].startswith("A critical course. Your degree guide has it in fall of year 1, and ")
    assert "Take this or MA 16500." in why["MA 16100"]


def test_moves_on_as_courses_are_completed():
    assert set(pick("Computer Science", FIRST)) == {"CS 18200", "CS 24000", "MA 16200", "MA 16600"}
    assert set(pick("Computer Science", SECOND)) == {"CS 25000", "CS 25100", "MA 26100", "MA 27101"}


def test_needs_prerequisites_that_are_finished():
    assert "CS 18200" not in pick("Computer Science", ["CS 18000"])  # also needs calculus I
    assert "CS 25200" not in pick("Computer Science", SECOND, planned=["CS 25000", "CS 25100"])


def test_far_off_courses_are_not_promoted_once_the_next_ones_are_planned():
    assert "STAT 35000" not in pick("Computer Science", SECOND, planned=["CS 25000", "CS 25100", "MA 26100"])


def test_a_low_grade_does_not_count_as_a_prerequisite():
    why = pick("Computer Science", FIRST, low=["CS 18000"])
    assert "CS 18000" in why and "CS 24000" not in why


def test_only_offered_courses():
    assert set(pick("Computer Science", FIRST, offered={"CS 18200"})) == {"CS 18200"}


def test_spring_courses_are_due_in_spring():
    done = ["MA 16100"]  # general chemistry I, from fall, is still missing
    assert "MA 16200" not in pick("Chemistry", done)
    assert {"MA 16200", "CHM 12500"} <= set(pick("Chemistry", done, spring=True))


def test_no_requirements_no_marks():
    assert important(None, [], {"CS 18000"}) == {}


@pytest.mark.parametrize("major", PROGRAMS)
def test_every_major_can_be_followed_to_the_end(major):
    """Taking what's marked, semester by semester, never repeats a course or needs one that can't be reached."""
    done = []
    for _ in range(40):
        why = pick(major, done)
        if not why:
            break
        assert not set(why) & set(done)
        groups = [g for g in audit(major, done, [])["groups"] if g["status"] == "open" and any(c in why for o in g["options"] for c in o.split("+"))]
        assert len(groups) <= LIMIT + 1
        done += list(dict.fromkeys(next(c for o in g["options"] for c in o.split("+") if c in why) for g in groups))
    assert not why and len(done) >= 2
    left = [g["options"] for g in audit(major, done, [])["groups"] if g["status"] == "open" and len(g["options"]) <= 3
            and any(c in GUIDES[major] for o in g["options"] for c in o.split("+"))]
    # What's left waits for something the app doesn't track for this major, or for another of these.
    waiting = {c for options in left for o in options for c in o.split("+")}
    tracked = {c for g in PROGRAMS[major]["groups"] for o in g["options"] for c in o.split("+")}
    for options in left:
        needs = [set(n) for o in options for c in o.split("+") if c in GUIDES[major] for n in GUIDES[major][c]["needs"]]
        assert any(not n & tracked or n & waiting for n in needs), options
    assert len(left) <= 3, left

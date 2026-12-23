import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest

import purdue_live as live


def rows(*lines):
    """"and ( CS 24000 C" style shorthand: (join, open, code, grade, close)."""
    return [dict(zip(("join", "open", "code", "grade", "close"), line)) | {"test": ""} for line in lines]


CS251 = rows(("", "", "CS 18200", "C", ""), ("and", "(", "CS 24000", "C", ""), ("or", "", "CS 24200", "C", ")"))


@pytest.mark.parametrize("completed, low, met", [
    ([], [], False),
    (["CS 18200"], [], False),
    (["CS 18200", "CS 24200"], [], True),
    (["CS 24000", "CS 24200"], [], False),
    (["CS 18200", "CS 24000"], ["CS 24000"], False),
])
def test_prerequisites(completed, low, met):
    assert live.prerequisites_met(CS251, completed, low) is met


def test_prerequisites_admit_when_they_cannot_tell():
    calc = rows(("", "", "MA 16600", "C-", ""))
    assert live.prerequisites_met(calc, ["MA 16600"], ["MA 16600"]) is None
    test_score = [dict(join="", open="", code="", test="ALEKS", grade="", close="")]
    assert live.prerequisites_met(test_score, []) is None
    assert live.prerequisites_met(rows(("", "(", "CS 18000", "C", "")), ["CS 18000"]) is None
    assert live.prerequisites_met([], []) is True


def test_and_comes_before_or():
    mixed = rows(("", "", "A 1", "C", ""), ("or", "", "B 1", "C", ""), ("and", "", "C 1", "C", ""))
    assert live.prerequisites_met(mixed, ["A 1"]) is True
    assert live.prerequisites_met(mixed, ["B 1"]) is False


def test_reading_purdues_tables():
    cells = lambda *c: "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"
    table = cells("", "", "", "", "CS-Computer Sciences", "18200", "Undergraduate", "C", "") + \
        cells("And", "(", "", "", "STAT-Statistics", "24200", "Undergraduate", "C", ")")
    parsed = live.parse_prerequisites(table)
    assert live.describe(parsed) == "CS 18200 and (STAT 24200), with a C or better"
    text = ('<span class="status-bold">Not all restrictions are applicable.</span><span class="status-bold">Must be in:</span>'
            '<span class="detail-popup-indentation">Computer Science (CS)</span><span class="detail-popup-indentation">Math &amp; Stats</span>')
    assert live.parse_restrictions(text) == ["Must be in: Computer Science (CS), Math & Stats"]


def meeting(start=930, room="ET 202", people=()):
    return {"days": [0], "start": start, "end": start + 50, "from": "2027-01-11", "to": "2027-05-01", "room": room,
            "instructors": list(people)}


def now(start=930, room="ET 202", campus="PIN", title="AI Competency", linked=False):
    return {"campus": campus, "title": title, "type": "Lecture", "linked": linked, "seats": 5, "capacity": 70, "waitlist": 0,
            "meetings": [meeting(start, room)]}


OURS = [{"campus": "PIN", "sections": [{"crn": "1", "type": "Lecture", "meetings": [meeting(people=["Ada L."])]}]}]


def test_nothing_changes_when_purdue_agrees():
    assert live.apply(OURS, {"1": now()}, "AI Competency") == (OURS, [])
    tba = [{"campus": "PWL", "sections": [{"crn": "1", "type": "Lecture", "meetings": [meeting(room="TBA TBA")]}]}]
    assert live.apply(tba, {"1": now(room="", campus="PWL")}, "AI Competency")[1] == []


def test_a_moved_section_is_updated():
    classes, changes = live.apply(OURS, {"1": now(600, "WALC 1055", "PWL")}, "AI Competency")
    assert classes[0]["campus"] == "PWL"
    assert (classes[0]["sections"][0]["meetings"][0]["start"], classes[0]["sections"][0]["meetings"][0]["room"]) == (600, "WALC 1055")
    assert len(changes) == 2


def test_removed_new_and_unrelated_sections():
    found = {"2": now(campus="PWL"), "3": now(linked=True), "4": now(title="Something Else"), "5": now()}
    classes, changes = live.apply(OURS, found, "AI Competency", known={"5"})
    assert [s["crn"] for c in classes for s in c["sections"]] == ["2"]
    assert len(changes) == 3 and "removed" in changes[0] and "added" in changes[1] and "isn't in the scheduler" in changes[2]


def test_an_empty_answer_never_deletes_anything():
    classes, changes = live.apply(OURS, {}, "AI Competency")
    assert classes == OURS and "nothing was changed" in changes[0]


def test_reading_a_section():
    m = {d: d == "monday" for d in live.DAYS} | {"beginTime": "1530", "endTime": "1620", "startDate": "01/11/2027",
                                                  "endDate": "05/01/2027", "building": "ASYNC", "room": "ONLINE", "campus": "PWL"}
    row = {"campusDescription": "Indianapolis and W Lafayette", "courseTitle": "Arts &amp; AI", "scheduleTypeDescription": "Lecture",
           "isSectionLinked": False, "seatsAvailable": 25, "maximumEnrollment": 70, "waitCount": 0,
           "meetingsFaculty": [{"meetingTime": m, "faculty": [{"displayName": "Lovelace, Ada K."}]}]}
    s = live.to_section(row)
    assert (s["campus"], s["title"]) == ("PWL", "Arts & AI")
    assert s["meetings"] == [{"days": [0], "start": 930, "end": 980, "from": "2027-01-11", "to": "2027-05-01",
                              "room": "ASYNC ONLINE", "instructors": ["Ada K. Lovelace"]}]

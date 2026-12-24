"""Every row here is made up."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import transcript


def taken(code, title, grade, credits="3.000", points="0.00"):
    return f"{code.replace(' ', chr(9))}\tUG\t\n{title}\n{grade}\t{credits}\t{points}\t\n"


def codes(found):
    return [c["code"] for c in found["courses"]]


def test_a_class_table():
    found = transcript.read(taken("GEOL 10300", "Rocks & Minerals I", "B+", "4.000", "13.20") + taken("DANC 10100", "Intro To C", "D-"))
    assert found["courses"] == [
        {"code": "GEOL 10300", "title": "Rocks & Minerals I", "credits": 4, "grade": "B+", "low": False, "taken": None},
        {"code": "DANC 10100", "title": "Intro To C", "credits": 3, "grade": "D-", "low": True, "taken": None}]
    assert found["other"] == found["skipped"] == []


def test_transfer_credit():
    found = transcript.read("LATN\t10100\tLatin Level I\tTR\t3.000\t0.00\t\nART\t1XXXX\tDrawing: Basics\tTR\t3.000\t0.00\nART\t1XXXX\tClay\tTR\t2.000\t0.00")
    assert codes(found) == ["LATN 10100"] and found["courses"][0]["taken"] == "credit" and not found["courses"][0]["low"]
    assert found["other"] == [{"code": "ART 1XXXX", "title": "Drawing: Basics", "credits": 3}, {"code": "ART 1XXXX", "title": "Clay", "credits": 2}]


def test_only_finished_and_passed_courses_count():
    text = taken("GEOL 10300", "Rocks", "F") + taken("DANC 10100", "Dance", "W") + "MUS\t25000\tUG\t\nMusic\n3.000\n" + taken("ASTR 22000", "Stars", "P")
    found = transcript.read(text)
    assert codes(found) == ["ASTR 22000"]
    assert {s["code"]: s["why"] for s in found["skipped"]} == {"GEOL 10300": "grade F", "DANC 10100": "grade W", "MUS 25000": "no grade yet"}


def test_the_last_grade_counts():
    first, again = taken("GEOL 10300", "Rocks", "F"), taken("GEOL 10300", "Rocks", "B")
    found = transcript.read(first + again)
    assert codes(found) == ["GEOL 10300"] and not found["skipped"]
    assert codes(transcript.read(again + first)) == []
    assert codes(transcript.read(again + taken("GEOL 10300", "Rocks", "W"))) == ["GEOL 10300"]


def test_headings_say_when():
    found = transcript.read("Term: Fall 2025\n" + taken("GEOL 10300", "Rocks", "A") + "Current Term\t3.000\t3.000\t12.00\nSpring 2026\n" + taken("DANC 10100", "Dance", "A"))
    assert [c["taken"] for c in found["courses"]] == ["202610", "202620"]


def test_spaces_and_windows_lines():
    text = taken("GEOL 10300", "Rocks", "C-").replace("\t", "   ").replace("\n", "\r\n")
    assert transcript.read(text)["courses"][0]["low"]


def test_text_without_courses():
    assert transcript.read("Hello\nTotal 12.000 12.000 40.00") == {"courses": [], "other": [], "skipped": []}

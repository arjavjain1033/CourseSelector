"""Every row here is made up."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import pytest
import transcript


def printed(*pages):
    """A small PDF with these lines on each page."""
    objects = ["<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}]>>",
               "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for i, lines in enumerate(pages):
        text = "".join(f"BT /F1 9 Tf 30 {760 - 14 * n} Td ({line}) Tj ET\n" for n, line in enumerate(lines))
        objects += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents {5 + 2 * i} 0 R>>",
                    f"<</Length {len(text)}>>stream\n{text}endstream"]
    out, starts = "%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        starts.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{s:010} 00000 n \n" for s in starts)
    return (out + f"xref\n0 {len(starts) + 1}\n0000000000 65535 f \n{table}trailer<</Size {len(starts) + 1}/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF").encode()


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


FOOTER = ["1/2/26, 3:04 PM Academic Transcript", "https://example.edu/transcript 1/2"]
PRINTED = printed(
    ["Transfer Credit Accepted by Institution", "Subject Course Title Grade Credit hours Quality points R", "LATN 10100 Latin Level I TR 3.000 0.00",
     "ART 1XXXX Drawing: Basics TR 3.000 0.00", "Attempt Hours Passed Hours Earned Hours GPA Hours Quality Points GPA", *FOOTER],
    ["Current Period 6.000 6.000 6.000 0.000 0.00 0.00", "Institution Credit", "Period : Fall 2025", "GEOL 10300 UG Rocks & Minerals I B+ 4.000 13.20",
     "DANC 10100 UG Dance D+ 1.000 1.30", "MUS 25000 UG Music F 3.000 0.00", "Cumulative 8.000 5.000 5.000 8.000 14.50 1.81",
     "Course\\(s\\) in Progress", "Period : Spring 2026", "ASTR 22000 UG Stars 3.000", *FOOTER])


def test_the_whole_page_as_a_pdf():
    found = transcript.read(transcript.from_pdf(PRINTED))
    assert [(c["code"], c["taken"], c["credits"], c["low"]) for c in found["courses"]] == [
        ("LATN 10100", "credit", 3, False), ("GEOL 10300", "202610", 4, False), ("DANC 10100", "202610", 1, True)]
    assert [c["code"] for c in found["other"]] == ["ART 1XXXX"]
    assert {s["code"]: s["why"] for s in found["skipped"]} == {"MUS 25000": "grade F", "ASTR 22000": "no grade yet"}


@pytest.mark.parametrize("data, why", [(b"hello", "isn't a PDF"), (b"", "isn't a PDF"), (b"%PDF-1.4\nbroken", "couldn't be read"), (printed([]), "only a picture")])
def test_files_that_cant_be_read(data, why):
    with pytest.raises(ValueError, match=why):
        transcript.from_pdf(data)


def test_spaces_and_windows_lines():
    text = taken("GEOL 10300", "Rocks", "C-").replace("\t", "   ").replace("\n", "\r\n")
    assert transcript.read(text)["courses"][0]["low"]


def test_text_without_courses():
    assert transcript.read("Hello\nTotal 12.000 12.000 40.00") == {"courses": [], "other": [], "skipped": []}

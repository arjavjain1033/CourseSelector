"""Read courses out of Purdue's academic transcript page, copied as text or printed to a PDF.

A class at Purdue is copied as several lines: subject, number and level, then the title,
then the grade, credits and quality points. Transfer and AP credit is one line, with TR
as its grade. In a PDF every row is one line. Nothing here is saved; the student checks the result first.
"""
import io
import re

MOST_PAGES = 40
START = re.compile(r"^\s*([A-Z&]{2,5})\s+(\d{5}|\d{3}|\dX{2,4})(?=\s|$)(.*)$")
START_ANYWHERE = re.compile(START.pattern, re.M)
TERM = re.compile(r"^\s*(?:(?:term|period)\s*:?\s*)?(fall|spring|summer)\s+(20\d\d)\b", re.I)
LEVEL = re.compile(r"^\s*(UG|GR|PR|ND)\b")
NUMBER = r"\d+\.\d+"
GRADED = re.compile(rf"(?:^|\s)([ABCD][+-]?|[A-Z]{{1,3}})\s+({NUMBER})\s+{NUMBER}(?=\s|$)")
UNGRADED = re.compile(rf"\s{NUMBER}(?=\s|$)")
PASSED = re.compile(r"[ABCD][+-]?|P|S|CR|TR")
LOW = {"C-", "D+", "D", "D-"}
SEASONS = {"fall": "10", "spring": "20", "summer": "30"}


def from_pdf(data):
    """The text of a transcript page saved as a PDF. Raises ValueError with what to tell the student."""
    import pypdf  # only needed here, so the app starts faster without it

    if b"%PDF-" not in data[:1024]:
        raise ValueError("That isn't a PDF. Print the transcript page and choose Save as PDF.")
    try:
        file = pypdf.PdfReader(io.BytesIO(data))
        locked = file.is_encrypted
        pages = [] if locked else file.pages[:MOST_PAGES]
        text = "\n".join(page.extract_text() for page in pages)
        if not START_ANYWHERE.search(text):  # some browsers save a table cell by cell
            text = "\n".join(page.extract_text(extraction_mode="layout") for page in pages)
    except Exception as e:  # a damaged file can fail in many ways
        raise ValueError("That PDF couldn't be read. Save the transcript page again, then retry.") from e
    if locked:
        raise ValueError("That PDF is locked. Save the transcript page yourself with Save as PDF.")
    if not text.strip():
        raise ValueError("That PDF is only a picture. Print the transcript page and choose Save as PDF.")
    return text


def term_code(season, year):
    return f"{int(year) + (season.lower() == 'fall')}{SEASONS[season.lower()]}"


def rows(text):
    """[(subject, number, rest of the row, term from the heading above it)]"""
    found, term = [], None
    for line in text.splitlines():
        heading, start = TERM.match(line), START.match(line)
        if heading:
            term = term_code(*heading.groups())
        elif start:
            found.append([start[1], start[2], LEVEL.sub("", start[3]), term])
        elif found:
            found[-1][2] += f" {line}"
    return [(s, n, " ".join(rest.split()), t) for s, n, rest, t in found]


def read(text):
    """{"courses", "other", "skipped"}. The last grade counts for a course that was taken again.

    `other` is credit without a course number, such as 1XXXX: it only counts toward the
    degree's total credits.
    """
    courses, other, skipped = {}, [], {}
    for subject, number, rest, term in rows(text):
        generic = "X" in number
        code = f"{subject} {number if generic else number.ljust(5, '0')}"
        graded = GRADED.search(rest)
        if not graded:
            if code not in courses:
                skipped[code] = "no grade yet" if UNGRADED.search(f" {rest}") else "couldn't find a grade"
            continue
        grade, credits = graded[1], float(graded[2])
        title = rest[:graded.start()].strip()
        if not PASSED.fullmatch(grade):
            # A withdrawal leaves an earlier grade alone; a failed retake replaces it.
            if grade == "F":
                courses.pop(code, None)
            if code not in courses:
                skipped[code] = f"grade {grade}"
        elif generic:
            item = {"code": code, "title": title, "credits": credits}
            if item not in other:
                other.append(item)
        else:
            skipped.pop(code, None)
            courses[code] = {"code": code, "title": title, "credits": credits, "grade": grade, "low": grade in LOW,
                             "taken": "credit" if grade == "TR" else term}
    return {"courses": list(courses.values()), "other": other,
            "skipped": [{"code": c, "why": why} for c, why in skipped.items()]}

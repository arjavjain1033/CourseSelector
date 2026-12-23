"""Check one course against Purdue's own class search, when the student asks.

This is the public search behind MyPurdue registration, and needs no login. It
isn't a documented API, so it may change without notice. Each check is a handful
of requests with a pause between them; don't use this to download the catalog.
"""
import html
import re
import threading
import time

import requests

from schedule import NO_PLACE

BASE = "https://apps.mypurdue.purdue.edu/StudentRegistrationSsb/ssb"
CAMPUSES = {"West Lafayette": "PWL", "Indianapolis and W Lafayette": "PIN"}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
PAUSE = 0.5
one_at_a_time = threading.Lock()


class Unavailable(Exception):
    """Purdue didn't answer, or answered with something we can't read."""


def fetch(term, subject, number, title):
    """Return {"sections": {crn: section}, "prerequisites": [...], "restrictions": [...]}."""
    with one_at_a_time, requests.Session() as session:
        def ask(method, path, **options):
            r = session.request(method, f"{BASE}/{path}", timeout=20, **options)
            r.raise_for_status()
            time.sleep(PAUSE)
            return r

        try:
            # The search only answers once the session has chosen a term.
            ask("GET", "term/termSelection", params={"mode": "search"})
            ask("POST", "term/search", params={"mode": "search"}, data={"term": term})
            rows, total = [], 1
            while len(rows) < total:
                page = ask("GET", "searchResults/searchResults", params={
                    "txt_term": term, "txt_subject": subject, "txt_courseNumber": number,
                    "pageOffset": len(rows), "pageMaxSize": 500,
                    "sortColumn": "subjectDescription", "sortDirection": "asc",
                }).json()
                if not page["success"] or (not page["data"] and page["totalCount"]):
                    raise Unavailable
                rows += page["data"]
                total = page["totalCount"]
            sections = {row["courseReferenceNumber"]: to_section(row) for row in rows}
            # One number can cover several titles with different rules.
            crn = next((c for c, s in sections.items() if same_title(s["title"], title)), None)
            about = {"term": term, "courseReferenceNumber": crn}
            return {
                "sections": sections,
                "prerequisites": parse_prerequisites(
                    ask("POST", "searchResults/getSectionPrerequisites", data=about).text) if crn else [],
                "restrictions": parse_restrictions(
                    ask("POST", "searchResults/getRestrictions", data=about).text) if crn else [],
            }
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            raise Unavailable from e


def clean(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def same_title(a, b):
    return re.sub(r"\W", "", a).lower() == re.sub(r"\W", "", b).lower()


def to_section(row):
    # Like Purdue.io, go by the room's campus: online sections often have a different one on the section itself.
    rooms = {m["meetingTime"]["campus"] for m in row["meetingsFaculty"]} - {None}
    return {
        "campus": rooms.pop() if len(rooms) == 1 else CAMPUSES.get(clean(row["campusDescription"] or "")),
        "title": clean(row["courseTitle"]),
        "type": clean(row["scheduleTypeDescription"]),
        "linked": row["isSectionLinked"],
        "seats": row["seatsAvailable"],
        "capacity": row["maximumEnrollment"],
        "waitlist": row["waitCount"],
        "meetings": [to_meeting(m) for m in row["meetingsFaculty"]],
    }


def to_meeting(entry):
    """The same shape as purdue.to_meeting()."""
    m = entry["meetingTime"]
    minutes = lambda t: int(t[:2]) * 60 + int(t[2:]) if t else None
    date = lambda d: f"{d[6:]}-{d[:2]}-{d[3:5]}" if d else None
    return {
        "days": [i for i, day in enumerate(DAYS) if m[day]],
        "start": minutes(m["beginTime"]),
        "end": minutes(m["endTime"]),
        "from": date(m["startDate"]),
        "to": date(m["endDate"]),
        "room": f"{m['building']} {m['room'] or ''}".strip() if m["building"] else "",
        # "Borkowski, Michael H." -> "Michael H. Borkowski"
        "instructors": [" ".join(reversed(clean(p["displayName"]).split(", ", 1))) for p in entry["faculty"]],
    }


# --- Prerequisites -----------------------------------------------------------

def parse_prerequisites(text):
    """[{"join", "open", "code", "test", "grade", "close"}], one per line of Purdue's table."""
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S):
        cells = [clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) == 9:
            join, opening, test, _, subject, number, _, grade, closing = cells
            rows.append({"join": join.lower(), "open": opening, "test": test, "grade": grade, "close": closing,
                         "code": f"{subject.split('-')[0]} {number}" if number else ""})
    return rows


def parse_restrictions(text):
    """Lines such as "Must be enrolled in one of the following Majors: Computer Science (CS), ..."."""
    lines = []
    for kind, words in re.findall(r'<span class="(status-bold|detail-popup-indentation)">(.*?)</span>', text, re.S):
        if kind == "status-bold":
            lines.append((clean(words), []))
        elif lines:
            lines[-1][1].append(clean(words))
    return [f"{head} {', '.join(items)}" for head, items in lines if items]


def describe(rows):
    """'CS 18200 (C) and (CS 24000 (C) or CS 24200 (C))', with a shared grade said once."""
    grades = {r["grade"] for r in rows}
    shared = grades.pop() if len(grades) == 1 else None
    parts = []
    for r in rows:
        name = r["code"] or r["test"] or "another requirement"
        grade = f" ({r['grade']})" if r["grade"] and shared is None else ""
        parts.append(f"{r['join']} {r['open']}{name}{grade}{r['close']}".strip())
    return " ".join(parts) + (f", with {'an' if shared[0] in 'AF' else 'a'} {shared} or better" if shared else "")


def prerequisites_met(rows, completed, low=()):
    """True, False, or None when we can't tell (a test score, or a grade between C- and C)."""
    def one(r):
        if not r["code"]:
            return None
        if r["code"] not in completed:
            return False
        if r["code"] in low:  # we only know it was below C
            return False if r["grade"] in ("A", "A-", "B+", "B", "B-", "C+", "C") else None
        return True

    # The usual order: "and" before "or", brackets first.
    tokens = []
    for r in rows:
        tokens += [r["join"]] * bool(r["join"]) + list(r["open"]) + [one(r)] + list(r["close"])

    def either(i):
        value, i = both(i)
        while i < len(tokens) and tokens[i] == "or":
            right, i = both(i + 1)
            value = True if True in (value, right) else None if None in (value, right) else False
        return value, i

    def both(i):
        value, i = single(i)
        while i < len(tokens) and tokens[i] == "and":
            right, i = single(i + 1)
            value = False if False in (value, right) else None if None in (value, right) else True
        return value, i

    def single(i):
        if tokens[i] == "(":
            value, i = either(i + 1)
            return value, i + 1
        return tokens[i], i + 1

    if not tokens:
        return True
    try:
        value, end = either(0)
    except IndexError:
        return None
    return value if end == len(tokens) else None  # brackets we couldn't follow


# --- Bringing our copy up to date --------------------------------------------

def key(meeting):
    room = meeting["room"]
    return (meeting["days"], meeting["start"] or 0, meeting["end"] or 0, meeting["from"] or "", meeting["to"] or "",
            "" if room.split(" ")[0] in NO_PLACE else room)


def apply(classes, live, title, known=()):
    """Update a course's classes from fetch()["sections"]. Returns (classes, changes in words).

    `known` are CRNs we already list under another title of the same number.
    """
    if not live:
        return classes, ["Purdue's search doesn't list this course, so nothing was changed."]
    updated, changes, seen = [], [], set(known)
    for cls in classes:
        kept = []
        for s in cls["sections"]:
            seen.add(s["crn"])
            now = live.get(s["crn"])
            if not now:
                changes.append(f"{s['type']} {s['crn']} is no longer listed and was removed.")
                continue
            if sorted(map(key, s["meetings"])) != sorted(map(key, now["meetings"])):
                changes.append(f"{s['type']} {s['crn']} has a new time, date or room.")
            people = sorted({p for m in s["meetings"] for p in m["instructors"]})
            meetings = [m | {"instructors": m["instructors"] or people} for m in now["meetings"]]
            kept.append(s | {"meetings": meetings})
        campuses = {live[s["crn"]]["campus"] for s in kept}
        campus = campuses.pop() if len(campuses) == 1 else None
        if campus and campus != cls["campus"]:
            changes.append(f"{', '.join(s['crn'] for s in kept)} moved to another campus.")
        if kept:
            updated.append(cls | {"campus": campus or cls["campus"], "sections": kept})
    for crn, s in live.items():
        if crn in seen or not same_title(s["title"], title):
            continue
        if s["linked"] or not s["campus"]:
            # We don't know which lecture it goes with; sync.py gets that from Purdue.io.
            changes.append(f"{s['type']} {crn} is new but isn't in the scheduler yet.")
        else:
            changes.append(f"{s['type']} {crn} is new and was added.")
            updated.append({"campus": s["campus"], "sections": [{"crn": crn, "type": s["type"], "meetings": s["meetings"]}]})
    return updated, changes

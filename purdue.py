"""Client for the public Purdue.io API, plus conversion to our documents."""
import re
from collections import Counter, defaultdict

import requests

BASE = "https://api.purdue.io/odata/"
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def get(path, **options):
    r = requests.get(BASE + path, params={f"${k}": v for k, v in options.items()}, timeout=120)
    r.raise_for_status()
    return r.json()["value"]


def quote(text):
    """Escape a string for an OData literal."""
    return "'" + text.replace("'", "''") + "'"


def instructors_for(subject, number):
    """Lecturers of a course by term, newest term first."""
    courses = get(
        "Courses",
        filter=f"Subject/Abbreviation eq {quote(subject)} and Number eq {quote(number)}",
        expand="Classes($expand=Term,Sections($expand=Meetings($expand=Instructors)))",
    )
    by_term = defaultdict(set)
    names = {}
    for course in courses:
        for cls in course["Classes"]:
            code = cls["Term"]["Code"]
            names[code] = cls["Term"]["Name"]
            for section in cls["Sections"]:
                if section["Type"] != "Lecture":
                    continue
                for meeting in section["Meetings"]:
                    by_term[code].update(p["Name"] for p in meeting["Instructors"])
    return [
        {"term": names[code], "instructors": sorted(by_term[code])}
        for code in sorted(by_term, reverse=True)
        if by_term[code]
    ]


def named(text):
    """Everyone who has taught here with all of these words in their name, closest matches first."""
    words = text.lower().split()
    people = get("Instructors", filter=" and ".join(f"contains(tolower(Name),{quote(w)})" for w in words), select="Name")

    def rank(name):
        parts = re.split(r"[\s-]+", name.lower())
        surname = name.lower().split()[-1]
        return not all(w in parts for w in words), not all(any(p.startswith(w) for p in parts) for w in words), "-" in surname, surname, name
    return sorted({p["Name"] for p in people}, key=rank)


def taught_by(name):
    """What an instructor has taught, most recent first: (courses, how many people have this name)."""
    people = get(
        "Instructors",
        filter=f"Name eq {quote(name)}",
        expand="Meetings($select=Id;$expand=Section($select=Id;$expand=Class($select=Id;"
               "$expand=Term($select=Code,Name),Course($select=Number,Title;$expand=Subject($select=Abbreviation)))))",
    )
    courses = {}
    for person in people:
        for meeting in person["Meetings"]:
            cls = meeting["Section"]["Class"]
            code = f"{cls['Course']['Subject']['Abbreviation']} {cls['Course']['Number']}"
            course = courses.setdefault(code, {"title": {}, "terms": {}})
            course["terms"][cls["Term"]["Code"]] = cls["Term"]["Name"]
            course["title"][cls["Term"]["Code"]] = cls["Course"]["Title"]
    ordered = sorted(courses.items(), key=lambda c: (max(c[1]["terms"]), len(c[1]["terms"])), reverse=True)
    return [{
        "code": code,
        "title": c["title"][max(c["title"])],
        "latest": c["terms"][max(c["terms"])],
        "terms": len(c["terms"]),
        "years": sorted({int(name.split()[-1]) for name in c["terms"].values()}),
    } for code, c in ordered], len(people)


def terms():
    """Real terms, oldest first (the API includes a 999999 placeholder)."""
    return sorted((t for t in get("Terms") if t["StartDate"]), key=lambda t: t["Code"])


def next_term(all_terms, today):
    """The next fall or spring term to start, or the newest one if none is upcoming."""
    regular = [t for t in all_terms if t["Code"].endswith(("10", "20"))]
    return next((t for t in regular if t["StartDate"] > today), regular[-1])


def offerings(term, subject):
    """Everything one subject offers in a term: one document per course."""
    classes = get(
        "Classes",
        filter=f"Term/Code eq {quote(term['Code'])} and Course/Subject/Abbreviation eq {quote(subject['Abbreviation'])}",
        expand="Campus,Course,Sections($expand=Meetings($expand=Instructors,Room($expand=Building)))",
    )
    docs = {}
    for cls in classes:
        course = cls["Course"]
        doc = docs.setdefault(course["Id"], {
            "_id": f"{term['Code']}-{course['Id']}",
            "term": term["Code"],
            "subject": subject["Abbreviation"],
            "subjectName": subject["Name"],
            "number": course["Number"],
            "code": f"{subject['Abbreviation']} {course['Number']}",
            "level": int(course["Number"][0]) if course["Number"][:1].isdigit() else 0,
            "title": course["Title"],
            "credits": course["CreditHours"],
            "description": course["Description"] or "",
            "classes": [],
        })
        doc["classes"].append({
            "campus": cls["Campus"]["Code"] if cls["Campus"] else "",
            "sections": [to_section(s) for s in cls["Sections"]],
        })
    return list(docs.values())


def catalog(subject):
    """Every course a subject has ever listed, for autofill: one document per number."""
    titles = defaultdict(Counter)
    abbr = subject["Abbreviation"]
    for c in get("Courses", filter=f"Subject/Abbreviation eq {quote(abbr)}", select="Number,Title"):
        titles[c["Number"]][c["Title"]] += 1
    # Purdue.io repeats a number for each title it has had; keep the most common.
    return [
        {"_id": f"{abbr} {number}", "subject": abbr, "number": number, "title": names.most_common(1)[0][0]}
        for number, names in titles.items()
    ]


def to_section(section):
    return {
        "crn": section["Crn"],
        "type": section["Type"],
        "meetings": [to_meeting(m) for m in section["Meetings"]],
    }


def to_meeting(meeting):
    start = minutes(meeting["StartTime"])
    room = meeting["Room"]
    building = room and room["Building"]
    return {
        "days": [i for i, day in enumerate(DAYS) if day in meeting["DaysOfWeek"]],
        "start": start,
        "end": None if start is None else start + duration(meeting["Duration"]),
        "from": meeting["StartDate"],
        "to": meeting["EndDate"],
        "room": f"{building['ShortCode']} {room['Number']}" if building else "",
        "instructors": [p["Name"] for p in meeting["Instructors"]],
    }


def minutes(clock):
    """'09:30:00.0000000' -> minutes after midnight; None when unscheduled."""
    return int(clock[:2]) * 60 + int(clock[3:5]) if clock else None


def duration(iso):
    """'PT1H50M' -> 110"""
    hours = re.search(r"(\d+)H", iso)
    mins = re.search(r"(\d+)M", iso)
    return (int(hours[1]) * 60 if hours else 0) + (int(mins[1]) if mins else 0)

"""Download the approved course lists for the science and university core.

    python core_lists.py

Writes core_lists.json, which requirements.py reads. The lists change a little
every year, so run this again before planning a new term.
"""
import csv
import html
import io
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

SCIENCE = "https://www.purdue.edu/science/Current_Students/"
PAGES = {
    "general_education": SCIENCE + "general_education_elective_list.php",
    "culture": SCIENCE + "all_current_approved_courses.php",
    "great_issues": SCIENCE + "curriculum_and_degree_requirements/Great%20Issues%20Courses.php",
}
UNIVERSITY = "https://tableau.it.purdue.edu/t/public/views/ActiveUCCRequirementCourses/ActiveUCCRequirementCourses.csv"
OUTCOMES = {
    "UCC01": "written_communication",
    "UCC02": "information_literacy",
    "UCC03": "oral_communication",
    "UCC04": "science",
    "UCC05": "humanities",
    "UCC06": "social_science",
    "UCC07": "quantitative_reasoning",
    "UCC08": "science_technology_society",
    "UCC09": "ai_competency",
}
# Listed twice only because the course was renamed, so every section counts.
RENAMED = {"HDFS 20100", "POL 23500", "ENTR 47000", "LC 23900", "HIST 37500"}
FILE = Path(__file__).with_name("core_lists.json")


def is_topics(number, titles):
    """One number shared by several titles, of which only some are approved."""
    return len(titles) > 1 or any("*" in t for t in titles) or (number[0] >= "2" and number[1] == "9")


def parse_page(text):
    """Return (codes, topics codes) from a College of Science list page."""
    titles = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S):
        cells = [html.unescape(re.sub("<.*?>", "", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) == 7 and re.fullmatch(r"\d{5}", cells[1]):
            titles.setdefault((cells[0].split(" - ")[0].strip(), cells[1]), set()).add(cells[2])
    topics = sorted(f"{s} {n}" for (s, n), names in titles.items() if is_topics(n, names) and f"{s} {n}" not in RENAMED)
    return sorted(set(f"{s} {n}" for s, n in titles) - set(topics)), topics


def parse_university(text):
    """Return {list name: codes} for courses active at West Lafayette."""
    lists = {name: set() for name in OUTCOMES.values()}
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        name = OUTCOMES.get(row["UCC Requirement"][:5])
        code = re.match(r"([A-Z&]+)(\d{5}) ", row["Course "])
        active = row["LAST_TERM_WITH_ATTR_DESC"] == "The End of Time"
        if name and code and active and "PWL" in row["CAMPUS_LIST"].split(", "):
            lists[name].add(f"{code[1]} {code[2]}")
    return {name: sorted(found) for name, found in lists.items()}


def download(url):
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    time.sleep(1)
    return r


def main():
    result = {"fetched": date.today().isoformat(), "topics": {}}
    for name, url in PAGES.items():
        result[name], result["topics"][name] = parse_page(download(url).text)
    result |= parse_university(download(UNIVERSITY).content.decode("utf-8"))
    empty = [name for name, found in result.items() if not found]
    if empty:
        sys.exit(f"Nothing found for {', '.join(empty)}; the page layout may have changed. Kept the old file.")
    FILE.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for name, found in result.items():
        if name not in ("fetched", "topics"):
            print(f"{name}: {len(found)} courses, {len(result['topics'].get(name, []))} topics numbers left out")


if __name__ == "__main__":
    main()

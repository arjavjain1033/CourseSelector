"""Professor ratings from RateMyProfessors, looked up one professor at a time."""
import re
import time
import unicodedata

import requests

URL = "https://www.ratemyprofessors.com/graphql"
SCHOOL = "U2Nob29sLTc4Mw=="  # base64 of "School-783": Purdue University - West Lafayette
PAUSE = 600  # seconds to leave the site alone after it fails or refuses
QUERY = """
query ($query: TeacherSearchQuery!) {
  newSearch {
    teachers(query: $query, first: 20) {
      edges { node {
        firstName lastName department avgRating avgDifficulty numRatings wouldTakeAgainPercent
        school { id }
      } }
    }
  }
}
"""
_paused_until = 0


class Unavailable(Exception):
    pass


def search(text):
    global _paused_until
    if time.monotonic() < _paused_until:
        raise Unavailable
    try:
        r = requests.post(
            URL,
            json={"query": QUERY, "variables": {"query": {"text": text, "schoolID": SCHOOL}}},
            headers={"User-Agent": "course-selector/1.0"},
            timeout=8,
        )
        r.raise_for_status()
        return [e["node"] for e in r.json()["data"]["newSearch"]["teachers"]["edges"]]
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        _paused_until = time.monotonic() + PAUSE
        raise Unavailable from e


def words(name):
    """'José M. Pérez-Gil' -> ['jose', 'perez', 'gil']: no accents, punctuation or initials."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().replace("'", "")
    return [w for w in re.findall(r"[a-z]+", plain) if len(w) > 1]


def match(name, people):
    """The one person this name can mean, or None. A wrong rating is worse than no rating."""
    ours = words(name)
    if len(ours) < 2:
        return None
    exact, short = [], []
    for p in people:
        first, last = words(p["firstName"] or ""), words(p["lastName"] or "")
        if p["school"]["id"] != SCHOOL or not first or not last or ours[-len(last):] != last:
            continue
        if first[0] == ours[0]:
            exact.append(p)
        elif min(len(first[0]), len(ours[0])) >= 3 and (first[0].startswith(ours[0]) or ours[0].startswith(first[0])):
            short.append(p)  # Josh for Joshua
    found = exact or short
    return found[0] if len(found) == 1 else None


def find(name):
    """A professor's rating, or None if there isn't one that is clearly theirs."""
    parts = name.split()
    if len(parts) < 2:
        return None
    p = match(name, search(f"{parts[0]} {parts[-1]}"))
    if not p or not p["numRatings"]:
        return None
    again = p["wouldTakeAgainPercent"]
    return {
        "rating": p["avgRating"],
        "difficulty": p["avgDifficulty"],
        "again": None if again is None or again < 0 else again,
        "count": p["numRatings"],
        "listed": f"{p['firstName'].strip()} {p['lastName'].strip()}",
        "department": p["department"] or "",
    }

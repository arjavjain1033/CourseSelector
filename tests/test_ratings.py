import pytest
import requests

import ratings


def person(first, last, count=10, again=80, school=ratings.SCHOOL):
    return {"firstName": first, "lastName": last, "department": "Physics", "avgRating": 4, "avgDifficulty": 3,
            "numRatings": count, "wouldTakeAgainPercent": again, "school": {"id": school}}


@pytest.mark.parametrize("name, people, expected", [
    ("Yulia N. Pushkar", [("Yulia", "Pushkar")], "Yulia"),
    ("Nicolle L. Kain", [("Patrick", "Kain")], None),
    ("Thomas E. Daniel", [("Daniel", "Connor")], None),
    ("Joshua E. Boyd", [("Josh", "Boyd"), ("Joshua", "Doyle")], "Josh"),
    ("Joshua E. Boyd", [("Josh", "Boyd"), ("Joshua", "Boyd")], "Joshua"),
    ("Tong Liu", [("Tong", "Liu"), ("Tong", "Liu")], None),  # can't tell which
    ("Gustavo Rodriguez-Rivera", [("Gustavo", "Rodriguez-Rivera")], "Gustavo"),
    ("Andres M. Obando Taborda", [("Andrés ", "Obando Taborda")], "Andrés "),
    ("Jo Li", [("Joanna", "Li")], None),
    ("Staff", [("Staff", "Staff")], None),
])
def test_match(name, people, expected):
    found = ratings.match(name, [person(*p) for p in people])
    assert (found and found["firstName"]) == expected


def test_other_schools_are_ignored():
    assert ratings.match("Pat Lee", [person("Pat", "Lee", school="other")]) is None


def test_find(monkeypatch):
    monkeypatch.setattr(ratings, "search", lambda text: [person("Pat", "Lee", again=-1)])
    assert ratings.find("Pat Q. Lee") == {"rating": 4, "difficulty": 3, "again": None, "count": 10,
                                          "listed": "Pat Lee", "department": "Physics"}
    monkeypatch.setattr(ratings, "search", lambda text: [person("Pat", "Lee", count=0)])
    assert ratings.find("Pat Q. Lee") is None


def test_a_refusal_stops_further_requests(monkeypatch):
    calls = []

    def refuse(*a, **k):
        calls.append(k["headers"]["User-Agent"])
        r = requests.Response()
        r.status_code = 403
        return r
    monkeypatch.setattr(ratings, "_paused_until", 0)
    monkeypatch.setattr(ratings.requests, "post", refuse)
    for _ in range(3):
        with pytest.raises(ratings.Unavailable):
            ratings.find("Pat Lee")
    assert calls == ["course-selector/1.0"]

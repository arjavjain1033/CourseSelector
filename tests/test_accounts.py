"""Accounts, against a temporary database in the local Docker MongoDB (never the one in .env)."""
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError

sys.path.insert(0, str(Path(__file__).parents[1]))
import accounts
import app as web

LOGIN = {"username": "Student_1", "password": "correct horse"}
COURSE = "202620-CS-18000"


@pytest.fixture(scope="module")
def mongo():
    client = MongoClient("mongodb://localhost:27017", serverSelectionTimeoutMS=1000)
    try:
        client.admin.command("ping")
    except PyMongoError:
        pytest.skip("local MongoDB isn't running")
    return client


@pytest.fixture
def db(mongo, monkeypatch):
    name = f"test_{uuid.uuid4().hex}"
    monkeypatch.setattr(accounts, "db", mongo[name])
    monkeypatch.setattr(web, "db", mongo[name])
    monkeypatch.setattr(web.roadmap, "current_term", lambda: "202620")
    web.tables.clear()
    web.plots.clear()
    mongo[name].terms.insert_one({"_id": "202620", "name": "Spring 2026"})
    mongo[name].offerings.insert_one({
        "_id": COURSE, "term": "202620", "code": "CS 18000", "subject": "CS", "number": "18000",
        "title": "Programming", "description": "", "credits": 4, "classes": [],
    })
    yield mongo[name]
    mongo.drop_database(name)


@pytest.fixture
def browser(db):
    return web.app.test_client


def test_everything_but_signing_in_needs_an_account(browser):
    client = browser()
    for rule in web.app.url_map.iter_rules():
        if rule.endpoint in web.OPEN:
            continue
        path = rule.rule
        for name in rule.arguments:
            path = path.replace(f"<{name}>", "x")
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            assert client.open(path, method=method).status_code == 401, (method, path)
    assert client.get("/").status_code == 200


def test_sign_up_out_and_in(browser, db):
    client = browser()
    assert client.post("/api/signup", json=LOGIN).status_code == 200
    assert client.get("/api/state").json["user"] == "student_1"
    old = client.get_cookie("session").value
    client.post("/api/signout")
    assert client.get("/api/state").status_code == 401
    client.set_cookie("session", old)
    assert client.get("/api/state").status_code == 401  # a copied cookie stops working too
    assert client.post("/api/signin", json=LOGIN | {"username": " STUDENT_1 "}).status_code == 200
    assert client.get("/api/state").status_code == 200


def test_secrets_are_not_stored(browser, db):
    client = browser()
    client.post("/api/signup", json=LOGIN)
    stored = str(list(db.users.find()) + list(db.sessions.find()))
    assert LOGIN["password"] not in stored
    assert client.get_cookie("session").value not in stored


def test_students_have_separate_plans(browser):
    one, two = browser(), browser()
    one.post("/api/signup", json=LOGIN)
    two.post("/api/signup", json=LOGIN | {"username": "student_2"})
    one.post(f"/api/plan/{COURSE}")
    assert one.get("/api/state").json["profile"]["selected"] == [COURSE]
    assert two.get("/api/state").json["profile"]["selected"] == []
    two.delete(f"/api/plan/{COURSE}")
    assert one.get("/api/state").json["profile"]["selected"] == [COURSE]


def test_preview_saves_nothing(browser):
    client = browser()
    client.post("/api/signup", json=LOGIN)
    shown = client.get(f"/api/preview/{COURSE}").json
    assert [c["id"] for c in shown["courses"]] == [COURSE] and shown["credits"] == 4
    assert client.get("/api/state").json["profile"]["selected"] == []


def taught(term, name, number, title="Programming"):
    return {"Section": {"Class": {"Term": {"Code": term, "Name": name},
                                  "Course": {"Number": number, "Title": title, "Subject": {"Abbreviation": "CS"}}}}}


def test_professor_card(browser, db, monkeypatch):
    def down(name):
        raise web.ratings.Unavailable
    monkeypatch.setattr(web.ratings, "find", down)
    calls = []
    people = [{"Email": "private@example.com", "Meetings": [
        taught("202510", "Fall 2024", "18000", "Old title"), taught("202610", "Fall 2025", "18000"),
        taught("202610", "Fall 2025", "18000"), taught("202620", "Spring 2026", "24000", "C")]}]
    monkeypatch.setattr(web.purdue, "get", lambda *a, **k: calls.append(k["filter"]) or people)
    client = browser()
    client.post("/api/signup", json=LOGIN)
    card = client.get("/api/professor?name=Pat O'Neil").json
    assert calls == ["Name eq 'Pat O''Neil'"]
    assert card["courses"] == [
        {"code": "CS 24000", "title": "C", "latest": "Spring 2026", "terms": 1},
        {"code": "CS 18000", "title": "Programming", "latest": "Fall 2025", "terms": 2}]
    assert card["rating"] is None and card["ratingNote"].startswith("Ratings aren't available")
    assert "private@example.com" not in str(card)
    looked_up = []
    monkeypatch.setattr(web.ratings, "find", lambda name: looked_up.append(name) or {"count": 12})
    for _ in range(2):  # a failure isn't remembered, an answer is
        assert client.get("/api/professor?name=Pat O'Neil").json["rating"]["count"] == 12
    assert looked_up == ["Pat O'Neil"]
    db.professors.update_one({"_id": "Pat O'Neil"}, {"$set": {"people": 2}})
    assert client.get("/api/professor?name=Pat O'Neil").json["rating"] is None
    assert len(calls) == 1  # the second answer came from our copy


def test_unknown_professor(browser, db, monkeypatch):
    monkeypatch.setattr(web.purdue, "get", lambda *a, **k: [])
    client = browser()
    client.post("/api/signup", json=LOGIN)
    assert client.get("/api/professor?name=Nobody").status_code == 404
    assert db.professors.count_documents({}) == 0


@pytest.mark.parametrize("change", [
    {"username": "me"}, {"username": "a b c"}, {"username": "x" * 21}, {"username": {"$ne": ""}}, {"username": None},
    {"password": "short"}, {"password": "x" * 129}, {"password": 12345678},
])
def test_bad_sign_ups_are_refused(browser, db, change):
    assert browser().post("/api/signup", json=LOGIN | change).status_code == 400
    assert db.users.count_documents({}) == 0


def test_a_username_can_only_be_taken_once(browser):
    browser().post("/api/signup", json=LOGIN)
    again = browser()
    assert again.post("/api/signup", json={"username": "STUDENT_1", "password": "another password"}).status_code == 409
    assert again.get("/api/state").status_code == 401


def test_wrong_passwords_are_limited(browser, db):
    client = browser()
    client.post("/api/signup", json=LOGIN)
    client = browser()
    wrong = LOGIN | {"password": "wrong password"}
    assert [client.post("/api/signin", json=wrong).status_code for _ in range(11)] == [401] * 10 + [429]
    assert client.post("/api/signin", json=LOGIN).status_code == 429
    db.attempts.update_one({}, {"$set": {"expires": accounts.now() - timedelta(seconds=1)}})
    assert client.post("/api/signin", json=LOGIN).status_code == 200
    assert db.attempts.count_documents({}) == 0


def test_unknown_user_gets_the_same_answer(browser):
    browser().post("/api/signup", json=LOGIN)
    wrong = browser().post("/api/signin", json=LOGIN | {"password": "wrong password"})
    unknown = browser().post("/api/signin", json=LOGIN | {"username": "nobody"})
    assert (wrong.status_code, wrong.json) == (unknown.status_code, unknown.json)


def test_sign_ins_expire(browser, db):
    client = browser()
    client.post("/api/signup", json=LOGIN)
    db.sessions.update_many({}, {"$set": {"expires": accounts.now() - timedelta(seconds=1)}})
    assert client.get("/api/state").status_code == 401


def test_cookie_is_secure_when_hosted(browser):
    hosted = browser().post("/api/signup", json=LOGIN, base_url="https://example.com").headers["Set-Cookie"]
    local = browser().post("/api/signin", json=LOGIN, base_url="http://127.0.0.1:5000").headers["Set-Cookie"]
    assert all(flag in hosted for flag in ("Secure", "HttpOnly", "SameSite=Lax"))
    assert "Secure" not in local and "HttpOnly" in local


# --- Four years ---------------------------------------------------------------

PROFILE = {"start": "202610", "campus": "PWL", "major": "Computer Science", "interests": [], "completed": ["CS 18000", "MA 16100"],
           "lowGrades": [], "daysOff": [], "earliest": 0, "latest": 1440}


@pytest.fixture
def student(browser, db):
    """Signed in, in spring of year 1, with spring 2026 classes for a few courses."""
    section = {"crn": "111", "type": "Lecture", "meetings": []}
    db.offerings.delete_many({})
    db.offerings.insert_many([{
        "_id": f"202620-{code[:2]}-{code[3:]}", "term": "202620", "code": code, "subject": code[:2], "subjectName": code[:2],
        "number": code[3:], "level": int(code[3]), "title": code, "description": "", "credits": 4,
        "classes": [{"campus": "PWL", "sections": [section]}],
    } for code in ("CS 18000", "CS 18200", "CS 24000", "CS 25100", "MA 16200")])
    web.db.offerings.create_index([("title", "text")])
    client = browser()
    client.post("/api/signup", json=LOGIN)
    assert client.put("/api/profile", json=PROFILE).status_code == 200
    return client


def suggested(client, n):
    return {c["code"] for c in client.get("/api/years").json["semesters"][n - 1]["suggested"] if c["code"]}


def test_four_years(student):
    years = student.get("/api/years").json
    assert [s["name"] for s in years["semesters"]][:2] == ["Fall 2025", "Spring 2026"]
    assert [s["next"] for s in years["semesters"]].index(True) == 1
    assert {c["code"] for c in years["semesters"][0]["done"]} == {"CS 18000", "MA 16100"}
    assert {"CS 18200", "CS 24000", "MA 16200"} <= suggested(student, 2)
    assert "CS 25100" in suggested(student, 3)


def test_each_semester_has_its_own_plan(student):
    student.post("/api/plan/202620-CS-24000")
    opened = student.put("/api/semester/202820").json  # spring of year 3
    assert opened["semester"]["estimate"] and opened["semester"]["source"] == "Spring 2026"
    assert opened["plan"]["courses"] == []
    plan = student.post("/api/plan/202820-CS-25100").json
    assert [c["id"] for c in plan["courses"]] == ["202820-CS-25100"]
    semesters = student.get("/api/years").json["semesters"]
    assert [[c["code"] for c in s["chosen"]] for s in semesters] == [[], ["CS 24000"], [], [], [], ["CS 25100"], [], []]
    assert "CS 25100" not in suggested(student, 3)
    planned = [g for g in plan["requirements"]["groups"] if g["status"] == "planned"]
    assert {c for g in planned for c in g["courses"]} == {"CS 24000", "CS 25100"}  # both semesters count
    plan = student.delete("/api/plan/202820-CS-25100").json
    assert plan["courses"] == []
    assert [c["code"] for c in student.put("/api/semester/202620").json["plan"]["courses"]] == ["CS 24000"]


def test_recommendations_follow_the_four_year_plan(student):
    first = student.get("/api/recommendations").json
    assert {c["code"] for c in first[:3]} == {"CS 18200", "CS 24000", "MA 16200"}
    assert "In your 4-year plan for this semester" in first[0]["reasons"]
    assert "CS 25100" not in {c["code"] for c in first}  # it builds on two of those
    student.put("/api/semester/202720")
    later = {c["code"] for c in student.get("/api/recommendations").json}
    assert not later & {"CS 18200", "CS 24000", "MA 16200"}  # the plan has those done by then


def test_another_years_sections_cannot_be_chosen_or_checked(student):
    student.put("/api/semester/202720")
    assert student.get("/api/sections/202720-CS-25100").json["estimate"]
    assert student.put("/api/choice/202720-CS-25100/111").status_code == 400
    assert student.post("/api/verify/202720-CS-25100").status_code == 400
    assert student.put("/api/choice/202620-CS-24000/111").status_code == 200


def test_plan_carries_over_when_a_term_is_published(student, db):
    student.put("/api/semester/202720")
    student.post("/api/plan/202720-CS-25100")
    new = db.offerings.find_one({"_id": "202620-CS-25100"}) | {"_id": "202720-CS-25100", "term": "202720", "title": "New"}
    db.offerings.insert_one(new)
    db.terms.insert_one({"_id": "202720", "name": "Spring 2027"})
    state = student.get("/api/state").json
    assert not state["semester"]["estimate"] and [c["title"] for c in state["plan"]["courses"]] == ["New"]


def test_a_season_with_no_classes_is_empty(student):
    opened = student.put("/api/semester/202710").json
    assert opened["semester"]["source"] is None and opened["plan"]["courses"] == []
    assert student.get("/api/search?q=CS").json == [] and student.get("/api/recommendations").json == []


def test_only_the_students_own_semesters_open(student):
    assert student.put("/api/semester/203520").status_code == 404
    assert student.put("/api/profile", json=PROFILE | {"start": "201010"}).status_code == 400


def test_changing_the_first_semester_keeps_the_plan(student):
    student.post("/api/plan/202620-CS-24000")
    state = student.put("/api/profile", json=PROFILE | {"start": "202510"}).json
    assert [c["code"] for c in state["plan"]["courses"]] == ["CS 24000"] and state["semester"]["year"] == 2


def test_other_majors_get_the_university_core(student):
    student.put("/api/profile", json=PROFILE | {"major": ""})
    years = student.get("/api/years").json
    assert not years["checked"] and "ENGL 10600" in suggested(student, 2)


def test_when_courses_were_taken(student):
    saved = student.put("/api/profile", json=PROFILE | {"start": "202510", "taken": {
        "CS 18000": "202520", "MA 16100": "credit", "CS 24000": "202510"}}).json["profile"]["taken"]
    assert saved == {"CS 18000": "202520", "MA 16100": "credit"}  # CS 24000 isn't completed
    years = student.get("/api/years").json
    assert [[c["code"] for c in s["done"]] for s in years["semesters"][:3]] == [[], ["CS 18000"], []]
    assert years["credit"] == ["MA 16100"] and not years["guessed"]
    saved = student.put("/api/profile", json=PROFILE | {"taken": {"CS 18000": "202620"}}).json["profile"]["taken"]
    assert saved == {}  # that semester isn't over


def test_auto_plot_can_be_turned_off(student, db):
    for code, title in (("SPAN 10100", "Spanish Level I"), ("SPAN 10200", "Spanish Level II")):
        db.offerings.insert_one(db.offerings.find_one({"_id": "202620-CS-18000"}) | {
            "_id": f"202620-{code}", "code": code, "subject": "SPAN", "number": code[5:], "title": title})
    web.tables.clear()
    done = PROFILE | {"completed": [*PROFILE["completed"], "ENGL 10600"]}
    student.put("/api/profile", json=done)
    first = student.get("/api/recommendations").json
    picks = [c for c in first if c["pick"]]
    assert [c["code"] for c in picks] == ["SPAN 10100"] and picks[0]["pick"]["name"] == "Language and culture"
    assert all(c["important"] for c in first[:first.index(picks[0])])  # right after the important ones
    assert "Take it before" in next(c for c in first if c["code"] == "CS 24000")["important"]
    student.put("/api/profile", json=done | {"auto": False})
    assert not any(c["pick"] for c in student.get("/api/recommendations").json)
    assert not any(c.get("pick") for s in student.get("/api/years").json["semesters"] for c in s["suggested"])


def test_later_picks_can_be_taken_sooner(student, db):
    """With no room for it this semester, the language is still flagged in the list."""
    for code, title in (("SPAN 10100", "Spanish Level I"), ("SPAN 10200", "Spanish Level II")):
        db.offerings.insert_one(db.offerings.find_one({"_id": "202620-CS-18000"}) | {
            "_id": f"202620-{code}", "code": code, "subject": "SPAN", "number": code[5:], "title": title})
    web.tables.clear()
    found = {c["code"]: c for c in student.get("/api/recommendations").json}  # English composition takes the last place
    assert found["SPAN 10100"]["pick"]["why"][-1] == "Planned for Fall 2026, but you could take it now"
    assert "SPAN 10200" not in found

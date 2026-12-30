"""Accounts, against a temporary database in the local Docker MongoDB (never the one in .env)."""
import io
import sys
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import openpyxl
import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError

sys.path.insert(0, str(Path(__file__).parents[1]))
import accounts
import app as web

LOGIN = {"username": "Student_1", "email": "Student_1@example.com", "password": "correct horse"}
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
    assert client.get("/api/state").json["email"] == "student_1@example.com"
    old = client.get_cookie("session").value
    client.post("/api/signout")
    assert client.get("/api/state").status_code == 401
    client.set_cookie("session", old)
    assert client.get("/api/state").status_code == 401  # a copied cookie stops working too
    assert client.post("/api/signin", json=LOGIN | {"email": " STUDENT_1@Example.com "}).status_code == 200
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
    two.post("/api/signup", json=LOGIN | {"username": "student_2", "email": "student_2@example.com"})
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
        {"code": "CS 24000", "title": "C", "latest": "Spring 2026", "terms": 1, "years": [2026]},
        {"code": "CS 18000", "title": "Programming", "latest": "Fall 2025", "terms": 2, "years": [2024, 2025]}]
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
    monkeypatch.setattr(web.ratings, "find", lambda name: {"count": 3} if name == "New Hire" else None)
    client = browser()
    client.post("/api/signup", json=LOGIN)
    assert client.get("/api/professor?name=Nobody").status_code == 404
    assert client.get("/api/professor?name=New Hire").json["rating"]["count"] == 3  # rated, but new to Purdue.io
    assert db.professors.count_documents({}) == 0


@pytest.mark.parametrize("change", [
    {"email": "me"}, {"email": "a b@example.com"}, {"email": "a@b"}, {"email": "a@example.com,b@example.com"}, {"email": "a@example.com\nBcc: b@example.com"},
    {"email": "x" * 250 + "@example.com"}, {"email": {"$ne": ""}}, {"email": None},
    {"username": "me"}, {"username": "x" * 21}, {"username": "a b c"}, {"username": "a@example.com"}, {"username": None}, {"username": ""},
    {"password": "short"}, {"password": "x" * 129}, {"password": 12345678},
])
def test_bad_sign_ups_are_refused(browser, db, change):
    assert browser().post("/api/signup", json=LOGIN | change).status_code == 400
    assert db.users.count_documents({}) == 0


def test_an_email_can_only_be_used_once(browser):
    browser().post("/api/signup", json=LOGIN)
    again = browser()
    assert again.post("/api/signup", json={"username": "another", "email": "STUDENT_1@example.com", "password": "another password"}).status_code == 409
    assert again.get("/api/state").status_code == 401


def test_usage_ids_are_random_and_stay(browser, db):
    client = browser()
    client.post("/api/signup", json=LOGIN)
    first = client.get("/api/state").json["visitor"]
    assert len(first) == 24 and first == client.get("/api/state").json["visitor"]
    assert first not in db.users.find_one({"username": "student_1"})["_id"]
    assert browser().get("/privacy").status_code == 200  # without an account


def test_usernames(browser, db):
    db.users.insert_one({"_id": "old_name", "password": "x"})  # from before emails
    client = browser()
    client.post("/api/signup", json=LOGIN)
    state = client.get("/api/state").json
    assert (state["username"], state["email"]) == ("student_1", "student_1@example.com")
    for name in ("STUDENT_1", "Old_Name"):
        answer = browser().post("/api/signup", json=LOGIN | {"username": name, "email": "new@example.com"})
        assert answer.status_code == 409 and "username is taken" in answer.json["error"]
    assert "email" in browser().post("/api/signup", json=LOGIN | {"username": "another"}).json["error"]
    again = browser()
    assert again.post("/api/signin", json={"email": " Student_1 ", "password": LOGIN["password"]}).status_code == 200
    assert again.get("/api/state").json["email"] == "student_1@example.com"
    # Wrong passwords count together, whichever name is used.
    wrong = lambda name: browser().post("/api/signin", json={"email": name, "password": "wrong password"}).status_code
    assert [wrong(name) for name in ("student_1", LOGIN["email"]) * 5] == [401] * 10
    assert wrong("student_1") == wrong(LOGIN["email"]) == 429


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
    unknown = browser().post("/api/signin", json=LOGIN | {"email": "nobody@example.com"})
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


@pytest.mark.parametrize("auto", [True, False])
def test_required_courses_are_marked(student, db, auto):
    poetry = db.offerings.find_one({"code": "MA 16200"}) | {"_id": "202620-ENGL-23700", "code": "ENGL 23700", "subject": "ENGL", "number": "23700"}
    db.offerings.insert_one(poetry)
    student.put("/api/profile", json=PROFILE | {"auto": auto, "completed": ["CS 18000", "HIST 10300"]})
    student.post("/api/plan/202620-CS-18200")
    student.post("/api/plan/202620-ENGL-23700")
    marks = {c["code"]: c["required"] for s in student.get("/api/years").json["semesters"]
             for kind in ("done", "chosen", "suggested") for c in s[kind] if c["code"]}
    assert marks["CS 18000"] and marks["CS 18200"] and marks["CS 24000"] and marks["CS 25200"]
    assert not marks["HIST 10300"] and not marks["ENGL 23700"] and not marks["ENGL 10600"]
    student.put("/api/profile", json=PROFILE | {"auto": auto, "major": "Nursing"})  # no course list, so nothing to go by
    assert not any(c.get("required") for s in student.get("/api/years").json["semesters"] for c in s["suggested"])


def leads_to(client):
    """{code: what it's needed for} for everything on the degree plan page."""
    years = client.get("/api/years").json
    return {c["code"]: set(c["before"]) for c in [*years["earlier"], *(c for s in years["semesters"] for kind in ("done", "chosen", "suggested") for c in s[kind] if c["code"])]}


@pytest.mark.parametrize("auto", [True, False])
def test_prerequisites_are_linked_however_a_course_got_there(student, auto):
    student.put("/api/profile", json=PROFILE | {"auto": auto})
    links = leads_to(student)
    assert {"CS 18200", "CS 24000"} <= links["CS 18000"]  # completed
    assert "CS 25100" in links["CS 18200"]  # suggested
    student.post("/api/plan/202620-CS-18200")
    assert "CS 25100" in leads_to(student)["CS 18200"]  # added to a schedule
    student.post("/api/plan/202820-CS-25100")
    links = leads_to(student)
    assert "CS 25100" in links["CS 18200"] and "CS 18200" in links["CS 18000"]  # both added
    student.put("/api/profile", json=PROFILE | {"auto": auto, "taken": {"CS 18000": "credit"}})
    assert "CS 18200" in leads_to(student)["CS 18000"]  # AP or transfer


def test_links_use_prerequisites_checked_with_purdue(student, db):
    row = {"join": "", "open": "", "code": "MA 16200", "test": None, "grade": "C", "close": ""}
    db.offerings.update_one({"code": "CS 24000"}, {"$set": {"checked": {"prerequisites": [row]}}})
    web.tables.clear()
    assert "CS 24000" in leads_to(student)["MA 16200"]


def test_a_finished_course_did_not_wait_for_a_later_one(student):
    student.put("/api/profile", json=PROFILE | {"completed": ["CS 18200", "MA 16100"]})
    links = leads_to(student)
    assert "CS 18200" not in links["CS 18000"]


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
    assert "In your degree plan for this semester" in first[0]["reasons"]
    assert "CS 25100" not in {c["code"] for c in first}  # it builds on two of those
    student.put("/api/semester/202720")
    later = {c["code"] for c in student.get("/api/recommendations").json}
    assert not later & {"CS 18200", "CS 24000", "MA 16200"}  # the plan has those done by then


def crns(plan):
    return {c["code"]: [(s["crn"], s["locked"]) for s in c["sections"]] for c in plan["courses"]}


def two_lectures(db, code="CS 25100", people=()):
    """A second lecture, 222, at another time. Lectures are taught by `people`, in order."""
    people = [*people, None, None]
    meeting = lambda day, name: {"days": [day], "start": 600, "end": 650, "from": None, "to": None, "room": "", "instructors": [name] if name else []}
    db.offerings.update_one({"code": code}, {"$set": {"classes.0.sections": [
        {"crn": "111", "type": "Lecture", "meetings": [meeting(0, people[0])]}, {"crn": "222", "type": "Lecture", "meetings": [meeting(1, people[1])]}]}})


def test_sections_can_be_chosen_before_a_term_is_published(student, db):
    two_lectures(db)
    student.put("/api/semester/202720")
    plan = student.put("/api/choice/202720-CS-25100/222").json
    assert crns(plan) == {"CS 25100": [("222", True)]}
    new = db.offerings.find_one({"_id": "202620-CS-25100"}) | {"_id": "202720-CS-25100", "term": "202720"}
    db.offerings.insert_one(new)
    db.terms.insert_one({"_id": "202720", "name": "Spring 2027"})
    # The same CRN could now be anything, so the old choice doesn't count.
    assert crns(student.get("/api/state").json["plan"]) == {"CS 25100": [("111", False)]}


def test_undoing_and_removing_a_choice(student, db):
    two_lectures(db)
    for course in ("202620-CS-25100", "202820-CS-25100"):
        student.put(f"/api/semester/{course[:6]}")
        student.put(f"/api/choice/{course}/222")
        assert crns(student.delete(f"/api/choice/{course}/222").json) == {"CS 25100": [("111", False)]}
        student.put(f"/api/choice/{course}/222")
        student.delete(f"/api/plan/{course}")
        assert crns(student.post(f"/api/plan/{course}").json) == {"CS 25100": [("111", False)]}


def test_choosing_a_section_leaves_other_courses_alone(student, db):
    at = lambda crn, day: {"crn": crn, "type": "Lecture", "meetings": [
        {"days": [day], "start": 600, "end": 650, "from": None, "to": None, "room": "", "instructors": []}]}
    for code, days in (("CS 18200", (0, 1, 2)), ("CS 24000", (0, 1, 2)), ("CS 25100", (0, 1, 2, 3))):
        db.offerings.update_one({"code": code}, {"$set": {"classes.0.sections": [at(f"{code[3:]}{d}", d) for d in days]}})
        student.post(f"/api/plan/202620-{code[:2]}-{code[3:]}")
    before = crns(student.get("/api/state").json["plan"])
    free = {"0", "1", "2", "3"} - {s[0][0][-1] for s in before.values()}
    assert free == {"3"}
    after = crns(student.put("/api/choice/202620-CS-25100/251003").json)
    assert after == before | {"CS 25100": [("251003", True)]}
    # Taking someone else's time moves only them.
    after = crns(student.put(f"/api/choice/202620-CS-25100/{before['CS 25100'][0][0]}").json)
    assert after == before | {"CS 25100": [(before["CS 25100"][0][0], True)]}


def lectures(db, code, *days, people=()):
    """Replace a course's sections: one lecture on each of these days, all at 10. CRNs are the number and the day."""
    people = [*people, *[None] * len(days)]
    db.offerings.update_one({"code": code}, {"$set": {"classes.0.sections": [
        {"crn": f"{code[3:]}{d}", "type": "Lecture", "meetings": [{"days": [d], "start": 600, "end": 650, "from": None, "to": None, "room": "",
                                                                    "instructors": [people[i]] if people[i] else []}]} for i, d in enumerate(days)]}})


def test_building_a_week_around_a_section(student, db):
    lectures(db, "CS 25100", 0, 1, people=["Ada Example", "Bo Sample"])
    lectures(db, "CS 18200", 0, 1, 2)
    lectures(db, "CS 24000", 3)
    ids = {c: f"202620-{c.replace(' ', '-')}" for c in ("CS 25100", "CS 18200", "CS 24000")}
    student.put(f"/api/choice/{ids['CS 25100']}/251000")
    student.put(f"/api/choice/{ids['CS 18200']}/182001")
    student.post(f"/api/plan/{ids['CS 24000']}")
    student.put("/api/semester/202820")  # works whichever semester is open
    options = lambda name="": {o["crn"]: o for o in student.get(f"/api/around/{ids['CS 25100']}?name={name}").json["options"]}
    assert set(options("Bo Sample")) == {"251001"} and set(options("Someone Else")) == {"251000", "251001"}
    # 182001 was chosen, but it's in the way.
    assert (options()["251001"]["moves"], options()["251001"]["released"]) == (["CS 18200"], 1)
    assert (options()["251000"]["moves"], options()["251000"]["released"], options()["251000"]["chosen"]) == ([], 0, True)
    assert student.post(f"/api/around/{ids['CS 25100']}/251001").json["moves"] == ["CS 18200"]
    plan = crns(student.put("/api/semester/202620").json["plan"])
    assert plan["CS 25100"] == [("251001", True)] and plan["CS 24000"] == [("240003", False)]
    assert plan["CS 18200"][0][0] in ("182000", "182002") and not plan["CS 18200"][0][1]


def test_a_week_that_cannot_be_built_changes_nothing(student, db):
    lectures(db, "CS 25100", 0, 1)
    lectures(db, "CS 24000", 1)
    student.post("/api/plan/202620-CS-25100")
    student.post("/api/plan/202620-CS-24000")
    before = crns(student.get("/api/state").json["plan"])
    option = student.get("/api/around/202620-CS-25100").json["options"][1]
    assert option["works"] is False and "CS 24000" in option["why"]
    answer = student.post("/api/around/202620-CS-25100/251001")
    assert answer.status_code == 409 and "CS 24000" in answer.json["error"]
    assert crns(student.get("/api/state").json["plan"]) == before
    assert student.get("/api/around/202620-CS-18200").status_code == 404  # not in the plan
    assert student.post("/api/around/202620-CS-25100/999").status_code == 404


def test_searching_for_a_teacher(student, browser, monkeypatch):
    asked = []
    names = ["Rosmith Vale", "Ada B. Smith", "Bo Smithson-Lee", "Ada B. Smith", "Lee O'Smith"]
    monkeypatch.setattr(web.purdue, "get", lambda path, **options: asked.append(options["filter"]) or [{"Name": n} for n in names])
    assert student.get("/api/teachers?q= SMITH ").json == ["Ada B. Smith", "Bo Smithson-Lee", "Lee O'Smith", "Rosmith Vale"]
    student.get("/api/teachers?q=ada o'smith")
    assert asked == ["contains(tolower(Name),'smith')", "contains(tolower(Name),'ada') and contains(tolower(Name),'o''smith')"]
    assert student.get("/api/teachers?q=a").json == student.get("/api/teachers").json == [] and len(asked) == 2
    assert browser().get("/api/teachers?q=smith").status_code == 401


def test_saved_professors_come_with_the_page(student, db, monkeypatch):
    calls = []
    monkeypatch.setattr(web.purdue, "instructors_for", lambda *a: calls.append(a) or [{"term": "Fall 2025", "instructors": ["Ada Example", "Bo Sample"]}])
    monkeypatch.setattr(web.purdue, "taught_by", lambda name: calls.append(name) or ([{"code": "CS 25100", "title": "T", "latest": "Fall 2025", "terms": 1, "years": [2025]}], 1))
    monkeypatch.setattr(web.ratings, "find", lambda name: calls.append(name) or {"rating": len(calls)})
    student.put("/api/profile", json=PROFILE | {"auto": False})
    student.post("/api/plan/202620-CS-25100")
    page = lambda: student.get("/api/professors").json["saved"]
    assert page() == {"history": {}, "people": {}, "oldPeople": [], "oldHistory": []}
    student.get("/api/instructors/CS/25100")
    first = student.get("/api/professor?name=Ada Example").json
    asked = len(calls)
    saved = page()
    assert saved["people"] == {"Ada Example": first} and saved["history"]["CS 25100"][0]["term"] == "Fall 2025"
    assert not saved["oldPeople"] and len(calls) == asked  # the page itself never asks anyone
    # Old answers are still shown, and marked so the page can ask for new ones.
    for c in (db.professors, db.ratings, db.instructors):
        c.update_many({}, {"$set": {"fetchedAt": datetime.now(timezone.utc) - timedelta(days=90)}})
    saved = page()
    assert saved["people"] == {"Ada Example": first} and saved["oldPeople"] == ["Ada Example"] and saved["oldHistory"] == ["CS 25100"]
    assert student.get("/api/professor?name=Ada Example").json == first and len(calls) == asked
    def down(name):
        raise web.ratings.Unavailable
    monkeypatch.setattr(web.ratings, "find", down)
    assert student.get("/api/professor?name=Ada Example&fresh=1").json["rating"] == first["rating"]  # better than nothing
    monkeypatch.setattr(web.ratings, "find", lambda name: {"rating": 99})
    assert student.get("/api/professor?name=Ada Example&fresh=1").json["rating"] == {"rating": 99}
    assert page()["oldPeople"] == []


def test_auto_plot_fills_the_professors_page(student):
    student.put("/api/profile", json=PROFILE | {"auto": True})
    found = by_code(student)
    assert found["CS 18200"]["suggested"] and found["CS 18200"]["term"] == "202620"
    assert student.put(f"/api/professors/{found['CS 18200']['id']}", json={"name": "Cy Test"}).status_code == 200
    student.post(f"/api/plan/{found['CS 18200']['id']}")
    now = by_code(student)["CS 18200"]
    assert not now.get("suggested") and now["said"] == "Cy Test"  # scheduling it keeps the professor
    student.put("/api/profile", json=PROFILE | {"auto": False})
    assert set(by_code(student)) == {"CS 18200"}


def test_auto_plot_is_outlined_in_the_week(student, db):
    student.put("/api/profile", json=PROFILE | {"auto": True})
    before = student.get("/api/state").json
    found = student.get("/api/outline").json
    assert found["term"] == "202620" and "CS 18200" in {c["code"] for c in found["courses"]}
    assert student.get("/api/state").json == before  # looking changes nothing
    drawn = {c["code"]: [s["crn"] for s in c["sections"]] for c in found["courses"]}
    ideas = {c["code"]: c["id"] for c in found["courses"]}
    # Adding one keeps the section it was outlined in, and it's no longer an outline.
    plan = student.post(f"/api/plan/{ideas['CS 18200']}", json={"placed": drawn["CS 18200"]}).json
    assert [crn for crn, _ in crns(plan)["CS 18200"]] == drawn["CS 18200"]
    assert "CS 18200" not in {c["code"] for c in student.get("/api/outline").json["courses"]}
    assert student.post(f"/api/plan/{ideas['CS 18200']}", json={"placed": "x"}).status_code == 400
    student.put("/api/profile", json=PROFILE | {"auto": False})
    assert student.get("/api/outline").json == {"term": "202620", "courses": [], "left": [], "removed": []}


def test_outlines_fit_around_the_plan(student, db):
    student.put("/api/profile", json=PROFILE | {"auto": True})
    lectures(db, "CS 18200", 0, 1)
    lectures(db, "CS 25100", 0)
    student.post("/api/plan/202620-CS-25100")
    student.put("/api/choice/202620-CS-25100/251000")
    mine = {c["code"]: c for c in student.get("/api/outline").json["courses"]}
    assert [s["crn"] for s in mine["CS 18200"]["sections"]] == ["182001"]  # the free time, not the taken one
    lectures(db, "CS 18200", 0)
    found = student.get("/api/outline").json
    assert "CS 18200" not in {c["code"] for c in found["courses"]} and {"code": "CS 18200", "offered": True} in found["left"]


def test_exporting_semesters(student, db):
    student.put("/api/profile", json=PROFILE | {"auto": True})
    student.post("/api/plan/202620-CS-25100")
    before = student.get("/api/state").json
    mine, outlined = before["plan"], student.get("/api/outline").json
    terms = [t["code"] for t in before["semester"]["terms"]]
    found = student.get(f"/api/export?terms={','.join(terms)}").json
    assert sorted(found) == sorted(terms)
    assert found["202620"]["courses"] == mine["courses"] and found["202620"]["suggested"] == outlined["courses"]
    assert not found["202620"]["estimate"] and found[terms[-1]]["estimate"]
    assert list(student.get("/api/export?terms=202620").json) == ["202620"]
    assert student.get("/api/state").json == before  # the open semester and the plan stay as they were
    for bad in ("", "?terms=", "?terms=202620,209910", "?terms=x"):
        assert student.get(f"/api/export{bad}").status_code == 400
    student.put("/api/profile", json=PROFILE | {"auto": False})
    assert student.get("/api/export?terms=202620").json["202620"]["suggested"] == []


def test_exporting_an_excel_file(student, db):
    two_lectures(db, people=["Ada Example"])
    student.put("/api/profile", json=PROFILE | {"auto": True, "taken": {"CS 18000": "202610", "MA 16100": "credit"},
                                                "otherCredits": [{"code": "HIST 1XXXX", "title": "=1+1", "credits": 3}]})
    student.post("/api/plan/202620-CS-25100")
    before = student.get("/api/state").json
    planned = {s["term"]: s for s in student.get("/api/years").json["semesters"]}

    def sheets(asked):
        answer = student.get(f"/api/export.xlsx?{asked}")
        assert answer.status_code == 200 and "spreadsheetml" in answer.content_type
        return openpyxl.load_workbook(io.BytesIO(answer.data), data_only=True)

    def rows(sheet, top):
        heads, *found = [[c.value for c in row] for row in sheet.iter_rows(min_row=top)]
        return [dict(zip(heads, row)) for row in found]

    whole = sheets(f"terms={','.join(planned)}&ideas=1&weeks=1&earlier=1")
    assert whole.sheetnames[:3] == ["Overview", "Courses", "Class times"] and planned["202620"]["name"] in whole.sheetnames
    overview = {r["Semester"]: r for r in rows(whole["Overview"], 5)}
    courses = rows(whole["Courses"], 3)
    for s in planned.values():
        assert overview[s["name"]]["Total credits"] == s["credits"]
        assert sum(r["Semester"] == s["name"] for r in courses) == overview[s["name"]]["Courses"]
    assert overview["Total"]["Total credits"] == sum(r["Credits"] for r in courses if r["Credits"] != "Varies")
    assert any(r["Title"] == "=1+1" for r in courses) and "1+1" not in sheet_xml(student)  # kept as text, never a formula
    times = [r for r in rows(whole["Class times"], 3) if r["Course"] == "CS 25100"]
    section = student.get("/api/state").json["plan"]["courses"][0]["sections"][0]
    assert times[0]["CRN"] == str(section["crn"]) and times[0]["Start"].hour * 60 + times[0]["Start"].minute == section["meetings"][0]["start"]
    bare = sheets("terms=202620")
    assert bare.sheetnames == ["Overview", "Courses"] and {r["Status"] for r in rows(bare["Courses"], 3)} == {"In your plan"}
    assert student.get("/api/state").json == before
    for bad in ("", "?terms=", "?terms=209910&earlier=1"):
        assert student.get(f"/api/export.xlsx{bad}").status_code == 400


def sheet_xml(client):
    with zipfile.ZipFile(io.BytesIO(client.get("/api/export.xlsx?earlier=1").data)) as z:
        return "".join(z.read(n).decode() for n in z.namelist() if n.startswith("xl/worksheets/sheet"))


def test_an_outline_can_be_removed_and_put_back(student, db):
    student.put("/api/profile", json=PROFILE | {"auto": True})
    lectures(db, "CS 18200", 0)
    lectures(db, "CS 24000", 0)  # the same time, so only one can be outlined
    codes = lambda found: {c["code"] for c in found["courses"]}
    ids = {"CS 18200": "202620-CS-18200", "CS 24000": "202620-CS-24000"}
    first = student.get("/api/outline").json
    (shown,), (other,) = codes(first) & set(ids), set(ids) - codes(first)
    put = lambda course, value: student.put(f"/api/outline/{course}", json={"shown": value})
    now = put(ids[shown], False).json
    assert shown not in codes(now) and other in codes(now)  # the time it left goes to the other one
    assert now["removed"] == [{"id": ids[shown], "code": shown}]
    assert student.get("/api/outline").json == now and shown in suggested(student, 2)  # kept, and still in the degree plan
    assert codes(put(ids[shown], True).json) == codes(first)
    put(ids[shown], False)
    student.post(f"/api/plan/{ids[shown]}")
    student.delete(f"/api/plan/{ids[shown]}")
    assert student.get("/api/outline").json["removed"] == []  # adding it counts as wanting it again
    assert put("202620-CS-99900", False).status_code == 404 and put(ids[shown], "no").status_code == 400


def by_code(client):
    return {c["code"]: c | {"term": s["term"]} for s in client.get("/api/professors").json["semesters"] for c in s["courses"]}


def test_professors_are_listed_by_semester(student, db):
    two_lectures(db, people=["Ada Example"])
    student.post("/api/plan/202620-CS-25100")
    student.post("/api/plan/202820-CS-24000")
    student.put("/api/profile", json=PROFILE | {"auto": False, "taken": {"CS 18000": "202610", "MA 16100": "credit"}})
    found = by_code(student)
    assert {code: c["term"] for code, c in found.items()} == {"CS 18000": "202610", "CS 25100": "202620", "CS 24000": "202820"}
    assert found["CS 25100"]["listed"] == [{"name": "Ada Example", "types": ["Lecture"]}]
    assert student.get("/api/state").json["semester"]["term"] == "202620"  # looking changes nothing


def test_setting_a_professor(student, db):
    two_lectures(db, people=["Ada Example", "Bo Sample"])
    student.post("/api/plan/202620-CS-25100")
    student.put("/api/profile", json=PROFILE | {"taken": {"CS 18000": "202610"}})
    put = lambda key, name: student.put(f"/api/professors/{key}", json={"name": name})
    assert put("202610-CS 18000", " Cy   Test ").status_code == 200
    answer = put("202620-CS-25100", "Bo Sample").json
    assert answer["moved"] == "Lecture" and crns(answer["plan"]) == {"CS 25100": [("222", True)]}
    found = by_code(student)
    assert (found["CS 18000"]["said"], found["CS 25100"]["said"]) == ("Cy Test", "Bo Sample")
    put("202610-CS 18000", "")
    assert by_code(student)["CS 18000"]["said"] is None
    assert put("202620-CS-99900", "Cy Test").status_code == 404
    for bad in ("$where", "<b>", "x" * 81, 5, None):
        assert put("202620-CS-25100", bad).status_code == 400


def test_swapping_a_course(student):
    student.put("/api/profile", json=PROFILE | {"auto": False})
    student.post("/api/plan/202620-CS-24000")
    student.put("/api/professors/202620-CS-24000", json={"name": "Cy Test"})
    student.put("/api/semester/202820")  # swapping works from any semester
    found = student.get("/api/swap/202620-CS-24000?q=CS").json["courses"]
    assert [c["code"] for c in found] == ["CS 18200", "CS 25100"]  # not itself, or one that's finished
    assert student.post("/api/swap/202620-CS-24000/202820-CS-25100").status_code == 404
    assert student.post("/api/swap/202620-CS-24000/202620-CS-25100").status_code == 200
    found = by_code(student)
    assert "CS 24000" not in found and found["CS 25100"]["said"] is None
    assert student.post("/api/swap/202620-CS-24000/202620-CS-18200").status_code == 404
    student.post("/api/plan/202620-CS-24000")
    assert by_code(student)["CS 24000"]["said"] is None


def test_alternatives_meet_the_same_requirement(student, db):
    math = db.offerings.find_one({"code": "MA 16200"})
    db.offerings.insert_one(math | {"_id": "202620-MA-16600", "code": "MA 16600", "number": "16600"})
    student.post("/api/plan/202620-MA-16600")
    answer = student.get("/api/swap/202620-MA-16600").json
    assert [c["code"] for c in answer["courses"]] == ["MA 16200"] and answer["needs"]


def test_another_years_sections_cannot_be_checked(student):
    student.put("/api/semester/202720")
    assert student.get("/api/sections/202720-CS-25100").json["estimate"]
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


def test_goals_and_dates_shape_the_plan(student):
    names = lambda: [s["name"] for s in student.get("/api/years").json["semesters"]]
    state = student.put("/api/profile", json=PROFILE | {"start": "202620", "graduate": "202920"}).json
    assert state["profile"]["graduate"] == "202920" and state["goals"]["catalog"] == "2025-2026"
    assert names() == ["Spring 2026", "Fall 2026", "Spring 2027", "Fall 2027", "Spring 2028", "Fall 2028", "Spring 2029"]
    student.put("/api/profile", json=PROFILE | {"start": "202620", "graduate": "202730", "summersOff": False})
    assert names() == ["Spring 2026", "Summer 2026", "Fall 2026", "Spring 2027", "Summer 2027"]
    state = student.put("/api/profile", json=PROFILE | {"start": "202620", "graduate": "202730"}).json
    assert state["profile"]["graduate"] is None  # a summer graduation needs summers


def test_every_start_offered_works(student):
    for start in student.get("/api/state").json["goals"]["starts"]:
        assert student.put("/api/profile", json=PROFILE | {"start": start["code"], "auto": False}).status_code == 200
        years = student.get("/api/years").json
        assert years["semesters"][0]["term"] == start["code"] and any(not s["past"] for s in years["semesters"])


def test_a_credit_limit_is_kept_and_checked(student):
    for wrong in (5, 19, "many"):
        assert student.put("/api/profile", json=PROFILE | {"maxCredits": wrong}).status_code == 400
    student.put("/api/profile", json=PROFILE | {"maxCredits": 9})
    years = student.get("/api/years").json
    assert all(s["credits"] <= 9 for s in years["semesters"] if not s["past"])
    assert years["outcome"]["finish"] is None and years["outcome"]["missing"] > 0


def test_a_summer_with_a_course_stays_when_summers_are_off(student, db):
    db.offerings.insert_one(db.offerings.find_one({"_id": "202620-CS-24000"}) | {"_id": "202630-CS-24000", "term": "202630"})
    db.terms.insert_one({"_id": "202630", "name": "Summer 2026"})
    student.put("/api/profile", json=PROFILE | {"summersOff": False})
    assert student.put("/api/semester/202630").json["semester"]["name"] == "Summer 2026"
    student.post("/api/plan/202630-CS-24000")
    student.put("/api/profile", json=PROFILE)
    semesters = student.get("/api/years").json["semesters"]
    assert [s["name"] for s in semesters if s["name"].startswith("Summer")] == ["Summer 2026"]


def test_courses_outside_the_dates_are_kept_and_named(student):
    student.post("/api/plan/202820-CS-25100")
    student.put("/api/profile", json=PROFILE | {"graduate": "202720"})
    assert student.get("/api/years").json["outside"] == ["CS 25100"]
    student.put("/api/profile", json=PROFILE)
    assert student.get("/api/years").json["outside"] == []


def test_courses_outside_the_dates_are_named_by_code(student, db):
    """Real ids are random, so the code can't be read from them."""
    db.offerings.insert_one(db.offerings.find_one({"_id": "202620-CS-24000"}) | {"_id": "202620-ab12-cd34"})
    student.post("/api/plan/202820-ab12-cd34")
    student.put("/api/profile", json=PROFILE | {"graduate": "202720"})
    assert student.get("/api/years").json["outside"] == ["CS 24000"]


def test_transcript_credits_count(student, db):
    pasted = {"text": "GEOL\t10300\tMade Up Rocks\tTR\t4.000\t0.00\nART\t1XXXX\tMade Up Art\tTR\t6.000\t0.00"}
    found = student.post("/api/transcript", json=pasted).json
    assert student.get("/api/state").json["profile"]["otherCredits"] == []  # only a preview
    limited = PROFILE | {"maxCredits": 12}
    student.put("/api/profile", json=limited)
    before = student.get("/api/years").json["outcome"]["missing"]
    saved = student.put("/api/profile", json=limited | {"completed": [*PROFILE["completed"], "GEOL 10300"],
        "hours": {"GEOL 10300": 4, "ZZ 10000": 3}, "otherCredits": found["other"], "taken": {"GEOL 10300": "credit"}}).json["profile"]
    assert saved["hours"] == {"GEOL 10300": 4} and saved["otherCredits"] == found["other"]
    years = student.get("/api/years").json
    assert years["credit"] == ["GEOL 10300"] and before - years["outcome"]["missing"] == 10
    for wrong in ({"code": "<b>", "title": "", "credits": 3}, {"code": "ART 1XXXX", "title": "", "credits": 500}, "x"):
        assert student.put("/api/profile", json=PROFILE | {"otherCredits": [wrong]}).status_code == 400


def test_transcript_pdf(student, browser):
    from test_transcript import PRINTED
    send = lambda who, data: who.post("/api/transcript", data=data, content_type="application/pdf")
    assert [c["code"] for c in send(student, PRINTED).json["courses"]] == ["LATN 10100", "GEOL 10300", "DANC 10100"]
    assert send(student, b"not a pdf").status_code == 400 and "isn't a PDF" in send(student, b"not a pdf").json["error"]
    assert "too big" in send(student, b"%PDF-" + b"0" * 4_000_000).json["error"]
    assert send(browser(), PRINTED).status_code == 401


# --- Email and forgotten passwords --------------------------------------------

@pytest.fixture
def mail(monkeypatch):
    """What a mail server would have received."""
    sent = []

    class Server:
        def __init__(self, host, port, timeout, context): assert timeout and context.check_hostname
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def login(self, user, password): assert (user, password) == ("site@example.com", "apppassword")
        def send_message(self, message, to_addrs): sent.append((to_addrs, message))

    for name in ("SITE_URL", "VERCEL_PROJECT_PRODUCTION_URL", "MAIL_HOST", "MAIL_PORT", "MAIL_FROM"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MAIL_USER", "site@example.com")
    monkeypatch.setenv("MAIL_PASSWORD", "app password")
    monkeypatch.setattr(web.mailer.smtplib, "SMTP_SSL", Server)
    return sent


def link(message):
    return next(line for line in message.get_content().splitlines() if "#reset=" in line)


def test_forgotten_password(browser, db, mail):
    old = browser()
    old.post("/api/signup", json=LOGIN)
    client = browser()
    assert client.post("/api/forgot", json={"email": "STUDENT_1@example.com"}).status_code == 200
    (to, message), = mail
    assert to == ["student_1@example.com"] and link(message).startswith("http://localhost/#reset=")
    token = link(message).split("=")[1]
    assert token not in str(list(db.resets.find()))
    assert client.post("/api/reset", json={"token": token, "password": "short"}).status_code == 400
    assert client.post("/api/reset", json={"token": token, "password": "a new password"}).status_code == 200
    assert client.get("/api/state").json["email"] == "student_1@example.com"
    assert old.get("/api/state").status_code == 401  # everyone else is signed out
    assert browser().post("/api/signin", json=LOGIN).status_code == 401
    assert browser().post("/api/signin", json=LOGIN | {"password": "a new password"}).status_code == 200
    assert browser().post("/api/reset", json={"token": token, "password": "yet another one"}).status_code == 400


def test_reset_links_expire(browser, db, mail):
    browser().post("/api/signup", json=LOGIN)
    browser().post("/api/forgot", json={"email": LOGIN["email"]})
    db.resets.update_many({}, {"$set": {"expires": accounts.now() - timedelta(seconds=1)}})
    token = link(mail[0][1]).split("=")[1]
    assert browser().post("/api/reset", json={"token": token, "password": "a new password"}).status_code == 400


def test_resets_do_not_tell_who_has_an_account(browser, mail):
    browser().post("/api/signup", json=LOGIN)
    known = browser().post("/api/forgot", json={"email": LOGIN["email"]})
    unknown = browser().post("/api/forgot", json={"email": "nobody@example.com"})
    assert (known.status_code, known.json) == (unknown.status_code, unknown.json) and len(mail) == 1


def test_reset_emails_are_limited(browser, mail, monkeypatch):
    browser().post("/api/signup", json=LOGIN)
    for _ in range(5):
        assert browser().post("/api/forgot", json={"email": LOGIN["email"]}).status_code == 200
    assert len(mail) == accounts.MAX_RESETS


def test_links_never_use_a_faked_host(browser, mail, monkeypatch):
    browser().post("/api/signup", json=LOGIN)
    fake = {"json": {"email": LOGIN["email"]}, "base_url": "https://evil.example"}
    assert browser().post("/api/forgot", **fake).status_code == 503 and not mail
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "site.example")
    browser().post("/api/forgot", **fake)
    assert link(mail[0][1]).startswith("https://site.example/#reset=")


def test_mail_problems_are_explained(browser, mail, monkeypatch):
    browser().post("/api/signup", json=LOGIN)
    def broken(*a, **k): raise OSError
    monkeypatch.setattr(web.mailer.smtplib, "SMTP_SSL", broken)
    assert browser().post("/api/forgot", json={"email": LOGIN["email"]}).status_code == 502
    monkeypatch.delenv("MAIL_PASSWORD")
    answer = browser().post("/api/forgot", json={"email": LOGIN["email"]})
    assert answer.status_code == 503 and "can't send email yet" in answer.json["error"]


def test_gmail_app_passwords_work_with_spaces(mail, monkeypatch):
    monkeypatch.setenv("MAIL_PASSWORD", "app pass word")
    seen = []
    monkeypatch.setattr(web.mailer.smtplib.SMTP_SSL, "login", lambda self, user, password: seen.append(password))
    web.mailer.send("student@example.com", "Hi", "Text")
    assert seen == ["apppassword"] and mail[0][1]["Date"] and mail[0][1]["Message-ID"]


def test_other_mail_servers_are_checked_before_the_password_is_sent(monkeypatch):
    steps = []

    class Server:
        def __init__(self, host, port, timeout): steps.append((host, port))
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def starttls(self, context): steps.append(("tls", context.check_hostname))
        def login(self, user, password):
            steps.append(password)
            raise web.mailer.smtplib.SMTPAuthenticationError(535, b"no")

    for name, value in {"MAIL_USER": "a@example.com", "MAIL_PASSWORD": "my secret", "MAIL_HOST": "smtp.example.com", "MAIL_PORT": "587"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(web.mailer.smtplib, "SMTP", Server)
    with pytest.raises(web.mailer.NotSent, match="refused MAIL_USER") as e:
        web.mailer.send("student@example.com", "Hi", "Text")
    assert steps == [("smtp.example.com", 587), ("tls", True), "my secret"] and "my secret" not in str(e.value)


def test_older_accounts_keep_their_username_and_can_add_an_email(browser, db, mail):
    db.users.insert_one({"_id": "old_name", "password": accounts.generate_password_hash("correct horse")})
    db.users.insert_one({"_id": "other_old", "password": "x"})  # two without an email don't clash
    db.profiles.insert_one({"_id": "old_name", "major": "Physics"})
    client = browser()
    assert client.post("/api/signin", json={"email": "Old_Name", "password": "correct horse"}).status_code == 200
    state = client.get("/api/state").json
    assert state["username"] == "old_name" and state["email"] is None
    new = {"email": "Old@example.com", "password": "correct horse"}
    assert client.put("/api/email", json=new | {"password": "wrong password"}).status_code == 403
    assert client.put("/api/email", json=new).json == {"email": "old@example.com"}
    again = browser()
    assert again.post("/api/signin", json=new).status_code == 200
    assert again.get("/api/state").json["profile"]["major"] == "Physics"
    assert browser().post("/api/signin", json=new | {"email": "old_name"}).status_code == 200


def test_changing_email(browser, db, mail):
    one, two = browser(), browser()
    one.post("/api/signup", json=LOGIN)
    two.post("/api/signup", json=LOGIN | {"username": "two", "email": "two@example.com"})
    assert two.put("/api/email", json=LOGIN).status_code == 409
    two.post("/api/forgot", json={"email": "two@example.com"})
    assert two.put("/api/email", json=LOGIN | {"email": "new@example.com"}).status_code == 200
    assert db.resets.count_documents({}) == 0  # a link sent to the old address is dead
    assert browser().post("/api/signin", json=LOGIN | {"email": "two@example.com"}).status_code == 401

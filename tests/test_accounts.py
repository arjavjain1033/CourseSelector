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

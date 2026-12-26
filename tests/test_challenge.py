"""Scores, challenges and versions of a semester. The routes use the temporary database of the account tests."""
import pytest

import challenge
import rewards
from test_accounts import PROFILE, browser, db, mongo, student  # noqa: F401  (fixtures)

PREFS = {"campus": "PWL", "daysOff": [], "earliest": 0, "latest": 1440}
GOALS = {"fast": False, "summersOff": False, "maxCredits": None}
TERM = "202620"


def section(crn, days, start, end, type="Lecture"):
    return {"crn": crn, "type": type, "meetings": [{"days": days, "start": start, "end": end, "from": "2026-01-12", "to": "2026-05-02", "room": "", "instructors": []}]}


def course(code, *sections, credits=4):
    return {"_id": f"{TERM}-{code.replace(' ', '-')}", "term": TERM, "code": code, "credits": credits,
            "classes": [{"campus": "PWL", "sections": list(sections)}]}


def test_scores():
    good = [section("1", [0, 2], 600, 650), section("2", [0, 2], 660, 710), section("3", [1], 600, 710)]
    assert challenge.score(good) == 100
    gappy = [section("1", [0, 2], 450, 500), section("2", [0, 2], 1080, 1130), section("3", [1, 3, 4], 450, 500)]
    assert challenge.score(gappy) < 40
    for week in (good, gappy):
        assert all(0 <= p["points"] <= p["of"] for p in challenge.parts(week)) and sum(p["of"] for p in challenge.parts(week)) == 100
    exam = section("4", [4], 1200, 1320)
    exam["meetings"][0]["to"] = exam["meetings"][0]["from"]
    assert challenge.score([*good, exam]) == 100  # a one-off evening exam isn't part of the week
    assert challenge.parts([]) == []


def test_best_finds_the_better_week():
    courses = [course(f"CS {n}0000", section(f"{n}a", [0, 2, 4], 450 + 180 * n, 500 + 180 * n), section(f"{n}b", [1, 3], 540 + 60 * n, 590 + 60 * n)) for n in (1, 2, 3)]
    first = challenge.score(challenge.flat(challenge.build(courses, PREFS)))
    points, week = challenge.best(courses, PREFS)
    assert first < points == 100 == challenge.score(challenge.flat(week))


def test_only_possible_and_unmet_challenges_are_offered():
    fixed = course("CS 10000", section("1", [0, 4], 480, 530))
    free = course("CS 20000", section("2", [1], 900, 950), section("3", [1], 700, 750))
    keys = lambda goals, credits=8, courses=(fixed, free): [c["key"] for c in challenge.offered(list(courses), PREFS, GOALS | goals, credits, 18)]
    assert keys({}) == ["early"]  # Friday and 8 AM can't be avoided, and one move is enough to finish by 3
    assert keys({"fast": True, "maxCredits": 9}) == ["fast", "early"]  # two free weekdays are already there
    assert keys({"summersOff": True}) == ["summer", "early"]
    assert keys({}, courses=[course("CS 10000", section("1", [0], 480, 530), section("2", [0], 500, 550)), course("CS 20000", section("3", [0], 490, 540))]) == []


@pytest.fixture
def week(student, db):
    """Three courses, which can sit badly (Fridays, from 7:30) or well (Tuesdays and Thursdays)."""
    for n, code in enumerate(("CS 18200", "CS 24000", "MA 16200")):
        db.offerings.update_one({"code": code}, {"$set": {"classes": [{"campus": "PWL", "sections": [
            section(f"{n}1", [0, 2, 4], 450 + 210 * n, 500 + 210 * n), section(f"{n}2", [1, 3], 600 + 60 * n, 650 + 60 * n)]}]}})
        student.post(f"/api/plan/{TERM}-{code.replace(' ', '-')}")
    return student


def crns(client):
    return sorted(s["crn"] for c in client.get("/api/state").json["plan"]["courses"] for s in c["sections"])


def look(client):
    r = client.get("/api/challenge")
    assert r.status_code == 200
    return r.json


def improve(client):
    for n, code in enumerate(("CS-18200", "CS-24000", "MA-16200")):
        assert client.put(f"/api/choice/{TERM}-{code}/{n}2").status_code == 200


def test_beating_a_number(week):
    now = look(week)
    assert now["ready"] and now["score"] < 70 and now["target"] == 70 and now["best"] == 100 and not now["beaten"]
    beat = lambda: [s["beat"] for s in week.get("/api/years").json["semesters"]][1]
    assert beat() is None
    improve(week)
    assert beat() is None  # not until it's been scored
    now = look(week)
    assert now["score"] == 100 and now["target"] is None and now["beaten"] == 80 and beat() == 80
    week.put(f"/api/choice/{TERM}-CS-18200/01")
    assert beat() is None  # the schedule isn't the one that won any more


def test_a_light_semester_does_not_count(week):
    improve(week)
    week.delete(f"/api/plan/{TERM}-MA-16200")
    now = look(week)
    assert not now["ready"] and now["score"] is None and now["need"] == "Add 4 more credits to get a score."


def test_versions_keep_their_own_schedule(week):
    first = crns(week)
    assert [v["name"] for v in look(week)["versions"]] == ["Plan A"]
    assert week.post("/api/versions", json={"name": "Long weekends"}).status_code == 200
    assert crns(week) == first  # a copy starts out the same
    improve(week)
    now = look(week)
    assert [(v["name"], v["open"]) for v in now["versions"]] == [("Plan A", False), ("Long weekends", True)]
    assert now["versions"][0]["score"] < 70 < now["versions"][1]["score"]
    assert week.put("/api/versions/1", json={}).status_code == 200
    assert crns(week) == first
    now = look(week)
    assert next(c for c in now["challenges"] if c["key"] == "friday")["done"] == ["Long weekends"]  # met in the other version
    week.delete(f"/api/plan/{TERM}-CS-24000")
    week.put("/api/versions/2", json={})
    assert crns(week) == ["02", "12", "22"]
    week.put("/api/versions/1", json={})
    assert crns(week) == ["01", "21"]  # changes stay with the version they were made in


def test_naming_and_deleting_versions(week):
    assert week.delete("/api/versions/1").status_code == 400
    week.post("/api/versions")
    week.post("/api/versions", json={"name": "plan a"})
    assert [v["name"] for v in look(week)["versions"]] == ["Plan A", "Plan B", "plan a 2"]
    week.put("/api/versions/2", json={"name": "  Late   mornings "})
    improve(week)
    week.delete("/api/versions/3")
    now = look(week)
    assert [(v["name"], v["open"]) for v in now["versions"]] == [("Plan A", False), ("Late mornings", True)]
    assert crns(week) != ["02", "12", "22"]
    assert week.put("/api/versions/9", json={}).status_code == 404
    for _ in range(4):
        week.post("/api/versions")
    assert week.post("/api/versions").status_code == 409


def test_a_course_moved_to_another_semester_is_left_out(week, db):
    db.offerings.update_one({"_id": f"{TERM}-CS-18200"}, {"$set": {"code": "CS 18201"}})  # real ids don't contain the code
    week.post("/api/versions")
    week.delete(f"/api/plan/{TERM}-CS-18200")
    later = week.get("/api/state").json["semester"]["terms"]
    spring = next(t["code"] for t in later if t["code"] > TERM and t["code"].endswith("20"))
    week.post(f"/api/plan/{spring}-CS-18200")
    found = week.put("/api/versions/1", json={}).json
    assert found["lost"] == ["CS 18201"] and len(found["courses"]) == 2


def test_goals_set_challenges(week):
    week.put("/api/profile", json=PROFILE | {"fast": True, "summersOff": True, "maxCredits": 12})
    found = {c["key"]: c for c in look(week)["challenges"]}
    assert found["fast"]["goal"] == "Graduate fast" and "12 credits" in found["fast"]["detail"] and not found["fast"]["short"]
    assert found["summer"]["done"] == ["Plan A"] and "job" not in found  # two weekdays are free already
    improve(week)
    assert {c["key"]: bool(c["done"]) for c in look(week)["challenges"]} == dict.fromkeys(found, True)


def test_rolls_never_repeat():
    owned = []
    for _ in rewards.ITEMS:
        owned.append(rewards.roll(owned))
    assert sorted(owned) == sorted(rewards.ITEMS) and rewards.roll(owned) is None
    assert rewards.rolls(range(40), owned) == 0 and rewards.rolls(["a", "b"], ["x"]) == 1


def test_each_win_is_one_roll_once(week):
    assert look(week)["rewards"]["rolls"] == 0 and week.post("/api/roll").status_code == 409
    improve(week)
    now = look(week)
    assert {"70", "80", "friday"} <= set(now["new"]) and now["rewards"]["rolls"] == len(now["new"])
    assert look(week)["new"] == []
    week.put(f"/api/choice/{TERM}-CS-18200/01")
    look(week)
    improve(week)
    again = look(week)
    assert again["new"] == [] and again["rewards"]["rolls"] == now["rewards"]["rolls"]  # going back and forth earns nothing
    got = week.post("/api/roll").json
    assert got["rolls"] == now["rewards"]["rolls"] - 1 and got["new"] in got["wearing"]
    assert [i["id"] for i in got["items"] if i["owned"]] == [got["new"]]
    off = week.put("/api/rewards", json={"item": got["new"], "wear": False}).json
    assert off["wearing"] == []
    other = next(i for i in rewards.ITEMS if i != got["new"])
    assert week.put("/api/rewards", json={"item": other, "wear": True}).status_code == 400
    assert week.get("/api/state").json["rewards"]["rolls"] == got["rolls"]


def test_accolades_are_for_one_feat_each():
    due = lambda earned, score=None, first=50, best=95: set(rewards.won(earned, score, first, best))
    assert not set(rewards.AWARDS) & set(rewards.ITEMS)
    assert due([]) == set() and due(["202620:70"]) == set() and due(["202620:80"]) == {"stars"}
    assert due([], 89) == set() and due([], 90) == {"laurel"} and due([], 95) == {"laurel", "rosette"}
    assert due([], 95, first=92) == {"rosette"} and due([], 95, first=95) == set()  # it took no work
    assert due([], 78, best=78) == {"rosette"}  # a tough set of classes
    terms = ["202620", "202710", "202720", "202810"]
    assert "cap" not in due([f"{t}:{n}" for t in terms[:3] for n in (70, 80)]) and "cap" in due([f"{t}:70" for t in terms])
    assert "mask" not in due([f"{t}:friday" for t in terms]) and "mask" in due([*(f"{t}:friday" for t in terms), "202620:late"])


def test_accolades_are_earned_once_and_worn(week):
    now = look(week)
    assert now["awarded"] == [] and week.put("/api/rewards", json={"item": "laurel", "wear": True}).status_code == 400
    improve(week)
    now = look(week)
    assert {"laurel", "rosette", "stars", "sunhat"} <= set(now["awarded"])
    assert now["rewards"]["rolls"] == len(now["new"])  # they don't use up a roll
    assert look(week)["awarded"] == []
    week.put(f"/api/choice/{TERM}-CS-18200/01")
    look(week)
    on = week.put("/api/rewards", json={"item": "laurel", "wear": True}).json
    assert on["wearing"] == ["laurel"] and next(a for a in on["awards"] if a["id"] == "laurel")["owned"]  # kept
    assert week.put("/api/rewards", json={"item": "sunhat", "wear": True}).json["wearing"] == ["sunhat"]
    assert week.post("/api/roll").json["new"] in rewards.ITEMS


def test_optimizing_gives_up_what_it_does(week):
    first, now = crns(week), look(week)
    assert {"beating 70", "beating 80", "Long weekends", "the Laurel wreath", "the Blue ribbon"} <= set(now["optimize"]["costs"])
    done = week.post("/api/optimize")
    assert done.status_code == 200 and len(done.json["why"]) == 3
    assert crns(week) == ["02", "12", "22"]
    now = look(week)
    assert now["score"] == 100 and now["helped"] and now["optimize"] is None and not now["beaten"] and now["target"] is None
    assert now["new"] == [] and now["rewards"]["rolls"] == 0
    assert all(c["helped"] and not c["done"] for c in now["challenges"] if c["key"] == "friday")
    assert week.post("/api/optimize").status_code == 409
    week.put("/api/versions/1", json={})
    assert crns(week) == first  # their own version is as they left it
    assert week.post("/api/optimize").status_code == 200
    assert [v["name"] for v in look(week)["versions"]] == ["Plan A", "Optimized"]  # the same one again
    week.put("/api/versions/1", json={})
    assert crns(week) == first
    improve(week)
    now = look(week)
    assert not {"70", "80", "friday"} & set(now["new"])  # copying it by hand doesn't count either
    assert not {"laurel", "rosette", "stars", "sunhat"} & {a["id"] for a in now["rewards"]["awards"] if a["owned"]}


def test_what_was_earned_before_optimizing_stays(week):
    improve(week)
    rolls = look(week)["rewards"]["rolls"]
    week.post("/api/versions")
    week.put(f"/api/choice/{TERM}-CS-18200/01")
    assert look(week)["optimize"]["costs"] == []  # nothing left to lose
    week.post("/api/optimize")
    now = look(week)
    assert now["rewards"]["rolls"] == rolls and now["beaten"] == 80


def test_optimizing_without_the_game(week):
    assert week.put("/api/rewards", json={"on": False}).json["on"] is False
    now = look(week)
    assert not now["ready"] and now["score"] is None and now["challenges"] == [] and now["need"] == ""
    assert now["versions"][0]["score"] is None and now["optimize"] == {"costs": []}
    assert week.post("/api/roll").status_code == 409
    assert week.post("/api/optimize").status_code == 200
    assert crns(week) == ["02", "12", "22"]
    week.put("/api/rewards", json={"on": True})
    now = look(week)
    assert now["ready"] and now["new"] == []  # turning it off first isn't a way around it


def test_optimizing_can_solve_a_conflict(week, db):
    for code, crn in (("CS-18200", "01"), ("CS-24000", "11")):
        week.put(f"/api/choice/{TERM}-{code}/{crn}")
    clash = section("11", [0, 2, 4], 450, 500)
    db.offerings.update_one({"code": "CS 24000"}, {"$set": {"classes.0.sections.0": clash}})
    assert week.get("/api/state").json["plan"]["problem"]
    assert look(week)["optimize"] is not None
    assert week.post("/api/optimize").json["problem"] is None

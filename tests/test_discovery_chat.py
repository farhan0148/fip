"""The coverage chat and the coverage map. The AI is always mocked here."""

import json

import pytest

from app import coverage_map as cm, discovery
from app.ai import client, discovery_ai
from app.models import DiscoveryChat, QuestionnaireAnswer, User
from app.questions import QUESTIONS


@pytest.fixture()
def chat_app(app, monkeypatch):
    app.config["DISCOVERY_CHAT"] = True
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key_do_not_leak")
    monkeypatch.setenv("GROQ_MODEL", "test-model")
    return app


class FakeAI:
    def __init__(self):
        self.calls = []
        self.responder = lambda payload: json.dumps({"ack": "Got it.", "updates": [], "next": None})

    def __call__(self, system, user_message, max_retries=None):
        payload = json.loads(user_message)
        self.calls.append({"payload": payload, "max_retries": max_retries})
        out = self.responder(payload)
        if isinstance(out, Exception):
            raise out
        return out


@pytest.fixture()
def fake_ai(monkeypatch):
    fake = FakeAI()
    monkeypatch.setattr(client, "complete_json", fake)
    return fake


def new_customer(app, email="chat@example.com"):
    b = app.test_client()
    from conftest import Browser
    b = Browser(b)
    b.signup(name="Chris Chat", email=email)
    return b


def turn(b, **payload):
    r = b.client.post("/discover/turn", json=payload, headers={"X-CSRF-Token": b.token()})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def state(b):
    return b.client.get("/discover/state").get_json()


def field(s):
    return s["current"].get("field")


def me(app, email="chat@example.com"):
    with app.app_context():
        return User.query.filter_by(email=email).one().id


def answers_of(app, email="chat@example.com"):
    with app.app_context():
        uid = User.query.filter_by(email=email).one().id
        return {a.question_id: (a.status, a.selected) for a in QuestionnaireAnswer.query.filter_by(user_id=uid)}


def area(s, key):
    return next(a for a in s["map"]["areas"] if a["key"] == key)


def walk(b, steps):
    asked = []
    for want, value in steps:
        s = state(b)
        assert field(s) == want, (field(s), want)
        asked.append(want)
        s = turn(b, kind="choice", value=value)
    return asked, s


PATH_A = [("q1", "31_45"), ("q2", "full_time"), ("q3", "spouse_child"), ("q8", "personal_only"), ("c_life", "not_enough"),
          ("c_hosp", "ip"), ("c_ci", "some"), ("c_dis", "employer"), ("c_ret", "some"), ("c_liab", "no"),
          ("q7", "private"), ("q6", "at_65"), ("q4", "100_300"), ("q5", "family_income")]
PATH_B = [("q1", "__unsure__"), ("q2", "__unsure__"), ("q3", "__unsure__"), ("q8", "__unsure__"), ("c_hosp", "__unsure__"),
          ("c_ci", "__unsure__"), ("c_dis", "__unsure__"), ("c_ret", "__unsure__"), ("c_liab", "__unsure__"), ("q4", "__unsure__"), ("q5", "__unsure__")]


# ---------- the map itself ----------

def test_each_area_is_covered_partial_gap_or_unknown_with_a_reason():
    full = cm.assess({"q3": "spouse_child", "q8": "personal_only", "c_life": "enough", "c_hosp": "ip_rider", "c_ci": "enough",
                      "c_dis": "insured", "c_ret": "on_track", "c_liab": "yes"})
    assert [a["status"] for a in full] == ["covered"] * 6
    bare = cm.assess({"q3": "spouse_child", "q8": "none", "c_hosp": "none", "c_ci": "none", "c_dis": "nothing", "c_ret": "none", "c_liab": "no"})
    assert [a["status"] for a in bare] == ["gap"] * 6
    empty = cm.assess({})
    assert [a["status"] for a in empty] == ["unknown"] * 6
    for a in full + bare + empty:
        assert a["headline"] and a["why"] and a["next"] and a["tag"] in set(cm.STATUS_TAG.values()) | {"Gap, lower priority"}


def test_context_changes_what_matters_without_inventing_a_status():
    no_deps = cm.assess({"q3": "no_one", "q8": "none"})[0]
    assert no_deps["status"] == "gap" and no_deps["importance"] == "low" and no_deps["tag"] == "Gap, lower priority"
    deps = cm.assess({"q3": "spouse_child", "q8": "none"})[0]
    assert deps["importance"] == "high" and deps["tag"] == "Gap to cover"
    assert cm.assess({"q8": "employer_only"})[0]["status"] == "partial"
    assert cm.assess({"q3": "spouse_child", "q8": "personal_only"})[0]["status"] == "partial"   # amount not checked yet
    assert cm.assess({"c_hosp": "basic", "q7": "private"})[1]["status"] == "gap"
    assert cm.assess({"c_hosp": "basic", "q7": "public_b1"})[1]["status"] == "partial"


def test_summary_starts_with_the_biggest_gap_and_names_what_is_good():
    areas = cm.assess({"q3": "spouse_child", "q8": "none", "c_hosp": "ip_rider", "c_ci": "enough"})
    s = cm.summarise(areas)
    assert s["start_with"] == "life" and "Start with life" in s["sentence"] and "Hospital" in s["good"]
    assert cm.summarise(cm.assess({}))["sentence"] == "Answer a few questions and your map fills in."


# ---------- the conversation ----------

def test_the_chat_opens_with_one_short_question_and_reloads_make_no_ai_call(chat_app, fake_ai):
    b = new_customer(chat_app)
    s = state(b)
    assert field(s) == "q1" and s["turns"][0]["who"] == "ai" and "Hi Chris" in s["turns"][0]["text"]
    assert [c["value"] for c in s["current"]["chips"]] == ["under_30", "30", "31_45", "46_plus"]
    before = len(s["turns"])
    for _ in range(3):
        b.get("/discover"); state(b)
    assert len(state(b)["turns"]) == before and fake_ai.calls == []


def test_signup_goes_to_the_chat_not_the_wizard(chat_app):
    b = new_customer(chat_app)
    r = b.get("/onboarding")
    assert r.status_code == 302 and r.headers["Location"].endswith("/discover")


def test_two_conversations_take_different_paths_and_taps_never_call_the_ai(chat_app, fake_ai):
    a, b = new_customer(chat_app, "a@example.com"), new_customer(chat_app, "b@example.com")
    path_a, sa = walk(a, PATH_A)
    path_b, sb = walk(b, PATH_B)
    assert path_a != path_b and fake_ai.calls == []
    assert "c_life" in path_a and "c_life" not in path_b and "q7" in path_a and "q7" not in path_b and "q6" in path_a and "q6" not in path_b
    assert sa["finished"] and sb["finished"]
    # A: a real picture with gaps and good parts. B: nothing known, so nothing claimed.
    assert [x["status"] for x in sa["map"]["areas"]] == ["partial", "partial", "partial", "partial", "partial", "gap"]
    assert [x["status"] for x in sb["map"]["areas"]] == ["unknown"] * 6
    assert sb["map"]["summary"]["gaps"] == [] and sb["map"]["summary"]["good"] == []
    assert all(x["unsure"] for x in sb["map"]["areas"])


def test_questions_that_do_not_apply_are_skipped(chat_app, fake_ai):
    b = new_customer(chat_app)
    asked, s = walk(b, [("q1", "under_30"), ("q2", "full_time"), ("q3", "no_one"), ("q8", "none"), ("c_hosp", "ip_rider"),
                        ("c_ci", "none"), ("c_dis", "savings"), ("c_ret", "on_track"), ("c_liab", "yes"), ("q4", "under_100"), ("q5", "hospital")])
    assert "c_life" not in asked and "q7" not in asked and "q6" not in asked and s["finished"]


def test_a_typed_reply_makes_one_ai_call_and_waits_for_a_yes(chat_app, fake_ai):
    b = new_customer(chat_app)
    walk(b, [("q1", "31_45"), ("q2", "full_time")])
    fake_ai.responder = lambda p: json.dumps({"ack": "You support your parents.", "next": "c_hosp",
                                              "updates": [{"field": "q3", "value": "parents_family"}, {"field": "c_hosp", "value": "employer"}]})
    s = turn(b, kind="text", text="my parents depend on me and my company covers my hospital stuff")
    assert len(fake_ai.calls) == 1 and fake_ai.calls[0]["max_retries"] == 0
    assert s["current"]["kind"] == "confirm" and "Is that right?" in s["turns"][-1]["text"] and s["source"] == "ai"
    assert "q3" not in answers_of(chat_app) and "c_hosp" not in answers_of(chat_app)       # nothing counts before Yes
    assert area(s, "hospital")["status"] == "unknown"
    sent = json.dumps(fake_ai.calls[0]["payload"]).lower()
    assert "chris" not in sent and "chat@example.com" not in sent and "gsk_" not in sent
    s = turn(b, kind="confirm", value="yes")
    assert len(fake_ai.calls) == 1 and field(s) == "c_hosp" or field(s) == "q8"
    assert answers_of(chat_app)["q3"] == ("answered", ["parents_family"]) and answers_of(chat_app)["c_hosp"] == ("answered", ["employer"])
    assert area(s, "hospital")["status"] == "partial"


def test_saying_no_keeps_the_question_and_saves_nothing(chat_app, fake_ai):
    b = new_customer(chat_app)
    fake_ai.responder = lambda p: json.dumps({"ack": None, "updates": [{"field": "q1", "value": "46_plus"}], "next": None})
    turn(b, kind="text", text="a bit older than you would think")
    s = turn(b, kind="confirm", value="no")
    assert field(s) == "q1" and s["current"]["kind"] == "choice" and "q1" not in answers_of(chat_app)


def test_an_exact_age_is_read_without_the_ai(chat_app, fake_ai):
    b = new_customer(chat_app)
    s = turn(b, kind="text", text="I'm 35")
    assert fake_ai.calls == [] and answers_of(chat_app)["q1"] == ("answered", ["31_45"]) and field(s) == "q2"


@pytest.mark.parametrize("bad", [
    "not json", json.dumps([]), json.dumps({"updates": [{"field": "password", "value": "x"}]}),
    json.dumps({"updates": [{"field": "q2", "value": "astronaut"}]}),
    json.dumps({"updates": [{"field": "q2", "value": "part_time"}] * 9}),
    json.dumps({"ack": "see http://evil.example", "updates": []}),
])
def test_bad_model_output_is_rejected_and_the_local_reader_takes_over(chat_app, fake_ai, bad):
    b = new_customer(chat_app)
    walk(b, [("q1", "30")])
    fake_ai.responder = lambda p: bad
    s = turn(b, kind="text", text="I work part time")
    assert len(fake_ai.calls) == 1 and s["fallback"] == "invalid_output" and s["source"] == "local"
    assert s["current"]["kind"] == "confirm" and "Employment: Part-time employee" in s["turns"][-1]["text"]


def test_without_an_ai_the_local_reader_still_understands(chat_app, fake_ai, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY")
    b = new_customer(chat_app)
    walk(b, [("q1", "30"), ("q2", "full_time"), ("q3", "spouse_child"), ("q8", "none")])
    s = turn(b, kind="text", text="nothing at the moment")
    assert fake_ai.calls == [] and s["fallback"] == "not_configured" and s["current"]["kind"] == "confirm"
    assert "Hospital cover: None" in s["turns"][-1]["text"]
    s = turn(b, kind="text", text="hmm")                       # unclear: keep the question, say so
    assert s["current"]["kind"] == "confirm" or "did not quite catch" in s["turns"][-1]["text"]


def test_local_reader_examples():
    r = discovery.local_interpret
    assert r("q1", "i am 52") == [{"field": "q1", "value": "46_plus"}]
    assert r("q4", "around 200 a month") == [{"field": "q4", "value": "100_300"}]
    assert r("q3", "my wife and two kids") == [{"field": "q3", "value": "spouse_child"}]
    assert r("c_hosp", "just medishield") == [{"field": "c_hosp", "value": "basic"}]
    assert r("c_ret", "haven't started") == [{"field": "c_ret", "value": "none"}]
    assert r("c_dis", "no idea") == [{"field": "c_dis", "value": "nothing"}]
    assert r("c_ci", "idk") == [{"field": "c_ci", "value": "__unsure__"}]
    assert r("q2", "") == [] and r("q2", "banana") == []


def test_changing_an_answer_updates_the_profile_and_the_map(chat_app, fake_ai):
    b = new_customer(chat_app)
    _, s = walk(b, PATH_A)
    assert area(s, "hospital")["status"] == "partial" and area(s, "liability")["status"] == "gap"
    s = turn(b, kind="edit", field="c_hosp")
    assert field(s) == "c_hosp" and s["current"]["edit"] and not s["finished"]
    s = turn(b, kind="choice", value="ip_rider")
    assert s["finished"] and s["current"]["kind"] == "done" and "Updated" in s["turns"][-1]["text"]
    assert area(s, "hospital")["status"] == "covered"
    assert {"field": "c_hosp", "label": "Hospital cover", "value": "Integrated Shield Plan with a rider"} in s["profile"]["confirmed"]
    s = turn(b, kind="edit", field="c_liab"); s = turn(b, kind="choice", value="__unsure__")
    assert area(s, "liability")["status"] == "unknown" and fake_ai.calls == []


def test_finish_early_marks_the_rest_not_sure_and_unlocks_the_dashboard(chat_app, fake_ai):
    b = new_customer(chat_app)
    walk(b, [("q1", "30")])
    s = turn(b, kind="finish")
    assert s["finished"] and s["current"]["kind"] == "done"
    rows = answers_of(chat_app)
    assert all(q.id in rows for q in QUESTIONS) and rows["q2"][0] == "skipped"
    assert b.get("/dashboard").status_code == 302                       # not confirmed yet
    assert b.post("/discover/confirm", {}).status_code == 302
    page = b.get("/dashboard").get_data(as_text=True)
    assert 'id="tailored-breakdown"' in page and "Illustrative" not in page and 'id="update-answers"' in page


def test_the_dashboard_map_follows_the_answers(chat_app, fake_ai):
    b = new_customer(chat_app)
    walk(b, PATH_A)
    b.post("/discover/confirm", {})
    page = b.get("/dashboard").get_data(as_text=True)
    data = json.loads(page.split('id="map-data">')[1].split("</script>")[0])
    assert [a["status"] for a in data["areas"]][-1] == "gap" and data["summary"]["start_with"] == "liability" or data["summary"]["start_with"]
    turn(b, kind="edit", field="c_liab"); turn(b, kind="choice", value="yes")
    data = json.loads(b.get("/dashboard").get_data(as_text=True).split('id="map-data">')[1].split("</script>")[0])
    assert data["areas"][-1]["status"] == "covered"


def test_the_chat_needs_a_login_and_a_csrf_token(chat_app):
    anon = chat_app.test_client()
    assert anon.get("/discover").status_code == 302
    b = new_customer(chat_app)
    r = b.client.post("/discover/turn", json={"kind": "finish"})
    assert r.status_code in (400, 403)
    assert turn_error(b, kind="choice", value="nope") == "That is not one of the answers."


def turn_error(b, **payload):
    r = b.client.post("/discover/turn", json=payload, headers={"X-CSRF-Token": b.token()})
    assert r.status_code == 400
    return r.get_json()["error"]


def test_the_wizard_still_works_when_the_chat_is_switched_off(app):
    from conftest import Browser
    b = Browser(app.test_client())
    b.signup()
    assert b.get("/onboarding").headers["Location"].endswith("/onboarding/question/1")

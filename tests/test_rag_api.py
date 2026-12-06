import json

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def ask(msg, **profile):
    r = client.post("/api/ask", json={"message": msg, "profile": profile})
    assert r.status_code == 200, r.text
    return r.json()


def test_health_and_meta():
    assert client.get("/api/health").json()["status"] == "ok"
    m = client.get("/api/meta").json()
    assert m["index"]["courses"] == 3 and m["suggestions"]


def test_courses_endpoint():
    codes = [c["code"] for c in client.get("/api/courses").json()]
    assert codes == ["COMP5041", "COMP5042", "COMP5080"]
    assert client.get("/api/courses/comp 5042").json()["units"] == "6"
    assert client.get("/api/courses/XXXX9999").status_code == 404


def test_answer_cites_the_override_page():
    out = ask("How many units is a standard full-time load before I need a unit load override?")
    assert not out["not_found"]
    assert out["cited"] and "48 units" in out["answer"]
    cited = [s for s in out["sources"] if s["id"] in out["cited"]]
    assert cited[0]["url"].endswith("/overrides/")


def test_unanswerable_question_is_refused():
    out = ask("Who won the 1998 football world cup?")
    assert out["not_found"] and "Student Assist" in out["answer"] and out["cited"] == []


def test_eligibility_flow():
    no_info = ask("Can I enrol in COMP 5042?")
    assert no_info["eligibility"]["status"] == "need_info"
    missing = ask("Can I enrol in COMP 5042?", completed=["COMP5080"])
    assert missing["eligibility"]["status"] == "not_eligible"
    ok = ask("Am I eligible for Foundations of Computer Science B?", completed=["COMP5041"])
    assert ok["eligibility"]["status"] == "eligible"
    assert any(s["url"].endswith("/comp-5042/") for s in ok["sources"])


def test_visa_topic_flag():
    out = ask("Will reducing my study load affect my student visa?")
    assert "visa" in out["topics"]


def test_streaming_event_order():
    with client.stream("POST", "/api/chat", json={"message": "How do I lodge an override request?"}) as r:
        events = [json.loads(line) for line in r.iter_lines() if line]
    assert events[0]["type"] == "meta" and events[-1]["type"] == "done"
    assert any(e["type"] == "delta" for e in events)
    text = "".join(e["text"] for e in events if e["type"] == "delta")
    assert text.strip() == events[-1]["answer"]


def test_validation_and_traversal():
    assert client.post("/api/ask", json={"message": ""}).status_code == 422
    assert client.get("/../.env").status_code in (200, 404)
    assert "GEMINI" not in client.get("/..%2f.env").text


def test_follow_up_only_carries_course_when_referring_to_it():
    history = [{"role": "user", "content": "Can I enrol in COMP 5042?"},
               {"role": "assistant", "content": "You need COMP5041 first."}]
    other = client.post("/api/ask", json={"message": "btw can i get an override?", "history": history}).json()
    assert other["eligibility"] is None
    same = client.post("/api/ask", json={"message": "what if I take it next year?", "history": history,
                                         "profile": {"completed": ["COMP5041"]}}).json()
    assert same["eligibility"] is None or same["eligibility"]["course"] == "COMP5042"
    follow = client.post("/api/ask", json={"message": "can I take it now?", "history": history,
                                           "profile": {"completed": ["COMP5041"]}}).json()
    assert follow["eligibility"]["status"] == "eligible"


def test_personal_record_questions_get_a_clear_answer():
    out = ask("What is my current GPA?")
    assert out["not_found"] and "personal student record" in out["answer"]
    general = ask("How many units is a standard full-time load before I need a unit load override?")
    assert not general["not_found"]


def test_phrases():
    from unibot.index import _phrases
    assert "risk notice 1" in _phrases("What is Risk Notice 1?")
    assert "risk notice" in _phrases("What is Risk Notice 1?")


def test_friendly_errors_and_diagnose():
    from api.main import friendly_error
    assert "key" in friendly_error(RuntimeError("400 INVALID_ARGUMENT API key not valid. Please pass a valid API key."))
    assert "busy" in friendly_error(RuntimeError("429 RESOURCE_EXHAUSTED"))
    assert "(ValueError)" in friendly_error(ValueError("x"))
    d = client.get("/api/diagnose").json()
    assert d["ok"] is True and "GEMINI" not in str(d)


def test_location_error_message():
    from api.main import friendly_error
    msg = friendly_error(RuntimeError("400 FAILED_PRECONDITION User location is not supported for the API use."))
    assert "region" in msg

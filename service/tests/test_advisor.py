import json

import httpx
import pytest
from fastapi.testclient import TestClient

import app.advisor as advisor
from app.advisor import ModelCallError, model_suggestion
from app.main import app, get_model_settings, get_repository
from app.model_config import ModelSettings

from .test_matcher import FakeRepo, booking, flight

SETTINGS = ModelSettings(api_key="test-key", model="test/model")
FLIGHTS = [
    flight("EARLY", "2026-11-18T09:00", seats=4, adjacent=2),
    flight("LATER", "2026-11-18T15:00", seats=4, adjacent=4),
]


def fake_openrouter(reply_text, status=200, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if status != 200:
            return httpx.Response(status, text="rate limited")
        return httpx.Response(200, json={"choices": [{"message": {"content": reply_text}}]})

    return httpx.Client(transport=httpx.MockTransport(handler))


def run(reply_text, b=None, flights=FLIGHTS, **kw):
    b = b or booking(party_size=4)
    return model_suggestion(SETTINGS, b, flights, client=fake_openrouter(reply_text, **kw))


def test_accepts_model_choice_from_candidates():
    s = run(json.dumps({"flight_no": "LATER", "explanation": "Everyone sits together."}))
    assert s.final_flight_no == "LATER"
    assert s.model_choice.accepted and s.model_choice.explanation == "Everyone sits together."
    assert s.rule_suggestion.suggested_flight_no == "EARLY"  # rules' pick is still returned


def test_final_suggestion_describes_the_models_flight():
    # Non-waiver booking: the fare difference must be for the flight offered.
    b = booking(party_size=1, waiver_eligible=False, fare_paid_usd=200.0)
    flights = [
        flight("CHEAP", "2026-11-18T09:00", fare=150, adjacent=0),
        flight("PRICEY", "2026-11-18T15:00", fare=350, status="delayed"),
    ]
    s = run('{"flight_no": "PRICEY", "explanation": "x"}', b=b, flights=flights)
    assert s.rule_suggestion.fare.fare_difference_usd is None  # CHEAP: nothing owed
    final = s.final_suggestion
    assert final.suggested_flight_no == "PRICEY"
    assert final.fare.fare_difference_usd == 150
    assert [f.flight_no for f in final.flights] == ["PRICEY"]
    assert any("PRICEY is delayed" in w for w in final.warnings)


def test_rejected_choice_keeps_rules_suggestion_as_final():
    s = run('{"flight_no": "WN9999", "explanation": "x"}')
    assert s.final_suggestion == s.rule_suggestion


def test_rejects_flight_outside_candidates():
    s = run('{"flight_no": "WN9999", "explanation": "x"}')
    assert s.final_flight_no == "EARLY"
    assert not s.model_choice.accepted and "WN9999" in s.model_choice.note


def test_reads_json_wrapped_in_text():
    s = run('Here you go:\n```json\n{"flight_no": "EARLY", "explanation": "First out."}\n```')
    assert s.final_flight_no == "EARLY" and s.model_choice.accepted


def test_unreadable_reply_falls_back_to_rules():
    s = run("I think the early one.")
    assert s.final_flight_no == "EARLY" and not s.model_choice.accepted


def test_openrouter_error_raises():
    with pytest.raises(ModelCallError, match="429"):
        run("{}", status=429)


def test_no_whole_party_flight_skips_model():
    b = booking(party_size=4)
    split_flights = [flight("A", "2026-11-18T09:00", seats=2), flight("B", "2026-11-18T12:00", seats=2)]
    seen = []
    s = model_suggestion(SETTINGS, b, split_flights, client=fake_openrouter("{}", seen=seen))
    assert seen == [] and s.model_choice is None
    assert s.rule_suggestion.status == "split" and s.final_flight_no == "A"


def test_request_sends_key_and_model_but_not_passenger_name():
    seen = []
    run('{"flight_no": "EARLY", "explanation": "x"}', seen=seen)
    req = seen[0]
    body = json.loads(req.content)
    assert req.url == "https://openrouter.ai/api/v1/chat/completions"
    assert req.headers["Authorization"] == "Bearer test-key"
    assert body["model"] == "test/model"
    sent = json.loads(body["messages"][1]["content"])["booking"]
    assert set(sent) == set(advisor.BOOKING_FIELDS_FOR_MODEL)
    for private in ("T. Test", "BKG-T1", "fare_paid_usd", "loyalty_tier"):
        assert private not in req.content.decode()


# --------------------------------------------------------------------- API


@pytest.fixture
def client(monkeypatch):
    repo = FakeRepo([booking(party_size=4)], FLIGHTS)
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_model_settings] = lambda: SETTINGS
    monkeypatch.setattr(advisor, "ask_model", lambda *a, **k: {"flight_no": "LATER", "explanation": "Together."})
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_api_model_endpoint(client):
    r = client.get("/suggestions/BKG-T1/model")
    assert r.status_code == 200
    assert r.json()["final_flight_no"] == "LATER"


def test_api_model_endpoint_without_settings(monkeypatch):
    app.dependency_overrides[get_repository] = lambda: FakeRepo([booking()], FLIGHTS)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    try:
        r = TestClient(app).get("/suggestions/BKG-T1/model")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503 and "OPENROUTER_API_KEY" in r.json()["detail"]

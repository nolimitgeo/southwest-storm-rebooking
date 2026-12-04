"""The agent page's endpoints: waiting list, Confirm, and the model's batch suggestions."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.advisor import suggest_batch
from app.main import app, get_model_settings, get_repository
from app.models import Confirmation, SavedSuggestion

from .test_advisor import SETTINGS, fake_openrouter
from .test_matcher import FakeRepo, booking, flight

SPLIT_FLIGHTS = [flight("THREE", "2026-11-18T18:20", seats=3, adjacent=3), flight("ONE", "2026-11-19T07:30", seats=1, adjacent=1)]


class FakePageRepo(FakeRepo):
    def __init__(self, bookings, flights, saved=(), confirmations=(), confirm_result="confirmed"):
        super().__init__(bookings, flights)
        self.saved = list(saved)
        self.confirmations = list(confirmations)
        self.confirm_result = confirm_result
        self.confirm_calls = []

    def list_saved_suggestions(self):
        return self.saved

    def save_suggestions(self, suggestions):
        self.saved = [s for s in self.saved if s.booking_id not in {n.booking_id for n in suggestions}] + suggestions

    def list_confirmations(self):
        return self.confirmations

    def confirm(self, **kw):
        self.confirm_calls.append(kw)
        return self.confirm_result


def saved(flight_nos, booking_id="BKG-T1", reason="Earliest flight with room."):
    return SavedSuggestion(booking_id=booking_id, flight_nos=flight_nos, reason=reason, model="test/model")


@pytest.fixture
def api():
    def make(repo):
        app.dependency_overrides[get_repository] = lambda: repo
        app.dependency_overrides[get_model_settings] = lambda: SETTINGS
        return TestClient(app)

    yield make
    app.dependency_overrides.clear()


def rows(api, *args, **kw):
    r = api(FakePageRepo(*args, **kw)).get("/waiting-bookings")
    assert r.status_code == 200
    return r.json()


# ------------------------------------------------------------- waiting list


def test_lists_newest_cancellation_first_without_confirmed_bookings(api):
    bookings = [
        booking(booking_id="OLD", cancellation_time="2026-11-15T03:00:00"),
        booking(booking_id="NEW", cancellation_time="2026-11-17T03:00:00"),
        booking(booking_id="DONE", cancellation_time="2026-11-16T03:00:00"),
    ]
    done = Confirmation(booking_id="DONE", flights=[])
    assert [r["booking_id"] for r in rows(api, bookings, [], confirmations=[done])] == ["NEW", "OLD"]


def test_row_shows_the_models_suggestion_and_reason(api):
    flights = [flight("EARLY", "2026-11-18T09:00"), flight("LATER", "2026-11-18T15:00")]
    [r] = rows(api, [booking(party_size=2)], flights, saved=[saved(["LATER"], reason="Lands in time.")])
    assert r["suggestion_status"] == "ready_to_confirm"
    assert [f["flight_no"] for f in r["flights"]] == ["LATER"]
    assert (r["reason"], r["suggested_by"]) == ("Lands in time.", "model")
    assert r["lead_passenger_name"] == "T. Test" and r["waiver_eligible"] is True


def test_without_a_model_suggestion_the_rules_pick_is_labelled(api):
    [r] = rows(api, [booking()], [flight("EARLY", "2026-11-18T09:00")])
    assert [f["flight_no"] for f in r["flights"]] == ["EARLY"]
    assert (r["reason"], r["suggested_by"]) == (None, "rules")


def test_model_suggestion_is_dropped_once_its_seats_are_confirmed_by_others(api):
    flights = [flight("FULL", "2026-11-18T09:00", seats=4), flight("NEXT", "2026-11-18T15:00", seats=4)]
    other = Confirmation(booking_id="OTHER", flights=[{"flight_no": "FULL", "seats": 3}])
    [r] = rows(api, [booking(party_size=2)], flights, saved=[saved(["FULL"])], confirmations=[other])
    assert [f["flight_no"] for f in r["flights"]] == ["NEXT"]
    assert r["suggested_by"] == "rules"


def test_family_stays_on_one_plane_when_it_has_enough_scattered_seats(api):
    # BKG-10050's case: 7 open seats, only 3 side by side. Decided with Priya.
    flights = [flight("WN1028", "2026-11-18T18:20", seats=7, adjacent=3), flight("WN1056", "2026-11-19T13:25", seats=6, adjacent=3)]
    [r] = rows(api, [booking(party_size=4)], flights)
    assert r["suggestion_status"] == "ready_to_confirm"
    assert [(f["flight_no"], f["seats_assigned"]) for f in r["flights"]] == [("WN1028", 4)]


def test_family_of_four_splits_only_when_no_plane_has_enough_seats(api):
    [r] = rows(api, [booking(party_size=4)], SPLIT_FLIGHTS, saved=[saved(["THREE", "ONE"], reason="No plane has four seats.")])
    assert r["suggestion_status"] == "split_party_confirm"
    assert [(f["flight_no"], f["seats_assigned"]) for f in r["flights"]] == [("THREE", 3), ("ONE", 1)]
    assert r["suggested_by"] == "model"


def test_no_flight_booking_is_listed_with_its_reason(api):
    [r] = rows(api, [booking()], [], saved=[saved([], reason="No flight on this route.")])
    assert r["suggestion_status"] == "no_option_found" and r["flights"] == []
    assert (r["reason"], r["suggested_by"]) == ("No flight on this route.", "model")
    assert "Revenue Management" in r["next_step"]


def test_short_checks_for_the_agent(api):
    b = booking(party_size=2, onward_connection_flight_no="WN3094")
    flights = [flight("LATE", "2026-11-18T09:00", status="delayed", weather_risk_flag=True)]
    [r] = rows(api, [b], flights)
    assert r["checks"] == ["Check the connection to WN3094", "Tell the customer LATE is delayed"]
    [r] = rows(api, [booking()], [flight("SNOW", "2026-11-18T09:00", weather_risk_flag=True)])
    assert r["checks"] == ["Tell the customer SNOW has a weather risk"]
    [r] = rows(api, [booking(party_size=4, travels_with_infant=True)], SPLIT_FLIGHTS)
    assert r["checks"] == ["This booking travels with an infant"]


def test_fare_difference_only_when_the_customer_owes_one(api):
    own_fare = dict(waiver_eligible=False, fare_paid_usd=200.0)
    assert rows(api, [booking()], [flight("A", "2026-11-18T09:00")])[0]["fare_difference_usd"] is None
    assert rows(api, [booking(**own_fare)], [flight("A", "2026-11-18T09:00", fare=150)])[0]["fare_difference_usd"] is None
    assert rows(api, [booking(**own_fare)], [flight("A", "2026-11-18T09:00", fare=350)])[0]["fare_difference_usd"] == 150


# ------------------------------------------------------------------ confirm


def test_confirm_records_the_flight_seats_and_open_time(api):
    repo = FakePageRepo([booking(party_size=2)], [flight("A", "2026-11-18T09:00")])
    r = api(repo).post("/bookings/BKG-T1/confirm", json={"flight_nos": ["A"], "opened_at": "2026-12-18T10:00:00Z"})
    assert r.status_code == 200
    assert r.json() == {"booking_id": "BKG-T1", "suggestion_status": "ready_to_confirm"}
    [call] = repo.confirm_calls
    assert call["flights"] == [{"flight_no": "A", "seats": 2}]
    assert call["opened_at"].isoformat() == "2026-12-18T10:00:00+00:00"


def test_split_needs_the_adult_check(api):
    repo = FakePageRepo([booking(party_size=4)], SPLIT_FLIGHTS)
    client = api(repo)
    assert client.post("/bookings/BKG-T1/confirm", json={"flight_nos": ["THREE", "ONE"]}).status_code == 422
    assert repo.confirm_calls == []
    ok = client.post("/bookings/BKG-T1/confirm", json={"flight_nos": ["THREE", "ONE"], "adult_confirmed": True})
    assert ok.json()["suggestion_status"] == "split_party_confirm"


def test_no_flight_booking_can_be_confirmed(api):
    r = api(FakePageRepo([booking()], [])).post("/bookings/BKG-T1/confirm", json={"flight_nos": []})
    assert r.json()["suggestion_status"] == "no_option_found"


def test_confirm_refuses_a_flight_the_agent_is_not_being_shown(api):
    repo = FakePageRepo([booking()], [flight("A", "2026-11-18T09:00"), flight("B", "2026-11-18T15:00")])
    r = api(repo).post("/bookings/BKG-T1/confirm", json={"flight_nos": ["B"]})
    assert r.status_code == 409 and repo.confirm_calls == []


@pytest.mark.parametrize("result, words", [("seats_taken", "Seats just taken"), ("already_confirmed", "already confirmed")])
def test_confirm_conflicts(api, result, words):
    repo = FakePageRepo([booking()], [flight("A", "2026-11-18T09:00")], confirm_result=result)
    r = api(repo).post("/bookings/BKG-T1/confirm", json={"flight_nos": ["A"]})
    assert r.status_code == 409 and words in r.json()["detail"]


def test_confirm_already_confirmed_booking_says_so(api):
    repo = FakePageRepo([booking()], [flight("A", "2026-11-18T09:00")], confirmations=[Confirmation(booking_id="BKG-T1", flights=[])])
    r = api(repo).post("/bookings/BKG-T1/confirm", json={"flight_nos": ["A"]})
    assert r.status_code == 409 and "already confirmed" in r.json()["detail"]


def test_confirm_unknown_booking(api):
    assert api(FakePageRepo([], [])).post("/bookings/NOPE/confirm", json={"flight_nos": []}).status_code == 404


# -------------------------------------------------------------- model batch


def batch(reply, bookings, flights, **kw):
    return suggest_batch(SETTINGS, bookings, flights, client=fake_openrouter(json.dumps(reply), **kw))


def test_one_call_covers_whole_party_split_and_no_flight():
    bookings = [
        booking(booking_id="ONE-PLANE"),
        booking(booking_id="SPLIT", party_size=4, destination_airport="TUS"),
        booking(booking_id="NONE", destination_airport="ABQ"),
    ]
    flights = [flight("A", "2026-11-18T09:00"), flight("B", "2026-11-18T15:00")]
    flights += [f.model_copy(update={"destination_airport": "TUS"}) for f in SPLIT_FLIGHTS]
    seen = []
    out = batch(
        {"suggestions": [
            {"item": 1, "option": 2, "reason": "Second one."},
            {"item": 2, "option": 1, "reason": "Two planes."},
            {"item": 3, "option": None, "reason": "Nothing flies there."},
        ]},
        bookings, flights, seen=seen,
    )
    assert len(seen) == 1
    assert [(s.booking_id, s.flight_nos, s.reason) for s in out] == [
        ("ONE-PLANE", ["B"], "Second one."),
        ("SPLIT", ["THREE", "ONE"], "Two planes."),
        ("NONE", [], "Nothing flies there."),
    ]
    sent = seen[0].content.decode()
    for private in ("T. Test", "ONE-PLANE", "fare_paid_usd", "loyalty_tier"):
        assert private not in sent


@pytest.mark.parametrize("answer", [
    {"item": 1, "option": 9, "reason": "Not offered."},
    {"item": 1, "option": None, "reason": "Says none, but there is one."},
    {"item": 1, "option": True, "reason": "Not a number."},
    {"item": 1, "option": 1, "reason": "  "},
    {"item": 1, "option": 1},
    {"item": 7, "option": 1, "reason": "No such booking."},
    "not an object",
])
def test_bad_answers_are_not_saved(answer):
    assert batch({"suggestions": [answer]}, [booking()], [flight("A", "2026-11-18T09:00")]) == []


def test_unreadable_batch_reply_saves_nothing():
    assert suggest_batch(SETTINGS, [booking()], [flight("A", "2026-11-18T09:00")], client=fake_openrouter("Sorry!")) == []


def test_retry_asks_the_model_for_one_booking(api, monkeypatch):
    repo = FakePageRepo([booking()], [flight("A", "2026-11-18T09:00")])
    monkeypatch.setattr("app.main.suggest_batch", lambda settings, bookings, flights: [saved(["A"], reason="Fresh reason.")])
    r = api(repo).post("/bookings/BKG-T1/suggestion", json={})
    assert r.status_code == 200 and r.json()["reason"] == "Fresh reason."


def test_retry_says_when_the_model_gave_no_usable_answer(api, monkeypatch):
    monkeypatch.setattr("app.main.suggest_batch", lambda *a: [])
    r = api(FakePageRepo([booking()], [flight("A", "2026-11-18T09:00")])).post("/bookings/BKG-T1/suggestion", json={})
    assert r.status_code == 502


def test_database_problem_is_reported_plainly(api):
    class Broken(FakePageRepo):
        def list_confirmations(self):
            raise httpx.ConnectError("down")

    r = api(Broken([], [])).get("/waiting-bookings")
    assert r.status_code == 503 and "Supabase" in r.json()["detail"]


def test_a_sit_together_note_never_moves_the_party_to_a_later_flight():
    # BKG-10050: the model once chose a flight three days later so all four could sit together.
    flights = [flight("SOON", "2026-11-18T18:20", seats=7, adjacent=3), flight("LATER", "2026-11-21T13:25", seats=4, adjacent=4)]
    family = booking(party_size=4, agent_note="Party of 4 must sit together.")
    assert batch({"suggestions": [{"item": 1, "option": 2, "reason": "Seats all four together."}]}, [family], flights) == []
    [s] = batch({"suggestions": [{"item": 1, "option": 1, "reason": "First with room."}]}, [family], flights)
    assert s.flight_nos == ["SOON"]


def test_other_websites_cannot_spend_model_calls(api):
    client = api(FakePageRepo([booking()], [flight("A", "2026-11-18T09:00")]))
    # A browser sends a bodyless POST to another site without asking first. JSON it must ask about.
    assert client.post("/bookings/BKG-T1/suggestion").status_code == 422

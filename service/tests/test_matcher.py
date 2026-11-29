from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_repository
from app.matcher import InvalidPartyComposition, suggest
from app.models import Booking, Flight


def booking(**kw) -> Booking:
    data = dict(
        booking_id="BKG-T1",
        party_size=1,
        lead_passenger_name="T. Test",
        cancelled_flight_no="WN3000",
        origin_airport="DEN",
        destination_airport="MCO",
        scheduled_departure="2026-11-16T07:00:00",
        cancellation_time="2026-11-16T03:00:00",
        fare_class="Wanna Get Away",
        fare_paid_usd=200.0,
        waiver_eligible=True,
        has_checked_bags=False,
        needs_wheelchair_assist=False,
        travels_with_infant=False,
        loyalty_tier="None",
        hotel_voucher_issued=False,
        earliest_acceptable_departure="2026-11-18T08:00:00",
    )
    data.update(kw)
    return Booking(**data)


def flight(no, dep, seats=5, adjacent=5, status="scheduled", fare=150.0, **kw) -> Flight:
    dep_dt = datetime.fromisoformat(dep)
    data = dict(
        flight_no=no,
        origin_airport="DEN",
        destination_airport="MCO",
        departure_datetime=dep_dt,
        arrival_datetime=dep_dt.replace(hour=min(dep_dt.hour + 3, 23)),
        open_seats_total=seats,
        open_seats_adjacent_max=adjacent,
        fare_class_open="Anytime",
        base_fare_usd=fare,
        flight_status=status,
        weather_risk_flag=False,
    )
    data.update(kw)
    return Flight(**data)


# ------------------------------------------------------------ Section 2 checks


def test_excludes_flights_before_earliest_acceptable_departure():
    s = suggest(booking(), [flight("A", "2026-11-18T07:59"), flight("B", "2026-11-18T08:00")])
    assert s.suggested_flight_no == "B"  # 2.4: at or after


def test_excludes_cancelled_wrong_route_and_out_of_window():
    flights = [
        flight("CXL", "2026-11-18T09:00", status="cancelled"),
        flight("ROUTE", "2026-11-18T09:00", destination_airport="BWI"),
        flight("LATE", "2026-11-24T09:00"),
        flight("OK", "2026-11-19T09:00"),
    ]
    assert suggest(booking(), flights).suggested_flight_no == "OK"


def test_skips_incomplete_rows():
    truncated = Flight(flight_no="WN1154", origin_airport="DEN", destination_airport="MCO")
    assert suggest(booking(), [truncated]).status == "no_option"


# ------------------------------------------------------------ whole party


def test_earlier_flight_wins_over_adjacent_later_flight():
    flights = [
        flight("EARLY", "2026-11-18T09:00", seats=4, adjacent=2),
        flight("LATER", "2026-11-18T15:00", seats=4, adjacent=4),
    ]
    s = suggest(booking(party_size=4), flights)
    assert s.suggested_flight_no == "EARLY"
    assert s.seating == "same_flight_not_all_adjacent"


def test_scheduled_ranks_above_delayed():
    flights = [
        flight("DELAYED", "2026-11-18T09:00", status="delayed"),
        flight("SCHED", "2026-11-18T12:00"),
    ]
    assert suggest(booking(), flights).suggested_flight_no == "SCHED"


def test_adjacency_breaks_ties():
    flights = [
        flight("SPLITSEATS", "2026-11-18T09:00", seats=4, adjacent=2),
        flight("TOGETHER", "2026-11-18T09:00", seats=4, adjacent=4),
    ]
    s = suggest(booking(party_size=4), flights)
    assert s.suggested_flight_no == "TOGETHER" and s.seating == "all_adjacent"


def test_whole_party_day_later_beats_split_same_day():
    flights = [
        flight("A", "2026-11-18T09:00", seats=2),
        flight("B", "2026-11-18T12:00", seats=2),
        flight("NEXTDAY", "2026-11-19T09:00", seats=4),
    ]
    s = suggest(booking(party_size=4), flights)
    assert s.status == "whole_party" and s.suggested_flight_no == "NEXTDAY"


# ------------------------------------------------------------------ splits


SPLIT_FLIGHTS = [
    flight("A", "2026-11-18T09:00", seats=2, adjacent=2),
    flight("B", "2026-11-18T12:00", seats=2, adjacent=2),
]


def test_split_without_counts_is_flagged_for_confirmation():
    s = suggest(booking(party_size=4), SPLIT_FLIGHTS)
    assert s.status == "split"
    assert [f.seats_assigned for f in s.flights] == [2, 2]
    assert s.split.requires_adult_minor_confirmation
    assert s.split.arrangements == []
    assert s.plan_b is None


def test_split_lists_every_safe_arrangement():
    s = suggest(booking(party_size=4), SPLIT_FLIGHTS, adults=2, minors=2)
    combos = [[(g.adults, g.minors) for g in arr] for arr in s.split.arrangements]
    assert combos == [[(1, 1), (1, 1)]]  # 2+2 seats: only one adult per flight works
    s3 = suggest(
        booking(party_size=4),
        [flight("A", "2026-11-18T09:00", seats=3), flight("B", "2026-11-18T12:00", seats=1)],
        adults=2,
        minors=2,
    )
    combos3 = [[(g.adults, g.minors) for g in arr] for arr in s3.split.arrangements]
    assert combos3 == [[(1, 2), (1, 0)]]


def test_split_refused_when_not_enough_adults():
    s = suggest(booking(party_size=4), SPLIT_FLIGHTS, adults=1, minors=3)
    assert s.status == "no_option" and s.revenue_management.required


def test_split_prefers_smallest_arrival_gap():
    flights = [
        flight("A", "2026-11-18T06:00", seats=2),
        flight("B", "2026-11-18T09:00", seats=2),
        flight("C", "2026-11-18T18:00", seats=2),
    ]
    s = suggest(booking(party_size=4, earliest_acceptable_departure="2026-11-18T05:00:00"), flights)
    assert [f.flight_no for f in s.flights] == ["A", "B"]


def test_bad_party_composition_rejected():
    with pytest.raises(InvalidPartyComposition):
        suggest(booking(party_size=3), SPLIT_FLIGHTS, adults=1, minors=1)
    with pytest.raises(InvalidPartyComposition):
        suggest(booking(party_size=3), SPLIT_FLIGHTS, adults=5)
    with pytest.raises(InvalidPartyComposition):
        suggest(booking(party_size=3), SPLIT_FLIGHTS, minors=4)


@pytest.mark.parametrize(
    "given, expected",
    [({"adults": 2}, [[(1, 1), (1, 1)]]), ({"minors": 2}, [[(1, 1), (1, 1)]])],
)
def test_missing_count_is_worked_out_from_party_size(given, expected):
    s = suggest(booking(party_size=4), SPLIT_FLIGHTS, **given)
    assert not s.split.requires_adult_minor_confirmation
    assert [[(g.adults, g.minors) for g in arr] for arr in s.split.arrangements] == expected


def test_inferred_counts_still_block_unsafe_split():
    s = suggest(booking(party_size=4), SPLIT_FLIGHTS, adults=1)  # => 3 minors
    assert s.status == "no_option"


def test_all_minors_party_can_still_fly_together():
    s = suggest(booking(party_size=2), [flight("A", "2026-11-18T09:00", seats=2)], adults=0)
    assert s.status == "whole_party"


# -------------------------------------------------------------------- fare


def test_waiver_booking_has_no_difference_and_doc_line():
    s = suggest(booking(), [flight("A", "2026-11-18T09:00", fare=999)])
    assert s.fare.fare_difference_usd == 0
    assert s.fare.documentation_line == "STORM WAIVER DEN NOV26 BKG-T1"


def test_non_waiver_difference_uses_seats_times_open_fare():
    b = booking(party_size=2, waiver_eligible=False, fare_paid_usd=300.0)
    s = suggest(b, [flight("A", "2026-11-18T09:00", fare=200)])
    assert s.fare.new_open_fare_total_usd == 400
    assert s.fare.fare_difference_usd == 100
    assert s.fare.documentation_line is None


def test_non_waiver_lower_fare_shows_no_difference():
    b = booking(waiver_eligible=False, fare_paid_usd=500.0)
    s = suggest(b, [flight("A", "2026-11-18T09:00", fare=200)])
    assert s.fare.fare_difference_usd is None


def test_request_after_23_nov_flags_revenue_management():
    s = suggest(booking(), [flight("A", "2026-11-18T09:00")], request_date=date(2026, 11, 24))
    assert s.revenue_management.required and s.revenue_management.clause == "2.5"


# --------------------------------------------------------------------- API


class FakeRepo:
    def __init__(self, bookings, flights):
        self.bookings = {b.booking_id: b for b in bookings}
        self.flights = flights

    def get_booking(self, booking_id):
        return self.bookings.get(booking_id)

    def list_bookings(self):
        return list(self.bookings.values())

    def list_flights(self, origin=None, destination=None):
        return [
            f for f in self.flights
            if (origin is None or f.origin_airport == origin)
            and (destination is None or f.destination_airport == destination)
        ]


@pytest.fixture
def client():
    repo = FakeRepo([booking(party_size=4)], SPLIT_FLIGHTS)
    app.dependency_overrides[get_repository] = lambda: repo
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_api_single_booking(client):
    r = client.get("/suggestions/BKG-T1", params={"adults": 2, "minors": 2})
    assert r.status_code == 200
    assert r.json()["suggested_flight_no"] == "A"


def test_api_404_and_422(client):
    assert client.get("/suggestions/NOPE").status_code == 404
    assert client.get("/suggestions/BKG-T1", params={"adults": 9}).status_code == 422
    assert client.get("/suggestions/BKG-T1", params={"adults": 1, "minors": 1}).status_code == 422


def test_api_infers_missing_count(client):
    r = client.get("/suggestions/BKG-T1", params={"adults": 2})
    assert r.status_code == 200
    assert r.json()["split"]["arrangements"][0][0] == {"flight_no": "A", "adults": 1, "minors": 1}


def test_api_all_bookings(client):
    r = client.get("/suggestions")
    assert r.status_code == 200 and len(r.json()) == 1

"""Rebooking rules: pick one suggested flight (or a split) for a cancelled booking.

Pure functions, no I/O. Clause numbers refer to the Storm Travel Waiver Fare
Rules Bulletin (Denver, November 2026); section numbers marked "spec" refer to
REBOOKING_SPEC.md.
"""

from __future__ import annotations

from datetime import date, datetime
from itertools import combinations
from typing import Optional

from .models import (
    Booking,
    FareOutcome,
    Flight,
    FlightOption,
    GroupComposition,
    RevenueManagementFlag,
    SplitDetail,
    Suggestion,
)

# Clause 2.1: rebooked travel departs 18 to 23 November 2026 inclusive.
WINDOW_START = date(2026, 11, 18)
WINDOW_END = date(2026, 11, 23)
# Clause 2.5: requests made after this date go to Revenue Management.
LAST_REQUEST_DATE = date(2026, 11, 23)

DOCUMENTATION_PREFIX = "STORM WAIVER DEN NOV26"
MAX_FLIGHTS_IN_SPLIT = 4
MAX_ARRANGEMENTS = 10


class InvalidPartyComposition(ValueError):
    pass


def resolve_composition(
    party_size: int, adults: Optional[int], minors: Optional[int]
) -> tuple[Optional[int], Optional[int]]:
    """Neither count given: unknown. One given: the other is party_size minus it.
    Both given: they must add up to party_size."""
    for name, value in (("adults", adults), ("minors", minors)):
        if value is not None and not 0 <= value <= party_size:
            raise InvalidPartyComposition(f"{name} must be between 0 and party_size ({party_size}).")
    if adults is None and minors is None:
        return None, None
    if adults is None:
        return party_size - minors, minors
    if minors is None:
        return adults, party_size - adults
    if adults + minors != party_size:
        raise InvalidPartyComposition(f"adults + minors must equal party_size ({party_size}).")
    return adults, minors


# ------------------------------------------------------------------ filters


def is_usable(booking: Booking, flight: Flight) -> bool:
    """Every Section 2 check for one flight against one booking."""
    if flight.departure_datetime is None or not flight.open_seats_total:
        return False  # incomplete row (e.g. WN1154) or no seats left
    return (
        flight.origin_airport == booking.origin_airport  # 2.2
        and flight.destination_airport == booking.destination_airport  # 2.2
        and WINDOW_START <= flight.departure_datetime.date() <= WINDOW_END  # 2.1
        and flight.flight_status != "cancelled"  # 2.3
        and flight.departure_datetime >= booking.earliest_acceptable_departure  # 2.4
    )


def _status_rank(flight: Flight) -> int:
    # Spec 1: scheduled flights rank above delayed ones.
    return 0 if flight.flight_status == "scheduled" else 1


def whole_party_rank(flight: Flight, party_size: int):
    """Spec 1 ranking: scheduled before delayed, then earliest departure, then
    seat closeness as the tiebreaker (all adjacent first, then larger block)."""
    adjacent = flight.open_seats_adjacent_max or 0
    return (
        _status_rank(flight),
        flight.departure_datetime,
        0 if adjacent >= party_size else 1,
        -adjacent,
    )


def whole_party_candidates(booking: Booking, flights: list[Flight]) -> list[Flight]:
    """Every flight that passes Section 2 and fits the whole party, best first."""
    party = booking.party_size
    return sorted(
        (f for f in flights if is_usable(booking, f) and (f.open_seats_total or 0) >= party),
        key=lambda f: whole_party_rank(f, party),
    )


# -------------------------------------------------------------------- split


def _allocate(flights: tuple[Flight, ...], party_size: int) -> Optional[list[int]]:
    """Fill flights in departure order. Returns seats per flight, or None if the
    combination is short of seats or carries a flight that gets nobody."""
    remaining = party_size
    seats = []
    for f in flights:
        take = min(f.open_seats_total or 0, remaining)
        seats.append(take)
        remaining -= take
    if remaining > 0 or any(s == 0 for s in seats):
        return None
    return seats


def _arrangements(
    flights: tuple[Flight, ...], seats: list[int], adults: int, minors: int
) -> list[list[GroupComposition]]:
    """Every way to place adults/minors so each flight carries at least one
    adult (spec 3: no minor travels without an adult)."""
    results: list[list[GroupComposition]] = []

    def place(i: int, adults_left: int, minors_left: int, acc: list[GroupComposition]):
        if len(results) >= MAX_ARRANGEMENTS:
            return
        if i == len(seats):
            if adults_left == 0 and minors_left == 0:
                results.append(list(acc))
            return
        groups_after = len(seats) - i - 1
        for a in range(1, seats[i] + 1):
            m = seats[i] - a
            if a > adults_left or m > minors_left:
                continue
            if adults_left - a < groups_after:  # later flights each need an adult
                continue
            acc.append(GroupComposition(flight_no=flights[i].flight_no, adults=a, minors=m))
            place(i + 1, adults_left - a, minors_left - m, acc)
            acc.pop()

    place(0, adults, minors, [])
    return results


def _arrival_gap_minutes(flights: tuple[Flight, ...]) -> int:
    arrivals = [f.arrival_datetime or f.departure_datetime for f in flights]
    return int((max(arrivals) - min(arrivals)).total_seconds() // 60)


def best_split(
    flights: list[Flight], party_size: int, adults: Optional[int], minors: Optional[int]
):
    """Spec 3: fewest flights first, then smallest gap between arrival times,
    then fewest delayed flights, then earliest final arrival. When adult/minor
    counts are known, only combinations with a safe arrangement qualify."""
    ordered = sorted(flights, key=lambda f: f.departure_datetime)
    max_k = min(MAX_FLIGHTS_IN_SPLIT, party_size, len(ordered))
    for k in range(2, max_k + 1):
        candidates = []
        for combo in combinations(ordered, k):
            seats = _allocate(combo, party_size)
            if seats is None:
                continue
            arrangements: list[list[GroupComposition]] = []
            if adults is not None and minors is not None:
                arrangements = _arrangements(combo, seats, adults, minors)
                if not arrangements:
                    continue
            key = (
                _arrival_gap_minutes(combo),
                sum(_status_rank(f) for f in combo),
                max(f.arrival_datetime or f.departure_datetime for f in combo),
            )
            candidates.append((key, combo, seats, arrangements))
        if candidates:
            candidates.sort(key=lambda c: c[0])
            _, combo, seats, arrangements = candidates[0]
            return combo, seats, arrangements
    return None


# --------------------------------------------------------------------- fare


def fare_outcome(booking: Booking, legs: list[tuple[Flight, int]]) -> FareOutcome:
    if booking.waiver_eligible:
        return FareOutcome(
            waiver_eligible=True,
            clauses=["3.1", "3.2", "3.3", "3.4", "3.6"],
            summary=(
                "Waiver applies: no fare difference either way, no change fee; "
                f"fare paid (${booking.fare_paid_usd:,.2f}) carries over and the "
                f"original {booking.fare_class} benefits are kept."
                + (" Record the documentation line on every flight in the split." if len(legs) > 1 else "")
            ),
            fare_paid_usd=booking.fare_paid_usd,
            fare_difference_usd=0.0,
            # booking_id stands in for the original confirmation number.
            documentation_line=f"{DOCUMENTATION_PREFIX} {booking.booking_id}",
        )

    # Section 4.1. fare_paid_usd is the whole party's fare, base_fare_usd is per
    # seat, so the new fare is per-seat open fare x seats on each flight.
    new_total = round(sum((f.base_fare_usd or 0) * seats for f, seats in legs), 2)
    diff = round(new_total - booking.fare_paid_usd, 2)
    owes = diff > 0
    return FareOutcome(
        waiver_eligible=False,
        clauses=["4.1", "4.4"],
        summary=(
            f"Not covered by the waiver; original {booking.fare_class} rules apply. "
            + (
                f"Fare difference of ${diff:,.2f} to collect, with the customer's yes."
                if owes
                else "New open fare is not higher than the fare paid: no difference to collect."
            )
            + " No waiver documentation line."
        ),
        fare_paid_usd=booking.fare_paid_usd,
        new_open_fare_total_usd=new_total,
        fare_difference_usd=diff if owes else None,
    )


# ------------------------------------------------------------------- main


def _option(flight: Flight, seats: int) -> FlightOption:
    return FlightOption(
        flight_no=flight.flight_no,
        departure_datetime=flight.departure_datetime,
        arrival_datetime=flight.arrival_datetime,
        flight_status=flight.flight_status or "unknown",
        seats_assigned=seats,
        open_seats_total=flight.open_seats_total or 0,
        open_seats_adjacent_max=flight.open_seats_adjacent_max or 0,
        fare_class_open=flight.fare_class_open,
        base_fare_usd=flight.base_fare_usd,
        weather_risk_flag=bool(flight.weather_risk_flag),
    )


def _flight_warnings(flights: list[Flight]) -> list[str]:
    out = []
    for f in flights:
        if f.flight_status == "delayed":
            out.append(f"{f.flight_no} is delayed: warn the customer about delay and weather.")
        elif f.weather_risk_flag:
            out.append(f"{f.flight_no} carries a weather risk flag.")
    return out


def suggest(
    booking: Booking,
    flights: list[Flight],
    adults: Optional[int] = None,
    minors: Optional[int] = None,
    request_date: Optional[date] = None,
) -> Suggestion:
    party = booking.party_size
    adults, minors = resolve_composition(party, adults, minors)
    rm_clause = "2.5" if booking.waiver_eligible else "4.3"
    warnings: list[str] = []
    if booking.onward_connection_flight_no:
        warnings.append(
            f"Onward connection {booking.onward_connection_flight_no} not checked: it is not in "
            "the availability data and no minimum connection time is set (spec open question)."
        )

    rm = RevenueManagementFlag(required=False)
    if request_date and request_date > LAST_REQUEST_DATE:
        rm = RevenueManagementFlag(
            required=True,
            clause="2.5",
            reason="Request made after 23 Nov 2026: route to Revenue Management for manual review.",
        )

    usable = [f for f in flights if is_usable(booking, f)]
    whole = whole_party_candidates(booking, flights)

    base = dict(
        booking_id=booking.booking_id,
        party_size=party,
        origin_airport=booking.origin_airport,
        destination_airport=booking.destination_airport,
        earliest_acceptable_departure=booking.earliest_acceptable_departure,
        agent_note=booking.agent_note,
    )

    # 1. Whole party on one flight (spec 3: search the full window first).
    if whole:
        best = whole[0]
        adjacent = (best.open_seats_adjacent_max or 0) >= party
        if party > 1 and not adjacent:
            warnings.append(
                f"Whole party fits on {best.flight_no} but the largest block of adjacent "
                f"seats is {best.open_seats_adjacent_max}: they will be on the same plane, "
                "not all seated together."
            )
        return Suggestion(
            **base,
            status="whole_party",
            suggested_flight_no=best.flight_no,
            seating="all_adjacent" if adjacent else "same_flight_not_all_adjacent",
            flights=[_option(best, party)],
            fare=fare_outcome(booking, [(best, party)]),
            revenue_management=rm,
            warnings=warnings + _flight_warnings([best]),
        )

    # 2. Split across flights.
    split = best_split(usable, party, adults, minors) if party > 1 else None
    if split:
        combo, seats, arrangements = split
        needs_confirmation = adults is None
        if needs_confirmation:
            warnings.append(
                "Confirm which travellers are adults and which are minors before offering this "
                "split; every flight must carry at least one adult."
                + (" Booking travels with an infant." if booking.travels_with_infant else "")
            )
        # Plan B: next whole-party flight within the 2.1 window. Whole-party
        # flights are searched first, so a split means none exists in-window.
        if not rm.required:
            rm = RevenueManagementFlag(
                required=False,
                clause=rm_clause,
                reason=(
                    "No whole-party flight in the 18-23 Nov window, so no plan B. If the "
                    "customer refuses the split, route to Revenue Management for manual review."
                ),
            )
        return Suggestion(
            **base,
            status="split",
            suggested_flight_no=combo[0].flight_no,
            seating="split",
            flights=[_option(f, s) for f, s in zip(combo, seats)],
            split=SplitDetail(
                arrival_gap_minutes=_arrival_gap_minutes(combo),
                requires_adult_minor_confirmation=needs_confirmation,
                arrangements=arrangements,
            ),
            plan_b=None,
            fare=fare_outcome(booking, list(zip(combo, seats))),
            revenue_management=rm,
            warnings=warnings + _flight_warnings(list(combo)),
        )

    # 3. Nothing usable.
    reason = "No flight or safe split meets clauses 2.1 to 2.4 for this party."
    if adults is not None and adults < 2 and party > 1:
        reason = "No single flight fits the party, and with fewer than 2 adults it cannot be split safely."
    return Suggestion(
        **base,
        status="no_option",
        suggested_flight_no=None,
        seating=None,
        flights=[],
        revenue_management=RevenueManagementFlag(
            required=True,
            clause=rm_clause,
            reason=reason + " Route to Revenue Management for manual review.",
        ),
        warnings=warnings,
    )

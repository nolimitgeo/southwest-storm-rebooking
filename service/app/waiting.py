"""The agent page's waiting list: each booking with one suggestion.

The model's saved suggestion is used only while the rules still allow it, so a
saved answer can never override a full or cancelled flight.
"""

from __future__ import annotations

from collections import Counter
from typing import Optional

from .matcher import suggest
from .models import Booking, Confirmation, Flight, SavedSuggestion, Suggestion, WaitingBooking

PAGE_STATUS = {
    "whole_party": "ready_to_confirm",
    "split": "split_party_confirm",
    "no_option": "no_option_found",
}


def without_confirmed_seats(flights: list[Flight], confirmations: list[Confirmation]) -> list[Flight]:
    """Seats agents have already confirmed no longer count as open. Which seats
    they were isn't known, so assume they came out of the largest block."""
    taken = Counter()
    for c in confirmations:
        for leg in c.flights:
            taken[leg.flight_no] += leg.seats
    out = []
    for f in flights:
        n = taken[f.flight_no]
        if n:
            total = max((f.open_seats_total or 0) - n, 0)
            adjacent = max((f.open_seats_adjacent_max or 0) - n, min(total, 1))
            f = f.model_copy(update={"open_seats_total": total, "open_seats_adjacent_max": adjacent})
        out.append(f)
    return out


def _flight_nos(s: Suggestion) -> list[str]:
    return sorted(f.flight_no for f in s.flights)


def _checks(booking: Booking, suggestion: Suggestion) -> list[str]:
    out = []
    if booking.onward_connection_flight_no and suggestion.flights:
        out.append(f"Check the connection to {booking.onward_connection_flight_no}")
    for f in suggestion.flights:
        if f.flight_status == "delayed":
            out.append(f"Tell the customer {f.flight_no} is delayed")
        elif f.weather_risk_flag:
            out.append(f"Tell the customer {f.flight_no} has a weather risk")
    if suggestion.status == "split" and booking.travels_with_infant:
        out.append("This booking travels with an infant")
    return out


def waiting_booking(booking: Booking, flights: list[Flight], saved: Optional[SavedSuggestion]) -> WaitingBooking:
    suggestion = suggest(booking, flights)
    by_model = False
    if saved:
        # Re-run the rules on the model's flights alone, so seats, fare and
        # warnings describe them and a flight that no longer qualifies drops out.
        picked = suggest(booking, [f for f in flights if f.flight_no in saved.flight_nos])
        if picked.status == suggestion.status and _flight_nos(picked) == sorted(saved.flight_nos):
            suggestion, by_model = picked, True
    return WaitingBooking(
        **booking.model_dump(
            include={
                "booking_id", "lead_passenger_name", "party_size", "origin_airport", "destination_airport",
                "earliest_acceptable_departure", "cancellation_time", "waiver_eligible", "agent_note",
            }
        ),
        suggestion_status=PAGE_STATUS[suggestion.status],
        flights=suggestion.flights,
        reason=saved.reason if by_model else None,
        suggested_by="model" if by_model else "rules",
        fare_summary=suggestion.fare.summary if suggestion.fare else None,
        fare_difference_usd=(suggestion.fare.fare_difference_usd or None) if suggestion.fare else None,
        checks=_checks(booking, suggestion),
        next_step=suggestion.revenue_management.reason,
    )

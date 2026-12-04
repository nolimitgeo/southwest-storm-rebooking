"""Data models: rows read from Supabase and the suggestion returned to agents."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel


class Booking(BaseModel):
    """One row of public.cancelled_bookings."""

    booking_id: str
    party_size: int
    lead_passenger_name: str
    cancelled_flight_no: str
    origin_airport: str
    destination_airport: str
    scheduled_departure: datetime
    cancellation_time: datetime
    fare_class: str
    fare_paid_usd: float
    waiver_eligible: bool
    onward_connection_flight_no: Optional[str] = None
    has_checked_bags: bool
    needs_wheelchair_assist: bool
    travels_with_infant: bool
    loyalty_tier: str
    hotel_voucher_issued: bool
    earliest_acceptable_departure: datetime
    agent_note: Optional[str] = None


class Flight(BaseModel):
    """One row of public.flight_seat_availability. Most fields are nullable
    because the source file's last row (WN1154) was truncated."""

    flight_no: str
    origin_airport: str
    destination_airport: str
    departure_datetime: Optional[datetime] = None
    arrival_datetime: Optional[datetime] = None
    aircraft_type: Optional[str] = None
    open_seats_total: Optional[int] = None
    open_seats_adjacent_max: Optional[int] = None
    fare_class_open: Optional[str] = None
    base_fare_usd: Optional[float] = None
    flight_status: Optional[str] = None
    weather_risk_flag: Optional[bool] = None


# ---------------------------------------------------------------- responses

SuggestionStatus = Literal["whole_party", "split", "no_option"]
Seating = Literal["all_adjacent", "same_flight_not_all_adjacent", "split"]


class FlightOption(BaseModel):
    flight_no: str
    departure_datetime: datetime
    arrival_datetime: Optional[datetime]
    flight_status: str
    seats_assigned: int
    open_seats_total: int
    open_seats_adjacent_max: int
    fare_class_open: Optional[str]
    base_fare_usd: Optional[float]
    weather_risk_flag: bool


class GroupComposition(BaseModel):
    flight_no: str
    adults: int
    minors: int


class SplitDetail(BaseModel):
    arrival_gap_minutes: int
    requires_adult_minor_confirmation: bool
    # Every safe way to place adults and minors across the flights (spec 3:
    # "when more than one safe arrangement exists, show both"). Empty when the
    # agent has not yet given adult/minor counts.
    arrangements: list[list[GroupComposition]]


class FareOutcome(BaseModel):
    waiver_eligible: bool
    clauses: list[str]
    summary: str
    fare_paid_usd: float
    new_open_fare_total_usd: Optional[float] = None
    fare_difference_usd: Optional[float] = None
    documentation_line: Optional[str] = None


class RevenueManagementFlag(BaseModel):
    required: bool
    clause: Optional[str] = None
    reason: Optional[str] = None


class Suggestion(BaseModel):
    booking_id: str
    party_size: int
    origin_airport: str
    destination_airport: str
    earliest_acceptable_departure: datetime
    status: SuggestionStatus
    # The one flight suggested for this booking. For a split, the earliest
    # flight in the split; every flight is listed in `flights`.
    suggested_flight_no: Optional[str]
    seating: Optional[Seating]
    flights: list[FlightOption]
    split: Optional[SplitDetail] = None
    plan_b: Optional[FlightOption] = None
    fare: Optional[FareOutcome] = None
    revenue_management: RevenueManagementFlag
    warnings: list[str]
    agent_note: Optional[str] = None


# -------------------------------------------------------------- agent page


class SavedSuggestion(BaseModel):
    """One row of public.rebooking_suggestions: the model's answer for a booking."""

    booking_id: str
    flight_nos: list[str]  # empty: no flight met the rules
    reason: str
    model: str


class ConfirmedSeats(BaseModel):
    flight_no: str
    seats: int


class Confirmation(BaseModel):
    """One row of public.rebooking_confirmations."""

    booking_id: str
    flights: list[ConfirmedSeats]


PageStatus = Literal["ready_to_confirm", "split_party_confirm", "no_option_found"]


class WaitingBooking(BaseModel):
    """Everything the agent page shows for one booking."""

    booking_id: str
    lead_passenger_name: str
    party_size: int
    origin_airport: str
    destination_airport: str
    earliest_acceptable_departure: datetime
    cancellation_time: datetime
    waiver_eligible: bool
    agent_note: Optional[str]
    suggestion_status: PageStatus
    flights: list[FlightOption]
    reason: Optional[str]
    # "rules" when there is no usable model answer, so the page can say so.
    suggested_by: Literal["model", "rules"]
    fare_summary: Optional[str]
    # Set only when the customer owes a difference.
    fare_difference_usd: Optional[float]
    # Short reminders of what to check or tell the customer.
    checks: list[str]
    # What to do when there is no flight, or the customer refuses a split.
    next_step: Optional[str]


class ConfirmRequest(BaseModel):
    # The flights the agent was looking at, so nothing else can be confirmed.
    flight_nos: list[str]
    adult_confirmed: bool = False
    opened_at: Optional[datetime] = None


class ConfirmResult(BaseModel):
    booking_id: str
    suggestion_status: PageStatus

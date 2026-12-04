"""FastAPI entry point for the Denver storm rebooking suggestion service.

The service suggests, and records the agent's confirmation. It never books,
holds or moves a seat (spec 2).
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from .advisor import ModelCallError, ModelSuggestion, model_suggestion, suggest_batch
from .matcher import InvalidPartyComposition, suggest
from .model_config import ModelSettings
from .models import Booking, ConfirmRequest, ConfirmResult, Suggestion, WaitingBooking
from .repository import Repository, SupabaseRepository
from .waiting import waiting_booking, without_confirmed_seats

load_dotenv()

app = FastAPI(
    title="Denver Storm Rebooking Service",
    description=(
        "Suggests one rebooking flight (or a safe split) per cancelled booking, "
        "following SPEC.md and the Storm Travel Waiver Fare Rules Bulletin."
    ),
    version="0.1.0",
)


@lru_cache
def _supabase() -> SupabaseRepository:
    return SupabaseRepository.from_env()


def get_repository() -> Repository:
    try:
        return _supabase()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def get_model_settings() -> ModelSettings:
    try:
        return ModelSettings.from_env()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.exception_handler(httpx.HTTPError)
def supabase_error(request: Request, exc: httpx.HTTPError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "Supabase could not be read. Check the connection, and that service/sql/ has been applied."},
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/suggestions", response_model=list[Suggestion])
def all_suggestions(
    request_date: Optional[date] = Query(
        None, description="Date the rebooking is requested. After 23 Nov 2026 flags Revenue Management (2.5)."
    ),
    repo: Repository = Depends(get_repository),
) -> list[Suggestion]:
    """One suggestion per booking_id. Adult/minor counts are unknown in bulk, so
    any split comes back flagged for confirmation."""
    flights = repo.list_flights()
    return [suggest(b, flights, request_date=request_date) for b in repo.list_bookings()]


@app.get("/suggestions/{booking_id}", response_model=Suggestion)
def booking_suggestion(
    booking_id: str,
    adults: Optional[int] = Query(None, ge=0, description="Adults in the party, confirmed by the agent."),
    minors: Optional[int] = Query(None, ge=0, description="Minors in the party, confirmed by the agent."),
    request_date: Optional[date] = Query(None),
    repo: Repository = Depends(get_repository),
) -> Suggestion:
    booking = repo.get_booking(booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail=f"Booking {booking_id} not found")
    flights = repo.list_flights(booking.origin_airport, booking.destination_airport)
    try:
        return suggest(booking, flights, adults=adults, minors=minors, request_date=request_date)
    except InvalidPartyComposition as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/suggestions/{booking_id}/model", response_model=ModelSuggestion)
def booking_model_suggestion(
    booking_id: str,
    adults: Optional[int] = Query(None, ge=0, description="Adults in the party, confirmed by the agent."),
    minors: Optional[int] = Query(None, ge=0, description="Minors in the party, confirmed by the agent."),
    request_date: Optional[date] = Query(None),
    repo: Repository = Depends(get_repository),
    settings: ModelSettings = Depends(get_model_settings),
) -> ModelSuggestion:
    """Asks the OpenRouter model to choose among the rule-checked whole-party
    flights and explain the choice. The model's pick is used only if it is one
    of those flights; splits and "no option" results stay with the rules."""
    booking = repo.get_booking(booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail=f"Booking {booking_id} not found")
    flights = repo.list_flights(booking.origin_airport, booking.destination_airport)
    try:
        return model_suggestion(
            settings, booking, flights, adults=adults, minors=minors, request_date=request_date
        )
    except InvalidPartyComposition as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelCallError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# -------------------------------------------------------------- agent page


def _waiting(repo: Repository, booking_id: Optional[str] = None) -> list[WaitingBooking]:
    """Bookings not yet confirmed, newest cancellation first."""
    confirmations = repo.list_confirmations()
    confirmed = {c.booking_id for c in confirmations}
    flights = without_confirmed_seats(repo.list_flights(), confirmations)
    saved = {s.booking_id: s for s in repo.list_saved_suggestions()}
    bookings = [_get_booking(repo, booking_id)] if booking_id else repo.list_bookings()
    waiting = [b for b in bookings if b.booking_id not in confirmed]
    waiting.sort(key=lambda b: b.cancellation_time, reverse=True)
    return [waiting_booking(b, flights, saved.get(b.booking_id)) for b in waiting]


def _get_booking(repo: Repository, booking_id: str) -> Booking:
    booking = repo.get_booking(booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail=f"Booking {booking_id} not found")
    return booking


def _waiting_one(repo: Repository, booking_id: str) -> WaitingBooking:
    rows = _waiting(repo, booking_id)
    if not rows:
        raise HTTPException(status_code=409, detail=f"{booking_id} was already confirmed.")
    return rows[0]


@app.get("/waiting-bookings", response_model=list[WaitingBooking])
def waiting_bookings(repo: Repository = Depends(get_repository)) -> list[WaitingBooking]:
    """Everything the agent page shows, in one response."""
    return _waiting(repo)


@app.post("/bookings/{booking_id}/suggestion", response_model=WaitingBooking)
def retry_suggestion(
    booking_id: str,
    _: dict = Body(description="Send {}. Requiring JSON stops other websites from using up model calls."),
    repo: Repository = Depends(get_repository),
    settings: ModelSettings = Depends(get_model_settings),
) -> WaitingBooking:
    """Asks the model again for one booking, when it has no usable suggestion."""
    _waiting_one(repo, booking_id)
    flights = without_confirmed_seats(repo.list_flights(), repo.list_confirmations())
    try:
        answers = suggest_batch(settings, [_get_booking(repo, booking_id)], flights)
    except ModelCallError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not answers:
        raise HTTPException(status_code=502, detail="The model gave no usable answer. Try again.")
    repo.save_suggestions(answers)
    return _waiting_one(repo, booking_id)


@app.post("/bookings/{booking_id}/confirm", response_model=ConfirmResult)
def confirm_booking(
    booking_id: str, body: ConfirmRequest, repo: Repository = Depends(get_repository)
) -> ConfirmResult:
    """Records the agent's decision. It does not book the flight."""
    row = _waiting_one(repo, booking_id)
    if sorted(body.flight_nos) != sorted(f.flight_no for f in row.flights):
        raise HTTPException(status_code=409, detail="The suggestion has changed. Check the new one before confirming.")
    if row.suggestion_status == "split_party_confirm" and not body.adult_confirmed:
        raise HTTPException(status_code=422, detail="Confirm that each flight has an adult from this party.")
    result = repo.confirm(
        booking_id=booking_id,
        status=row.suggestion_status,
        flights=[{"flight_no": f.flight_no, "seats": f.seats_assigned} for f in row.flights],
        adult_confirmed=body.adult_confirmed,
        opened_at=body.opened_at,
    )
    if result == "already_confirmed":
        raise HTTPException(status_code=409, detail=f"{booking_id} was already confirmed.")
    if result != "confirmed":
        raise HTTPException(status_code=409, detail="Seats just taken by another agent. Check the new suggestion.")
    return ConfirmResult(booking_id=booking_id, suggestion_status=row.suggestion_status)

"""FastAPI entry point for the Denver storm rebooking suggestion service.

The service only suggests. It never books, holds or moves a seat (spec 2).
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query

from .matcher import InvalidPartyComposition, suggest
from .models import Suggestion
from .repository import Repository, SupabaseRepository

load_dotenv()

app = FastAPI(
    title="Denver Storm Rebooking Service",
    description=(
        "Suggests one rebooking flight (or a safe split) per cancelled booking, "
        "following REBOOKING_SPEC.md and the Storm Travel Waiver Fare Rules Bulletin."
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

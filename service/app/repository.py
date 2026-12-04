"""Reads and writes Supabase through its REST API (PostgREST).

Bookings and flights are read-only. The service writes only the model's
suggestions, and agents' confirmations through `confirm_rebooking`, which checks
seats and saves in one step (sql/001_rebooking_page.sql). All tables have row-level security on with no policies, so the service needs
the project's secret/service-role key. Keep it server-side, in service/.env.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Optional, Protocol

import httpx

from .models import Booking, Confirmation, Flight, SavedSuggestion


class Repository(Protocol):
    def get_booking(self, booking_id: str) -> Optional[Booking]: ...
    def list_bookings(self) -> list[Booking]: ...
    def list_flights(self, origin: Optional[str] = None, destination: Optional[str] = None) -> list[Flight]: ...
    def list_saved_suggestions(self) -> list[SavedSuggestion]: ...
    def save_suggestions(self, suggestions: list[SavedSuggestion]) -> None: ...
    def list_confirmations(self) -> list[Confirmation]: ...
    def confirm(
        self, booking_id: str, status: str, flights: list[dict], adult_confirmed: bool, opened_at: Optional[datetime]
    ) -> str: ...


class SupabaseRepository:
    def __init__(self, url: str, key: str, timeout: float = 10.0):
        self._client = httpx.Client(
            base_url=url.rstrip("/") + "/rest/v1",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=timeout,
        )

    @classmethod
    def from_env(cls) -> "SupabaseRepository":
        url = os.environ.get("SUPABASE_URL")
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        if not url or not key:
            raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in service/.env")
        return cls(url, key)

    def _get(self, table: str, params: dict) -> list[dict]:
        resp = self._client.get(f"/{table}", params={"select": "*", **params})
        resp.raise_for_status()
        return resp.json()

    def get_booking(self, booking_id: str) -> Optional[Booking]:
        rows = self._get("cancelled_bookings", {"booking_id": f"eq.{booking_id}"})
        return Booking(**rows[0]) if rows else None

    def list_bookings(self) -> list[Booking]:
        rows = self._get("cancelled_bookings", {"order": "booking_id"})
        return [Booking(**r) for r in rows]

    def list_flights(self, origin: Optional[str] = None, destination: Optional[str] = None) -> list[Flight]:
        params = {"order": "departure_datetime.asc.nullslast"}
        if origin:
            params["origin_airport"] = f"eq.{origin}"
        if destination:
            params["destination_airport"] = f"eq.{destination}"
        return [Flight(**r) for r in self._get("flight_seat_availability", params)]

    def list_saved_suggestions(self) -> list[SavedSuggestion]:
        return [SavedSuggestion(**r) for r in self._get("rebooking_suggestions", {})]

    def save_suggestions(self, suggestions: list[SavedSuggestion]) -> None:
        if suggestions:
            self._client.post(
                "/rebooking_suggestions",
                json=[s.model_dump() for s in suggestions],
                headers={"Prefer": "resolution=merge-duplicates"},
            ).raise_for_status()

    def list_confirmations(self) -> list[Confirmation]:
        return [Confirmation(**r) for r in self._get("rebooking_confirmations", {})]

    def confirm(
        self, booking_id: str, status: str, flights: list[dict], adult_confirmed: bool, opened_at: Optional[datetime]
    ) -> str:
        resp = self._client.post(
            "/rpc/confirm_rebooking",
            json={
                "p_booking_id": booking_id,
                "p_status": status,
                "p_flights": flights,
                "p_adult_confirmed": adult_confirmed,
                "p_opened_at": opened_at.isoformat() if opened_at else None,
            },
        )
        resp.raise_for_status()
        return resp.json()

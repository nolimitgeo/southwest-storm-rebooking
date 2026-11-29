"""Reads the two tables from Supabase through its REST API (PostgREST).

Both tables have row-level security on with no policies, so the service needs
the project's secret/service-role key. Keep it server-side, in service/.env.
"""

from __future__ import annotations

import os
from typing import Optional, Protocol

import httpx

from .models import Booking, Flight


class Repository(Protocol):
    def get_booking(self, booking_id: str) -> Optional[Booking]: ...
    def list_bookings(self) -> list[Booking]: ...
    def list_flights(self, origin: Optional[str] = None, destination: Optional[str] = None) -> list[Flight]: ...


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

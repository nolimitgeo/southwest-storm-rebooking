"""Ask a model, through OpenRouter, to choose a rebooking flight and explain it.

The rules in matcher.py stay in charge. The model only sees flights that
already pass every Section 2 check and fit the whole party, and its choice is
accepted only if it names one of them. Otherwise the rules' pick stands.
"""

from __future__ import annotations

import json
import re
from typing import Optional

import httpx
from pydantic import BaseModel

from .matcher import whole_party_candidates
from .model_config import ModelSettings
from .models import Booking, Flight, Suggestion

MAX_CANDIDATES = 8

SYSTEM_PROMPT = """You help airline contact-center agents rebook customers whose flights were \
cancelled by the Denver snowstorm (15-18 November 2026).

You are given one cancelled booking and a list of candidate flights. Every candidate already \
passes the waiver rules: same origin and destination, departs 18-23 Nov 2026, not cancelled, \
departs at or after the booking's earliest acceptable departure, and has enough open seats for \
the whole party. They are listed best first by the rules (scheduled before delayed, then \
earliest departure, then more adjacent seats).

Choose the one flight the agent should offer. Prefer the rules' order unless the booking's \
agent_note or needs give a clear reason to pick another candidate (for example, "Land before \
9pm local", wheelchair assistance, or a party that must sit together). Never choose a flight \
that is not in the list.

Reply with only a JSON object, no other text:
{"flight_no": "<one candidate flight_no>", "explanation": "<2-3 sentences for the agent: why \
this flight, and anything to tell the customer, such as a delay, weather risk, or seats not all \
together>"}"""


class ModelChoice(BaseModel):
    model: str
    flight_no: Optional[str]
    explanation: Optional[str]
    accepted: bool
    note: Optional[str] = None


class ModelSuggestion(BaseModel):
    booking_id: str
    final_flight_no: Optional[str]
    rule_suggestion: Suggestion
    model_choice: Optional[ModelChoice]


class ModelCallError(RuntimeError):
    pass


def _booking_payload(booking: Booking) -> dict:
    # The passenger's name is left out: the model doesn't need it.
    data = booking.model_dump(mode="json", exclude={"lead_passenger_name"})
    return data


def _flight_payload(flight: Flight, party_size: int) -> dict:
    data = flight.model_dump(mode="json")
    data["whole_party_seated_together"] = (flight.open_seats_adjacent_max or 0) >= party_size
    return data


def _parse_choice(text: str) -> dict:
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        raise ValueError("no JSON object in the model's reply")
    return json.loads(match.group(0))


def ask_model(
    settings: ModelSettings,
    booking: Booking,
    candidates: list[Flight],
    client: Optional[httpx.Client] = None,
) -> dict:
    """One chat-completions call to OpenRouter. Returns the parsed JSON choice."""
    payload = {
        "model": settings.model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "booking": _booking_payload(booking),
                        "candidate_flights": [_flight_payload(f, booking.party_size) for f in candidates],
                    },
                    indent=1,
                ),
            },
        ],
    }
    http = client or httpx.Client(timeout=60.0)
    try:
        resp = http.post(
            f"{settings.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {settings.api_key}"},
            json=payload,
        )
    except httpx.HTTPError as exc:
        raise ModelCallError(f"Could not reach OpenRouter: {exc}") from exc
    if resp.status_code != 200:
        raise ModelCallError(f"OpenRouter returned {resp.status_code}: {resp.text[:300]}")
    try:
        text = resp.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ModelCallError(f"Unexpected OpenRouter response: {resp.text[:300]}") from exc
    return _parse_choice(text)


def model_suggestion(
    settings: ModelSettings,
    booking: Booking,
    flights: list[Flight],
    rule_suggestion: Suggestion,
    client: Optional[httpx.Client] = None,
) -> ModelSuggestion:
    candidates = whole_party_candidates(booking, flights)[:MAX_CANDIDATES]
    base = dict(booking_id=booking.booking_id, rule_suggestion=rule_suggestion)

    # Splits and "no option" stay with the rules: the adult/minor safety
    # checks aren't something to hand to a model.
    if not candidates:
        return ModelSuggestion(**base, final_flight_no=rule_suggestion.suggested_flight_no, model_choice=None)

    try:
        choice = ask_model(settings, booking, candidates, client)
    except ValueError as exc:
        return ModelSuggestion(
            **base,
            final_flight_no=rule_suggestion.suggested_flight_no,
            model_choice=ModelChoice(
                model=settings.model, flight_no=None, explanation=None, accepted=False,
                note=f"Model reply could not be read ({exc}); using the rules' pick.",
            ),
        )

    flight_no = choice.get("flight_no")
    valid = {f.flight_no for f in candidates}
    accepted = flight_no in valid
    return ModelSuggestion(
        **base,
        final_flight_no=flight_no if accepted else rule_suggestion.suggested_flight_no,
        model_choice=ModelChoice(
            model=settings.model,
            flight_no=flight_no,
            explanation=choice.get("explanation"),
            accepted=accepted,
            note=None if accepted else f"{flight_no} is not one of the rule-checked flights; using the rules' pick.",
        ),
    )

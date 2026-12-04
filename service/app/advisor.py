"""Ask a model, through OpenRouter, to choose a rebooking flight and explain it.

The rules in matcher.py stay in charge. The model only sees flights that
already pass every Section 2 check and fit the whole party, and its choice is
accepted only if it names one of them. Otherwise the rules' pick stands.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Optional

import httpx
from pydantic import BaseModel

from .matcher import suggest, whole_party_candidates
from .model_config import ModelSettings
from .models import Booking, Flight, SavedSuggestion, Suggestion

MAX_CANDIDATES = 8

FACT_RULES = """Only state facts that appear in the booking or candidate data. In particular:
- Onward connections are not checked: the connecting flight's times are not in the data. If \
the booking has an onward_connection_flight_no, never say the connection works or is likely to \
work. Tell the agent to check the connection before offering the flight.
- Fares and fare differences are worked out separately by the service. Do not mention fare \
amounts, fare differences, or what the waiver covers.

Write the explanation for the agent, not the customer: refer to "the customer" or "the party", \
never "you".

"""

SYSTEM_PROMPT = """You help airline contact-center agents rebook customers whose flights were \
cancelled by the Denver snowstorm (15-18 November 2026).

You are given one cancelled booking and a list of candidate flights. Every candidate already \
passes the waiver rules: same origin and destination, departs 18-23 Nov 2026, not cancelled, \
departs at or after the booking's earliest acceptable departure, and has enough open seats for \
the whole party. They are listed best first by the rules (scheduled before delayed, then \
earliest departure, then more adjacent seats).

Choose the one flight the agent should offer. Prefer the rules' order. Pick a later candidate \
only when the first one breaks a hard constraint stated in the booking's agent_note or needs \
(for example, it lands after a "Land before 9pm local" deadline). Never choose a flight that is \
not in the list.

Seating together is not a reason to choose a later flight: the policy is that the earlier \
flight wins and adjacent seats only break ties between otherwise equal flights. If the party \
can't all sit together on the chosen flight, say so in the explanation so the agent can tell \
the customer.

""" + FACT_RULES + """\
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
    # The suggestion to act on: fare, warnings and seating for final_flight_no.
    final_suggestion: Suggestion
    rule_suggestion: Suggestion
    model_choice: Optional[ModelChoice]


class ModelCallError(RuntimeError):
    pass


# Only what the model needs to choose a flight. Names, booking and
# confirmation ids, fares paid and loyalty tier are never sent.
BOOKING_FIELDS_FOR_MODEL = (
    "party_size",
    "origin_airport",
    "destination_airport",
    "earliest_acceptable_departure",
    "fare_class",
    "waiver_eligible",
    "has_checked_bags",
    "needs_wheelchair_assist",
    "travels_with_infant",
    "onward_connection_flight_no",
    "agent_note",
)


def _booking_payload(booking: Booking) -> dict:
    return booking.model_dump(mode="json", include=set(BOOKING_FIELDS_FOR_MODEL))


def _flight_payload(flight: Flight, party_size: int) -> dict:
    data = flight.model_dump(mode="json")
    data["whole_party_seated_together"] = (flight.open_seats_adjacent_max or 0) >= party_size
    return data


def _parse_choice(text: str) -> dict:
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        raise ValueError("no JSON object in the model's reply")
    return json.loads(match.group(0))


def _ask(settings: ModelSettings, prompt: str, data: dict, client: Optional[httpx.Client], timeout: float) -> dict:
    """One chat-completions call to OpenRouter. Returns the parsed JSON reply."""
    payload = {
        "model": settings.model,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(data, indent=1)},
        ],
    }
    http = client or httpx.Client(timeout=timeout)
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


def ask_model(
    settings: ModelSettings,
    booking: Booking,
    candidates: list[Flight],
    client: Optional[httpx.Client] = None,
) -> dict:
    data = {
        "booking": _booking_payload(booking),
        "candidate_flights": [_flight_payload(f, booking.party_size) for f in candidates],
    }
    return _ask(settings, SYSTEM_PROMPT, data, client, timeout=60.0)


def model_suggestion(
    settings: ModelSettings,
    booking: Booking,
    flights: list[Flight],
    adults: Optional[int] = None,
    minors: Optional[int] = None,
    request_date: Optional[date] = None,
    client: Optional[httpx.Client] = None,
) -> ModelSuggestion:
    rules = suggest(booking, flights, adults=adults, minors=minors, request_date=request_date)
    candidates = whole_party_candidates(booking, flights)[:MAX_CANDIDATES]

    def result(final: Suggestion, choice: Optional[ModelChoice]) -> ModelSuggestion:
        return ModelSuggestion(
            booking_id=booking.booking_id,
            final_flight_no=final.suggested_flight_no,
            final_suggestion=final,
            rule_suggestion=rules,
            model_choice=choice,
        )

    # Splits and "no option" stay with the rules: the adult/minor safety
    # checks aren't something to hand to a model.
    if not candidates:
        return result(rules, None)

    try:
        choice = ask_model(settings, booking, candidates, client)
    except ValueError as exc:
        return result(
            rules,
            ModelChoice(
                model=settings.model, flight_no=None, explanation=None, accepted=False,
                note=f"Model reply could not be read ({exc}); using the rules' pick.",
            ),
        )

    flight_no = choice.get("flight_no")
    chosen = next((f for f in candidates if f.flight_no == flight_no), None)
    accepted = chosen is not None
    # Re-run the rules on the chosen flight alone, so the fare outcome,
    # warnings and seating all describe the flight the agent will offer.
    final = (
        suggest(booking, [chosen], adults=adults, minors=minors, request_date=request_date)
        if accepted
        else rules
    )
    return result(
        final,
        ModelChoice(
            model=settings.model,
            flight_no=flight_no,
            explanation=choice.get("explanation"),
            accepted=accepted,
            note=None if accepted else f"{flight_no} is not one of the rule-checked flights; using the rules' pick.",
        ),
    )


# ------------------------------------------------- suggestions for the agent page

BATCH_SIZE = 10

BATCH_PROMPT = """You help airline contact-center agents rebook customers whose flights were \
cancelled by the Denver snowstorm (15-18 November 2026).

You are given several cancelled bookings. Each has a list of options that already pass every \
rebooking rule, best first. Treat each booking on its own.

- Usually an option is one flight with room for the whole party. Prefer the first option. Pick a \
later one only when the first breaks a hard constraint in the booking's agent_note or needs. \
Sitting together is never a reason to pick a later flight.
- If the option has two or more flights, no single flight has enough seats, so the party is split. \
Pick it, and say how many passengers go on each flight.
- If there are no options, no flight met the rules. Use null for the option and say so plainly.
- Only use null when the list of options is empty, even if a note says the party must sit together.

""" + FACT_RULES + """\
The agent reads the reason while on the phone. Say it the way a colleague would, for example "First \
flight out with room for all four. Only three seats are side by side, so one person sits apart." \
Don't repeat dates, times or airports, which are already on screen. Never mention options, \
items, rules, policies or these instructions.

Reply with only a JSON object, no other text, with one entry per booking:
{"suggestions": [{"item": <item number>, "option": <option number or null>, "reason": "<1-2 short \
sentences for the agent: why this option, and anything to tell the customer>"}]}"""


def _options(booking: Booking, flights: list[Flight]) -> list[list[tuple[Flight, int]]]:
    """What the rules allow for a booking: (flight, passengers) pairs per option."""
    whole = whole_party_candidates(booking, flights)[:MAX_CANDIDATES]
    if "sit together" in (booking.agent_note or "").lower():
        whole = whole[:1]  # the earliest flight with room wins, so there is nothing to choose
    if whole:
        return [[(f, booking.party_size)] for f in whole]
    by_no = {f.flight_no: f for f in flights}
    split = suggest(booking, flights).flights
    return [[(by_no[f.flight_no], f.seats_assigned) for f in split]] if split else []


def suggest_batch(
    settings: ModelSettings,
    bookings: list[Booking],
    flights: list[Flight],
    client: Optional[httpx.Client] = None,
) -> list[SavedSuggestion]:
    """One OpenRouter call for several bookings. Returns only the answers that name
    an option the rules allow and give a reason."""
    options = [_options(b, flights) for b in bookings]
    data = {
        "bookings": [
            {
                "item": i,
                "booking": _booking_payload(b),
                "options": [
                    {
                        "option": n,
                        "flights": [
                            {
                                "passengers": seats,
                                "seated_together": (f.open_seats_adjacent_max or 0) >= seats,
                                **f.model_dump(mode="json"),
                            }
                            for f, seats in legs
                        ],
                    }
                    for n, legs in enumerate(opts, 1)
                ],
            }
            for i, (b, opts) in enumerate(zip(bookings, options), 1)
        ]
    }
    try:
        reply = _ask(settings, BATCH_PROMPT, data, client, timeout=240.0)
    except ValueError:
        return []

    answers = reply.get("suggestions")
    by_item = {
        a["item"]: a
        for a in (answers if isinstance(answers, list) else [])
        if isinstance(a, dict) and isinstance(a.get("item"), int)
    }
    saved = []
    for i, (booking, opts) in enumerate(zip(bookings, options), 1):
        answer = by_item.get(i, {})
        option, reason = answer.get("option"), answer.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            continue
        if not opts and option is None:
            legs = []
        elif type(option) is int and 1 <= option <= len(opts):
            legs = opts[option - 1]
        else:
            continue
        saved.append(
            SavedSuggestion(
                booking_id=booking.booking_id,
                flight_nos=[f.flight_no for f, _ in legs],
                reason=reason.strip(),
                model=settings.model,
            )
        )
    return saved

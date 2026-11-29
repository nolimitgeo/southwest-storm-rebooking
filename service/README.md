# Denver Storm Rebooking Service

FastAPI service that reads `cancelled_bookings` and `flight_seat_availability` from Supabase and suggests one rebooking flight per `booking_id`, following [REBOOKING_SPEC.md](../REBOOKING_SPEC.md) and the Storm Travel Waiver Fare Rules Bulletin. It only suggests. It never books, holds or moves a seat.

> **Confirm step (later stage, React page):** two agents can be shown the same last seats, so Confirm must re-check open seats before it writes anything. The check and the write should be one operation, for example `update ... set open_seats_total = open_seats_total - n where flight_no = :flight and open_seats_total >= n`, so the second agent gets "seats just taken" instead of overbooking. All flights in a split should be confirmed in one transaction.

## Run

```bash
cd service
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # then paste the Supabase secret (service_role) key
.venv/bin/uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API docs. Both tables have row-level security turned on, so the service needs the secret key. Keep that key server-side only.

`.env` holds two groups of settings:
- **Supabase:** `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`.
- **Model, through OpenRouter:** `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`, read by `app/model_config.py`. It raises a clear error if either one is missing.
  - This project uses `nvidia/nemotron-3-ultra-550b-a55b:free` (NVIDIA Nemotron 3 Ultra, free tier).
  - Free models on OpenRouter have tight rate limits. Rate-limit errors come back from the endpoint as 502.
  - The provider may log prompts sent to free models, which is fine for this mock data.

How this service was requested from Claude Code, including the prompt and the clarifying Q&A, is in [BUILD_PROMPT.md](../BUILD_PROMPT.md).

The `.env` can sit in `service/` or at the repo root. The service loads the first one it finds, walking up from `service/app/`.

This project doesn't automatically grant table access to API roles. `service_role` has read-only access through the migration `grant_service_role_read_rebooking_tables`. Any new table the service reads needs the same `grant select ... to service_role`.

## Endpoints

| Method | Path | Returns |
|---|---|---|
| GET | `/health` | `{"status": "ok"}` |
| GET | `/suggestions?request_date=` | One suggestion for every booking |
| GET | `/suggestions/{booking_id}?adults=&minors=&request_date=` | Suggestion for one booking |
| GET | `/suggestions/{booking_id}/model?adults=&minors=&request_date=` | The rules' suggestion plus the OpenRouter model's choice and explanation |

**How the model endpoint works:**
- The rules pick which flights are allowed: every Section 2 check, and enough seats for the whole party.
- The model is shown at most 8 of those flights, best first, and chooses one with a short explanation for the agent. It can use the booking's `agent_note` and needs, such as "Land before 9pm local".
- Its choice is used only if it names one of those flights. Otherwise, or if its reply can't be read, `final_flight_no` falls back to the rules' pick and `model_choice.note` says why.
- `final_suggestion` is the one to act on. When the model's pick is accepted, the rules run again on that flight, so its fare outcome, warnings and seating describe the flight actually offered. `rule_suggestion` is the rules' own pick, kept for comparison.
- Splits and "no option" results stay with the rules, so the adult/minor safety check never depends on the model.
- Only the booking fields listed in `BOOKING_FIELDS_FOR_MODEL` (`app/advisor.py`) are sent: party size, route, earliest departure, fare class, waiver flag, needs and the agent note. Names, booking ids, fares paid and loyalty tier never leave the service. The agent note is sent because it carries constraints like "Land before 9pm local", so agents shouldn't put personal details in it.
- If the OpenRouter settings are missing, the endpoint returns 503 naming the missing setting. If OpenRouter itself fails, it returns 502.

`adults` and `minors` are optional:
- If you give only one, the service works out the other from `party_size`. For example, `?adults=1` on a party of 4 means 3 minors.
- If you give both, they must add up to `party_size`.
- Each count must be between 0 and `party_size`.

## How a flight is chosen

1. **Usable flights** (bulletin §2): same origin and destination (2.2), departing 18 to 23 Nov (2.1), not cancelled (2.3), departing at or after `earliest_acceptable_departure` (2.4), with open seats.
2. **Whole party on one flight first**, across the whole window: `open_seats_total >= party_size`. Ranked scheduled before delayed, then earliest departure. Adjacent seating only breaks ties. `seating` is `all_adjacent` when `open_seats_adjacent_max >= party_size`, otherwise `same_flight_not_all_adjacent`.
3. **Split** only when no single flight fits the whole party. Uses the fewest flights possible, then the smallest gap between arrival times. Every flight must carry at least one adult:
   - with `adults` and `minors` given, only safe splits are returned, and `split.arrangements` lists every safe way to seat them;
   - without them, the split is flagged `requires_adult_minor_confirmation`.

   Plan B (the next whole-party flight) is only offered inside the waiver window. A split already means none exists there, so the response flags Revenue Management instead.
4. **No option**: `revenue_management.required = true`, with clause 2.5 (waiver bookings) or 4.3 (non-waiver bookings).

## Fare

- **Waiver bookings**: no fare difference and no change fee. The response includes the line `STORM WAIVER DEN NOV26 <booking_id>`.
- **Non-waiver bookings**: the difference is (open fare per seat × seats) minus `fare_paid_usd`. It's shown only when above zero.

## Assumptions to confirm

- `fare_paid_usd` is the whole party's fare and `base_fare_usd` is per seat. The data supports this: for example, a party of 4 paid $1,096.80.
- `booking_id` stands in for the original confirmation number in the documentation line.
- Onward connections aren't checked. Those flights aren't in the availability table, and the bulletin sets no minimum connection time.
- Each booking is matched independently against the current open seats. Suggestions don't reserve seats from one another.
- `request_date` is optional. Pass it to apply the rule that requests made after 23 Nov go to Revenue Management (2.5).

## Tests

```bash
.venv/bin/python -m pytest -q
```

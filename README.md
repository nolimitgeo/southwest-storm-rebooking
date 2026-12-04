# Southwest storm rebooking

One screen where contact-center agents see every booking still waiting after the Denver storm, see one suggested rebooking for each, and click Confirm. Confirm records the agent's decision. The flight is booked in Southwest's own systems.

| What | Where |
|---|---|
| Minutes readout | [Denver Storm Rebooking: Call Time Readout](https://docs.google.com/document/d/1CNmBrNdmAKT6NqJymQsOksX5v_0fk21W226QUyftrb8/edit) (Google Doc) |
| Rules the suggestions follow | [SPEC.md](SPEC.md) |
| Acceptance criteria | [Agent Rebooking Page Handoff Acceptance Criteria](<Agent Rebooking Page Handoff Acceptance Criteria.md>) |
| Rebooking service (FastAPI) | [service/](service/README.md) |
| Agent page (React) | [web/](web/) |
| How it was built with Claude Code | [BUILD_PROMPT.md](BUILD_PROMPT.md) |

## The page

**A family of four, confirmed and labelled `split_party_confirm`:**

![The agent page after confirming the test family of four, labelled split_party_confirm](docs/split-party-confirm.png)

**The same booking before Confirm.** Three people, including the lead passenger, sit together on one flight. The fourth takes another flight:

![The test family of four opened, showing both flights, the seats on each, the waiver status and the adult tick box](docs/split-party-open.png)

This is test data. No real booking needs a split, so `TEST-SPLIT` and `TEST-NOFLIGHT` show the split and no-flight cases.

**Known difference from the written criteria:** the criteria say a party of 4 must be split when its best flight has only 3 seats side by side. BKG-10050 is the one real booking like that. The page keeps that family together on WN1028, which has 7 open seats, because the rule agreed with Priya is to split only when no single plane has enough seats.

## Run it locally

You need Python 3.12, Node 20 or later, and these four values in `service/.env`. Never commit that file. The page itself needs no values.

| Value | For |
|---|---|
| `SUPABASE_URL` | Supabase connection |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase connection |
| `OPENROUTER_API_KEY` | Model calls |
| `OPENROUTER_MODEL` | OpenRouter model id |

**1. Once per Supabase project:**
- Load the bookings and seat availability files from [spreadsheets/](spreadsheets/) into tables named `cancelled_bookings` and `flight_seat_availability`.
- In the SQL editor, run `grant select on cancelled_bookings, flight_seat_availability to service_role;`
- Then run [001_rebooking_page.sql](service/sql/001_rebooking_page.sql) and [002_test_data.sql](service/sql/002_test_data.sql).

**2. Set up the service.** Fill in the four values in `service/.env` after the last command:

```bash
cd service
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env
```

**3. Start the service:**

```bash
.venv/bin/python -m app.prepare_suggestions   # first time only: asks the model about every booking, about 20 minutes
.venv/bin/uvicorn app.main:app
```

**4. Start the page** in a second terminal, then open http://localhost:5173:

```bash
cd web
npm install
npm run dev
```

## Tests

```bash
(cd service && .venv/bin/python -m pytest -q)
(cd web && npx playwright install chromium && npm test)
```

The tests need no keys and no running service.

## Timed run

The clock for a booking runs from when the agent first opens it to when they click Confirm. Both times are saved. To list them, run this in the Supabase SQL editor:

```sql
select booking_id, suggestion_status, round(extract(epoch from confirmed_at - opened_at) / 60, 1) as minutes
from rebooking_confirmations order by confirmed_at;
```

A confirmed booking stays off the list. To clear practice confirmations and bring those bookings back, run `delete from rebooking_confirmations;`

## Working with Claude Code

**Key instruction for the page:**

> build the page on top of the rebooking service. That way the agent can see everything that they need within the acceptance criteria, as in like the waiting bookings, suggesting a new flight. One click is all it should take for rebooking a customer.

**A change made to its output:** Claude Code proposed splitting BKG-10050, a family of four, across two flights because their best flight has only 3 seats side by side. That was rejected: the flight has 7 open seats, so the family stays on one plane.

**Choices made along the way:**

| Question | Choice |
|---|---|
| When is a family split? | "If one plane has enough open seats for everyone, even scattered, keep the family on that plane." |
| The fourth passenger flies alone. Are they an adult? | The agent ticks a box, on splits only. Every other booking is one click. |
| No real booking needs a split or lacks a flight. How are those cases shown? | Labelled test bookings. |
| How is the page tested? | Test-driven development, with Playwright for end-to-end tests. |
| Where do keys live? | "absolutely no secrets anywhere in the repo." Only the service reads them, from `service/.env`. |
| The first design had too much text for a new agent. What replaces it? | Option A of two mockups: a calm list with icons, color and details on click. |

The prompts, questions and decisions are in [BUILD_PROMPT.md](BUILD_PROMPT.md).

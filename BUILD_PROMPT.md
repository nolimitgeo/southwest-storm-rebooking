# Build prompt: Denver storm rebooking service

These are the prompts used with Claude Code to build `service/`, so anyone can see how the service was requested, or rebuild it the same way. The user's own messages are quoted word for word. The clarifying questions Claude asked, and the answers given, follow the prompt.

**Inputs the prompt relies on:** `REBOOKING_SPEC.md`, the *Storm Travel Waiver Fare Rules Bulletin* PDF, and the Supabase tables `cancelled_bookings` and `flight_seat_availability`. Those two tables were loaded earlier in the same session from the CSVs in `spreadsheets/`.

## 1. The original prompt

> Using the rebooking spec and that saying, what the software must do, I want you to build a fast API service In the service folder created in our repo that reads the cancelled tables and flight availability tables in Supabase Follows the following on Notion that I'll describe below.
>
> The checks that we have to do is we have to check for the earliest acceptable departure. It has to be within that window as well as the day. So the earliest acceptable time of the departure when we're looking in the flight availability has to be on or after. Basically, it has to be within that window. If it is, we can use those flights in determining the open seats, the open seats adjacent.
>
> Using greater than or equal to and comparisons essentially, we can look at the party size of the booking ID we're referring to. If they have a booking size of four, we can do a lot of things. If everything looks good for one flight and they can be adjacent altogether, good. If they can't all be adjacent in the flight but they can be split within the same flight because the total max is greater than or equal to their party size, then we can go ahead and do that within the same plane. If not, we would have to split up on different planes departing.
>
> That's when we can consider maybe sending someone on a later flight if we have one available or if it's within the Waiver Bulletin window, maybe on a day‑later flight, if there's nothing available. We always want to check for adult and child passengers, as our booking spec already says—that's really important. Using those comparisons, we can find a flight that matches or multiple flights depending on what goes on.
>
> Ask me any questions if there's anything that stands out that hasn't been considered, and I'll see if I can answer them.
>
> Important: For each booking_id, we want to return one suggested booking_id for that airplane in the availability, and then the code should be written in the service folder within our GitHub, or not our GitHub repo, but our repo, our local repo.

## 2. Clarifying questions before the build

Claude read the spec, the bulletin and the Supabase data, then asked four questions. Each answer is shown with the options that were offered.

### Q1. Adults and minors

**Question:** The Supabase data has no adult/child count per booking. It has only `party_size`, `travels_with_infant` and free-text notes such as "Two children in party of 4". How should the service handle the "no minor travels without an adult" rule when a party has to go on separate flights?

| Option | Description |
|---|---|
| **Optional adults/minors input (Recommended)** ✅ | The API takes optional adult and minor counts from the agent. Splits are checked so every flight has an adult. Without the counts, the split is flagged "confirm adults vs minors before booking". |
| Require counts before splitting | Without the counts, never suggest a split. |
| Treat everyone as adults | Ignore minors. Not recommended. |

**Answer:** Optional adults/minors input.

### Q2. Split output

**Question:** You want one suggested flight per booking_id. When no single flight can take the whole party, what should the service return?

| Option | Description |
|---|---|
| Split plan + whole-party plan B (Recommended) | The split flights with seat counts, plus the next flight that fits the whole party, even if it's later. |
| Only the single best flight | Always exactly one flight number, or "none". |

**Answer (custom):** "Split plan + whole party plan B IF that next later flight is within the waiver window"

### Q3. Seat contention between bookings

**Question:** Many bookings compete for the same open seats. Should suggestions account for that?

| Option | Description |
|---|---|
| **Independent per booking (Recommended)** ✅ | Each booking is matched against the current open seats as if it were the only caller. The assistant never holds seats. |
| Allocate across all bookings | Seats are handed out one booking after another, so no two suggestions share a seat. |

**Answer:** Independent per booking.

### Q4. Ranking

**Question:** Among flights that fit the whole party, which wins: an earlier flight where they're not all adjacent, or a later flight where they all sit together?

| Option | Description |
|---|---|
| **Earlier flight wins (Recommended)** ✅ | Follows the spec: scheduled before delayed, then earliest departure. Adjacent seats only break ties. |
| Adjacent seating wins | Prefer a flight where everyone sits together, even if it departs later. |

**Answer:** Earlier flight wins.

## 3. Follow-up prompts

**Working out a missing adult or minor count.** Claude explained that a request giving only `adults` was rejected. The user replied:

> Yes if it does not break any other edge cases. We can work out the msising number itself

**The Confirm step and seat races.** The user asked:

> One thing to cover is that two agents could confirm onto the same last seats, so your Confirm step should re-check open seats before it writes anything. Does your Claude Code build do that re-check?

Claude explained that the service has no Confirm step and never writes. The user then said:

> You're right, and I got that wrong earlier. Confirm belongs to the React page in a later stage, so a read-only suggestion service is correct here, and keeping it away from writes fits the spec. Put a line in your README that the Confirm step must re-check open seats before it writes.
>
> Work is ready so push to Github
>
> (btw this is a mock project so no worries about RLS right now)

**Model settings.** After review feedback that there was nowhere for a model key, the user said:

> Were using OpenRouter by the way

Claude added the settings and noted that no endpoint called the model yet, then asked whether to add one. The user answered:

> Yes, add it

Choosing the model:

> For this project we'll be trying out Nemotron-3Ultra
>
> nvidia/nemotron-3-ultra-550b-a55b:free

A live check on four bookings worked, but one explanation claimed an onward connection would work, and the service never checks connections. Claude proposed tightening the model's prompt. The user answered:

> Yes, tighten it

## 4. Decisions made during the build

| Topic | What came up | Decision |
|---|---|---|
| Plan B vs the spec | Spec §3 searches for a whole-party flight across the whole 18–23 Nov window before suggesting any split. So when a split happens, no in-window plan B can exist. | Plan B is empty for splits. The response flags Revenue Management (2.5 / 4.3) instead. |
| Fare difference | `fare_paid_usd` is the whole party's fare, while `base_fare_usd` is per seat. | Compare open fare × seats against `fare_paid_usd`. Listed as an assumption to confirm. |
| Missing adult or minor count | At first the API rejected a request with only one of the two counts. | The missing count is worked out from `party_size`. Impossible combinations are still rejected. |
| Confirm and seat races | Two agents could be shown the same last seats. | The service stays read-only. The README says the later Confirm step must re-check open seats in one guarded write. |
| Supabase access | The secret key needed read access to both tables. | Read-only access granted to `service_role`. RLS is not a concern for this mock project. |
| Model settings | The service needed a place for a model key. | `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` added to `service/.env.example`, and read by `app/model_config.py`, which raises a clear error when either is missing. |
| Asking the model | The service had to be able to ask a model for a rebooking, without letting it break the waiver rules. | `GET /suggestions/{booking_id}/model`: the model chooses among the flights that already pass the rules, and explains its choice. A choice outside that list is rejected in favour of the rules' pick. Splits stay with the rules. An automated security review then found two gaps: the fare and warnings described the rules' flight even when the model picked another, and too much booking data was sent. Now the rules re-run on the model's flight to produce `final_suggestion`, and only an allowlist of booking fields is sent. |
| Model prompt, after live testing | On Nemotron 3 Ultra, one explanation claimed an onward connection would work. A re-test then showed the model picking a delayed flight a day later so a party could sit together, which goes against the Q4 answer. | The prompt now says: state only facts in the data; never vouch for connections, and tell the agent to verify them; leave fares to the service; write for the agent. Seating together is never a reason to choose a later flight, so the model follows the Q4 ranking and flags seating for the agent. Re-tested live on 5 bookings. |
| Security review | An automated review flagged that the API has no login. | Accepted for now, since the service runs only on localhost. Login is needed before any shared deployment. |

## 5. Result

- 38 tests pass. The model endpoint's tests use a fake OpenRouter.
- A live run against Supabase gives one whole-party suggestion for each of the 140 bookings, matching an offline run over the CSVs.
- Pull request: nolimitgeo/southwest-storm-rebooking#1

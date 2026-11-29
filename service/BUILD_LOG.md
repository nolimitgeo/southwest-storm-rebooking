# How this service was built with Claude Code

This log records the prompt that started the build, the questions Claude asked before writing code, and the decisions made along the way.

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

Claude read `REBOOKING_SPEC.md`, the waiver bulletin and the Supabase data, then asked four questions. Each answer is shown with the options that were offered.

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

**Answer (custom):** "Split plan + whole party plan B **IF** that next later flight is within the waiver window."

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

## 3. Decisions made during and after the build

| Topic | What came up | Decision |
|---|---|---|
| Plan B vs the spec | Spec §3 searches for a whole-party flight across the whole 18–23 Nov window before suggesting any split. So when a split happens, no in-window plan B can exist. | Plan B is empty for splits. The response flags Revenue Management (2.5 / 4.3) instead. |
| Fare difference | `fare_paid_usd` is the whole party's fare, while `base_fare_usd` is per seat. | Compare open fare × seats against `fare_paid_usd`. Listed as an assumption to confirm. |
| Missing adult or minor count | At first the API rejected a request that gave only one of the two counts. | Changed at the user's request: the missing count is worked out from `party_size`, and impossible combinations are still rejected. |
| Two agents confirming the same last seats | The user asked whether the build re-checks seats before writing. | The service is read-only by design. Confirm belongs to the later React page and must re-check open seats in one guarded write. This is noted in the README. |
| Supabase access | The secret key needed read access to both tables. | Read-only access granted to `service_role`. The user confirmed RLS is not a concern for this mock project. |
| Security review | An automated review flagged that the API has no login. | Accepted for now, since the service runs only on localhost. Login is needed before any shared deployment. |

## 4. Result

- 24 tests pass.
- A live run against Supabase gives one whole-party suggestion for each of the 140 bookings, matching an offline run over the CSVs.
- Pull request: nolimitgeo/southwest-storm-rebooking#1

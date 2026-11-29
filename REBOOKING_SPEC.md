# Denver Storm Rebooking Assistant: Spec

**Purpose.** Help agents on a live call rebook customers whose flights were cancelled by the Denver snowstorm (15 to 18 November 2026). The assistant searches, checks the rules and suggests. The agent decides, confirms with the customer, books, and stays accountable. The rules source is the *Storm Travel Waiver Fare Rules Bulletin* (15 Nov 2026), cited below by clause.

**Why.** Find Open Flights, Check Waiver Rules and Reseat Party take 74% of logged handle time: 5.4, 3.0 and 2.2 minutes per call across 55 calls. These averages are the baselines to measure against.

## 1. What the assistant suggests on its own

- **Open flights for the whole party.** Each flight must have enough open seats for the party, keep the original origin and destination (2.2), depart 18 to 23 Nov (2.1), not be cancelled (2.3), depart at or after `earliest_acceptable_departure` (2.4), and arrive in time for any onward connection.
- **Ranking.** Flights that fit the whole party come first. Scheduled flights rank above delayed ones. Delayed flights stay in the list with a delay and weather warning. Within each group, earlier departure ranks first, and seat closeness breaks ties.
- **Waiver status up front.** The assistant shows `waiver_eligible` with the clause that applies, so the agent doesn't have to open the waiver page.
- **Fare difference** for `waiver_eligible = false` bookings (Section 4).
- **Revenue Management flag** for any request covered by 2.5 or 4.3, with the clause shown.

## 2. What the agent confirms

- The agent books every seat. The assistant never books, holds or moves a seat.
- The agent tells the customer the fare outcome and gets a yes before rebooking.
- Before any split is suggested, the agent confirms with the caller which travellers are adults and which are minors.
- The agent handles all routing to Revenue Management, a lead or a supervisor. The assistant shows the route but never does the routing itself.
- Neither the agent nor the assistant re-assesses eligibility. The flag is the decision (1.4).

## 3. Split parties

- **Together means the same flight.** Seats close to each other only improve a flight's rank.
- **Search whole-party flights first**, across the full window. Suggest a split only when no single flight meets the customer's needs.
- **Split options** keep the same destination and are sorted by the gap between arrival times. Every flight used must meet Section 2 (3.5).
- **No minor travels without an adult.** When more than one safe arrangement exists (for example, 1 adult with 2 kids plus 1 adult, or 1 adult and 1 kid on each flight), show both.
- **The customer decides.** If they refuse a split, the assistant shows the next flight with room for the whole party as plan B, even if it is later. If that flight is after 23 Nov, the assistant flags the Revenue Management route (2.5).
- **No charge for splitting.** Waiver-eligible members each keep the treatment in 3.1 to 3.4.

## 4. Fare rules

| Booking | Assistant shows | Agent does |
|---|---|---|
| `waiver_eligible = true` | No fare difference in either direction and no change fee (3.1, 3.4). `fare_paid_usd` carries over (3.2). Original fare-class benefits are kept (3.3). | Tells the customer the outcome. Records `STORM WAIVER DEN NOV26` and the original confirmation number, on every booking for a split party (3.6). |
| `waiver_eligible = false` | The fare difference, worked out as the new flight's open fare minus the original booking's `fare_paid_usd`. It is shown only when that result is above zero, under the original `fare_class` rules (4.1). No waiver line (4.4). | Tells the customer the amount and waits for a yes. On a no, the assistant searches other flights. Disputes and refund requests go to a supervisor, which is current practice (CL-013, CL-042). |
| Outside 2.2 to 2.4, outside the 2.1 window, or requested after 23 Nov | "Revenue Management manual review" and the clause (2.5, 4.3) | Routes the request to Revenue Management and does not process it. |

Loyalty tier does not change fare treatment (4.2).

## Out of scope (v1)

- Drafting booking notes. This is listed for a future phase.
- Booking, holding or moving seats, and gate or lead seat swaps.
- Hotel vouchers and processing refunds.

## Open questions

- What is the minimum connection time for onward legs? The bulletin doesn't set one.

## Working assumptions

- In 4.1, "higher" means the new flight's open fare is higher than the original booking's `fare_paid_usd`. Revenue Management should confirm this before launch.

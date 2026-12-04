import type { Page } from '@playwright/test'
import type { Flight, WaitingBooking } from '../src/api'

export const flight = (over: Partial<Flight> = {}): Flight => ({
  flight_no: 'WN1028',
  departure_datetime: '2026-11-18T18:20:00',
  arrival_datetime: '2026-11-18T20:15:00',
  flight_status: 'scheduled',
  seats_assigned: 4,
  open_seats_total: 7,
  open_seats_adjacent_max: 3,
  ...over,
})

export const booking = (over: Partial<WaitingBooking> = {}): WaitingBooking => ({
  booking_id: 'BKG-10050',
  lead_passenger_name: 'P. Lindgren',
  party_size: 4,
  origin_airport: 'DEN',
  destination_airport: 'PHX',
  earliest_acceptable_departure: '2026-11-18T08:30:00',
  cancellation_time: '2026-11-16T09:35:00',
  waiver_eligible: true,
  agent_note: null,
  suggestion_status: 'ready_to_confirm',
  flights: [flight()],
  reason: 'Earliest flight with room for all four.',
  suggested_by: 'model',
  fare_summary: 'Waiver applies: no fare difference either way.',
  fare_difference_usd: null,
  checks: [],
  next_step: null,
  ...over,
})

export const splitBooking = booking({
  booking_id: 'TEST-SPLIT',
  lead_passenger_name: 'TEST Family of four',
  destination_airport: 'TUS',
  suggestion_status: 'split_party_confirm',
  flights: [
    flight({ flight_no: 'TEST-9001', seats_assigned: 3, open_seats_total: 3, open_seats_adjacent_max: 3 }),
    flight({
      flight_no: 'TEST-9002',
      departure_datetime: '2026-11-19T07:30:00',
      seats_assigned: 1,
      open_seats_total: 1,
      open_seats_adjacent_max: 1,
    }),
  ],
  reason: 'No single flight has four seats.',
})

export const noFlightBooking = booking({
  booking_id: 'TEST-NOFLIGHT',
  suggestion_status: 'no_option_found',
  flights: [],
  reason: 'No flight on this route met the rules.',
  fare_summary: null,
  next_step: 'Route to Revenue Management for manual review.',
})

type Reply = { status?: number; body: unknown }

/** Stands in for the rebooking service. Returns the Confirm requests it receives. */
export async function fakeService(
  page: Page,
  rows: WaitingBooking[],
  { confirm, afterConfirm }: { confirm?: Reply; afterConfirm?: WaitingBooking[] } = {},
) {
  let waiting = rows
  const confirms: { id: string; body: Record<string, unknown> }[] = []
  await page.route('**/api/waiting-bookings', (route) => route.fulfill({ json: waiting }))
  await page.route('**/api/bookings/*/confirm', (route) => {
    const id = route.request().url().split('/').at(-2)!
    confirms.push({ id, body: route.request().postDataJSON() })
    waiting = afterConfirm ?? (confirm ? waiting : waiting.filter((b) => b.booking_id !== id))
    const row = rows.find((b) => b.booking_id === id)!
    return route.fulfill({
      status: confirm?.status ?? 200,
      json: confirm?.body ?? { booking_id: id, suggestion_status: row.suggestion_status },
    })
  })
  return confirms
}

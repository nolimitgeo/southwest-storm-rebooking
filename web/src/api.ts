// Shapes returned by the rebooking service (service/app/models.py).
export type SuggestionStatus = 'ready_to_confirm' | 'split_party_confirm' | 'no_option_found'

export type Flight = {
  flight_no: string
  departure_datetime: string
  arrival_datetime: string | null
  flight_status: string
  seats_assigned: number
  open_seats_total: number
  open_seats_adjacent_max: number
}

export type WaitingBooking = {
  booking_id: string
  lead_passenger_name: string
  party_size: number
  origin_airport: string
  destination_airport: string
  earliest_acceptable_departure: string
  cancellation_time: string
  waiver_eligible: boolean
  agent_note: string | null
  suggestion_status: SuggestionStatus
  flights: Flight[]
  reason: string | null
  suggested_by: 'model' | 'rules'
  fare_summary: string | null
  fare_difference_usd: number | null
  checks: string[]
  next_step: string | null
}

async function call<T>(path: string, body?: unknown, timeout = 20_000): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      signal: AbortSignal.timeout(timeout),
      ...(body !== undefined && {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    })
  } catch {
    throw new Error('The rebooking service did not answer. Check that it is running, then try again.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    throw new Error(typeof detail === 'string' ? detail : 'The rebooking service is not working. Check that it is running, then try again.')
  }
  return data as T
}

export const listWaiting = () => call<WaitingBooking[]>('/waiting-bookings')

export const confirmBooking = (booking: WaitingBooking, adultConfirmed: boolean, openedAt: string | null) =>
  call(`/bookings/${encodeURIComponent(booking.booking_id)}/confirm`, {
    flight_nos: booking.flights.map((f) => f.flight_no),
    adult_confirmed: adultConfirmed,
    opened_at: openedAt,
  })

// A model answer can take a while on the free tier, but never waits forever.
export const retrySuggestion = (bookingId: string) =>
  call<WaitingBooking>(`/bookings/${encodeURIComponent(bookingId)}/suggestion`, {}, 120_000)

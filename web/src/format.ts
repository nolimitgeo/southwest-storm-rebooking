import type { Flight } from './api'

const dateTime = new Intl.DateTimeFormat('en-US', { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

/** Times come without a time zone and are shown exactly as given. */
export const formatTime = (value: string) => dateTime.format(new Date(value))

export const people = (n: number) => (n === 1 ? '1 person' : `${n} people`)

/** How many of the passengers on a flight can sit side by side. */
export const seatedTogether = (flight: Flight) => Math.min(flight.seats_assigned, flight.open_seats_adjacent_max)

export function seating(flight: Flight) {
  const total = flight.seats_assigned
  const together = seatedTogether(flight)
  if (total === 1) return '1 seat'
  if (together === total) return `${total} together`
  if (together <= 1) return `${total} seats on the same plane, all apart`
  return `${together} together, ${total - together} apart on the same plane`
}

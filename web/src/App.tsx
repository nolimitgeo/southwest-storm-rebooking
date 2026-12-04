import { useCallback, useEffect, useRef, useState } from 'react'
import { confirmBooking, listWaiting, retrySuggestion, type WaitingBooking } from './api'
import { BookingRow } from './BookingRow'
import { formatTime, people } from './format'
import { Status } from './Status'

const FOLD_MS = 800 // matches the `leave` animation in styles.css

export function App() {
  const [bookings, setBookings] = useState<WaitingBooking[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  // For a booking that left the list, so it has no row to show a message on.
  const [notice, setNotice] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [confirmed, setConfirmed] = useState<WaitingBooking | null>(null)
  const [leaving, setLeaving] = useState<string[]>([])
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({})
  // When each booking was first opened. Confirm sends it, so each one can be timed.
  const openedAt = useRef<Record<string, string>>({})
  // Confirmed here, so a slower refresh can't put them back in the list.
  const done = useRef(new Set<string>())

  const load = useCallback(async () => {
    try {
      const rows = (await listWaiting()).filter((b) => !done.current.has(b.booking_id))
      setBookings(rows)
      setLoadError(null)
      return rows
    } catch (error) {
      setLoadError((error as Error).message)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  function open(id: string) {
    openedAt.current[id] ??= new Date().toISOString()
    setOpenId(id)
  }

  function setRowError(id: string, message: string) {
    setRowErrors((errors) => ({ ...errors, [id]: message }))
  }

  async function confirm(booking: WaitingBooking, adultConfirmed: boolean) {
    const id = booking.booking_id
    setRowError(id, '')
    setNotice(null)
    try {
      await confirmBooking(booking, adultConfirmed, openedAt.current[id] ?? null)
      done.current.add(id)
      setConfirmed(booking)
      setOpenId((current) => (current === id ? null : current))
      setLeaving((ids) => [...ids, id])
      await new Promise((resolve) => setTimeout(resolve, FOLD_MS))
      setBookings((rows) => rows?.filter((b) => b.booking_id !== id) ?? null)
      await load() // seats may have changed for other bookings
    } catch (error) {
      const rows = await load()
      const message = (error as Error).message
      if (rows && !rows.some((b) => b.booking_id === id)) setNotice(message)
      else setRowError(id, message)
    }
  }

  async function retry(id: string) {
    setRowError(id, '')
    try {
      const fresh = await retrySuggestion(id)
      setBookings((rows) => rows?.map((b) => (b.booking_id === id ? fresh : b)) ?? null)
    } catch (error) {
      setRowError(id, (error as Error).message)
    }
  }

  return (
    <main>
      <header>
        <h1>Storm rebooking</h1>
        {bookings && <p>{bookings.length} waiting, newest cancellation first</p>}
      </header>

      <div role="status" className={confirmed ? 'confirmed' : undefined}>
        {confirmed && <Confirmed booking={confirmed} />}
      </div>

      {notice && (
        <p role="alert" className="load-error">
          {notice}
        </p>
      )}
      {loadError && (
        <div role="alert" className="load-error">
          <p>{loadError}</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </div>
      )}
      {!bookings && !loadError && <p>Loading waiting bookings…</p>}
      {bookings?.length === 0 && <p>No bookings are waiting. New cancellations appear here when you reload the page.</p>}

      <ul className="bookings">
        {bookings?.map((b) => (
          <BookingRow
            key={b.booking_id}
            booking={b}
            isOpen={openId === b.booking_id}
            isLeaving={leaving.includes(b.booking_id)}
            error={rowErrors[b.booking_id]}
            onOpen={() => open(b.booking_id)}
            onClose={() => setOpenId(null)}
            onConfirm={(adult) => confirm(b, adult)}
            onRetry={() => retry(b.booking_id)}
          />
        ))}
      </ul>
    </main>
  )
}

function Confirmed({ booking }: { booking: WaitingBooking }) {
  return (
    <>
      <Status value={booking.suggestion_status} />
      <p>
        <strong>{booking.booking_id} confirmed</strong> for {booking.lead_passenger_name}
      </p>
      {booking.flights.map((f) => (
        <p key={f.flight_no}>
          {people(f.seats_assigned)} on {f.flight_no}, {formatTime(f.departure_datetime)}
        </p>
      ))}
      <p>
        {booking.flights.length
          ? "Your decision is recorded. Now book it in Southwest's own systems."
          : 'Your decision is recorded. Now take this booking to Revenue Management.'}
      </p>
    </>
  )
}

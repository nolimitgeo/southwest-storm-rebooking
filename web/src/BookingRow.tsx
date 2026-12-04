import { useRef, useState } from 'react'
import type { Flight, WaitingBooking } from './api'
import { formatTime, people, seatedTogether, seating } from './format'
import { Icon } from './Icon'
import { Status } from './Status'

type Props = {
  booking: WaitingBooking
  isOpen: boolean
  /** Just confirmed: the row turns green and folds away. */
  isLeaving: boolean
  error?: string
  onOpen: () => void
  onClose: () => void
  onConfirm: (adultConfirmed: boolean) => Promise<void>
  onRetry: () => Promise<void>
}

export function BookingRow({ booking: b, isOpen, isLeaving, error, onOpen, onClose, onConfirm, onRetry }: Props) {
  const [busy, setBusy] = useState<'confirm' | 'retry' | null>(null)
  const [adultConfirmed, setAdultConfirmed] = useState(false)
  const adultBox = useRef<HTMLInputElement>(null)
  const isSplit = b.suggestion_status === 'split_party_confirm'
  const needsAdultCheck = isSplit && !adultConfirmed
  const [first] = b.flights

  async function run(kind: 'confirm' | 'retry', action: () => Promise<void>) {
    setBusy(kind)
    await action()
    setBusy(null)
  }

  function confirm() {
    if (needsAdultCheck) {
      onOpen()
      requestAnimationFrame(() => adultBox.current?.focus())
      return
    }
    run('confirm', () => onConfirm(adultConfirmed))
  }

  const confirmClass = ['confirm', isLeaving && 'done', isOpen && needsAdultCheck && 'waiting', isSplit && adultConfirmed && 'lit']

  return (
    <li className={`booking ${b.suggestion_status} ${isOpen ? 'open' : ''} ${isLeaving ? 'leaving' : ''}`}>
      <div className="row">
        <button type="button" className="summary" aria-expanded={isOpen} onClick={isOpen ? onClose : onOpen}>
          <Status value={b.suggestion_status} />
          <span>
            <strong>{b.lead_passenger_name}</strong>{' '}
            <span className="sub">
              {b.booking_id}, {people(b.party_size)}
            </span>
          </span>
          <span>
            <strong>
              {b.origin_airport} to {b.destination_airport}
            </strong>{' '}
            <span className="sub">Earliest {formatTime(b.earliest_acceptable_departure)}</span>
          </span>
          <span>
            <strong>{first ? b.flights.map((f) => f.flight_no).join(' + ') : 'None'}</strong>{' '}
            <span className="sub">{first ? formatTime(first.departure_datetime) : 'Send to Revenue Management'}</span>
          </span>
        </button>
        <button
          type="button"
          className={confirmClass.filter(Boolean).join(' ')}
          aria-label={`Confirm ${b.booking_id}`}
          disabled={busy !== null || isLeaving}
          onClick={confirm}
        >
          {isLeaving ? 'Confirmed' : busy === 'confirm' ? 'Confirming…' : 'Confirm'}
        </button>
      </div>

      {error && (
        <p role="alert" className="row-error">
          {error}
        </p>
      )}

      {isOpen && (
        <section className="details" aria-label={`${b.booking_id} details`}>
          {first ? (
            <>
              <div className="flights">
                {b.flights.map((f) => (
                  <FlightOffer key={f.flight_no} flight={f} withLead={isSplit && f === largestGroup(b.flights)} />
                ))}
              </div>
              <p className={`fare ${b.fare_difference_usd ? 'owed' : ''}`}>
                <Icon name="tag" />
                Waiver eligible: {b.waiver_eligible ? 'yes' : 'no'}.{' '}
                {b.fare_difference_usd ? `Collect $${b.fare_difference_usd.toFixed(2)}` : 'No fare difference'}
              </p>
            </>
          ) : (
            <>
              <h2>No flight met the rules. Send this booking to Revenue Management.</h2>
              <p>Waiver eligible: {b.waiver_eligible ? 'yes' : 'no'}.</p>
            </>
          )}

          {b.suggested_by === 'model' ? (
            <p className="reason">{b.reason}</p>
          ) : (
            <p className="reason">
              The model has not explained this one. It is the first choice under the rebooking rules.{' '}
              <button type="button" disabled={busy !== null} onClick={() => run('retry', onRetry)}>
                {busy === 'retry' ? 'Asking the model, up to 2 minutes…' : 'Ask the model again'}
              </button>
            </p>
          )}

          {b.checks.map((check) => (
            <p key={check} className="check">
              <Icon name="warning" />
              {check}
            </p>
          ))}
          {isSplit && (
            <label className={`check ${adultConfirmed ? 'ticked' : ''}`}>
              <input ref={adultBox} type="checkbox" checked={adultConfirmed} onChange={(e) => setAdultConfirmed(e.target.checked)} />
              Each flight has an adult from this party
            </label>
          )}

          {(b.fare_summary || b.agent_note || b.next_step) && (
            <details>
              <summary>Fare details and notes</summary>
              {b.fare_summary && <p>{b.fare_summary}</p>}
              {b.agent_note && <p>Booking note: {b.agent_note}</p>}
              {b.next_step && <p>{b.next_step}</p>}
            </details>
          )}
        </section>
      )}
    </li>
  )
}

const largestGroup = (flights: Flight[]) => flights.reduce((a, b) => (b.seats_assigned > a.seats_assigned ? b : a))

function FlightOffer({ flight: f, withLead }: { flight: Flight; withLead: boolean }) {
  const together = Math.max(seatedTogether(f), 1)
  const blocks = [together, ...Array<number>(f.seats_assigned - together).fill(1)]
  return (
    <div>
      <h2>{f.flight_no}</h2>
      <p>{formatTime(f.departure_datetime)}</p>
      <div className="seats" aria-hidden="true">
        {blocks.map((size, i) => (
          <span key={i}>
            {Array.from({ length: size }, (_, seat) => (
              <i key={seat} />
            ))}
          </span>
        ))}
      </div>
      <p>
        <strong>
          {seating(f)}
          {withLead && ', including the lead passenger'}
        </strong>
      </p>
      <p className="sub">
        {f.open_seats_total} open {f.open_seats_total === 1 ? 'seat' : 'seats'}, most together {f.open_seats_adjacent_max}
      </p>
    </div>
  )
}

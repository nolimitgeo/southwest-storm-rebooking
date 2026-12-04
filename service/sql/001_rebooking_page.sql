-- Agent rebooking page: saved suggestions and agents' confirmations.
-- Applied to Supabase as migration `rebooking_page_tables`.

-- What the OpenRouter model suggested for each booking, prepared ahead of time.
create table public.rebooking_suggestions (
  booking_id   text primary key references public.cancelled_bookings (booking_id),
  flight_nos   text[] not null,           -- empty: no flight met the rules
  reason       text not null,             -- the model's short reason
  model        text not null,
  created_at   timestamptz not null default now()
);

-- The agent's decision. It never books a flight and never changes seat numbers.
create table public.rebooking_confirmations (
  booking_id        text primary key references public.cancelled_bookings (booking_id),
  suggestion_status text not null check (suggestion_status in ('ready_to_confirm', 'split_party_confirm', 'no_option_found')),
  flights           jsonb not null,       -- [{"flight_no": "WN1028", "seats": 4}]
  adult_confirmed   boolean not null default false,
  opened_at         timestamptz,          -- when the agent opened the booking
  confirmed_at      timestamptz not null default now()
);

alter table public.rebooking_suggestions enable row level security;
alter table public.rebooking_confirmations enable row level security;

grant select, insert, update on public.rebooking_suggestions to service_role;
grant select on public.rebooking_confirmations to service_role;

-- Checks seats and saves the confirmation in one step. Locking the flight rows
-- makes a second agent wait, so two agents can't confirm the same last seats.
-- security definer: locking needs update rights the service doesn't have.
create function public.confirm_rebooking(
  p_booking_id text,
  p_status text,
  p_flights jsonb,
  p_adult_confirmed boolean,
  p_opened_at timestamptz
) returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  leg record;
  open_seats integer;
  taken integer;
begin
  if p_status = 'split_party_confirm' and not coalesce(p_adult_confirmed, false) then
    return 'adult_not_confirmed';
  end if;

  for leg in
    select f.flight_no, f.seats
    from jsonb_to_recordset(p_flights) as f(flight_no text, seats integer)
    order by f.flight_no                  -- same lock order for everyone: no deadlocks
  loop
    select a.open_seats_total into open_seats
    from public.flight_seat_availability a
    where a.flight_no = leg.flight_no and a.flight_status <> 'cancelled'
    for update;

    select coalesce(sum(f.seats), 0) into taken
    from public.rebooking_confirmations c,
         jsonb_to_recordset(c.flights) as f(flight_no text, seats integer)
    where f.flight_no = leg.flight_no
      and c.booking_id <> p_booking_id;   -- a double click reports already_confirmed below

    if leg.seats is null or leg.seats < 1 or open_seats is null or open_seats - taken < leg.seats then
      return 'seats_taken';
    end if;
  end loop;

  insert into public.rebooking_confirmations (booking_id, suggestion_status, flights, adult_confirmed, opened_at)
  values (p_booking_id, p_status, p_flights, coalesce(p_adult_confirmed, false), p_opened_at)
  on conflict (booking_id) do nothing;

  if not found then
    return 'already_confirmed';
  end if;
  return 'confirmed';
end;
$$;

revoke execute on function public.confirm_rebooking from public, anon, authenticated;
grant execute on function public.confirm_rebooking to service_role;

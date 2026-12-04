-- TEST DATA, not real customers or flights. No real booking needs a split or has
-- no flight at all, so these two bookings show both cases on the page.
-- Tucson (TUS) and Albuquerque (ABQ) appear nowhere in the real data.

insert into public.flight_seat_availability
  (flight_no, origin_airport, destination_airport, departure_datetime, arrival_datetime, aircraft_type,
   open_seats_total, open_seats_adjacent_max, fare_class_open, base_fare_usd, flight_status, weather_risk_flag)
values
  ('TEST-9001', 'DEN', 'TUS', '2026-11-18 18:20', '2026-11-18 20:15', '737-700', 3, 3, 'Wanna Get Away', 158, 'scheduled', false),
  ('TEST-9002', 'DEN', 'TUS', '2026-11-19 07:30', '2026-11-19 09:25', '737-700', 1, 1, 'Wanna Get Away', 158, 'scheduled', false);

insert into public.cancelled_bookings
  (booking_id, party_size, lead_passenger_name, cancelled_flight_no, origin_airport, destination_airport,
   scheduled_departure, cancellation_time, fare_class, fare_paid_usd, waiver_eligible, has_checked_bags,
   needs_wheelchair_assist, travels_with_infant, loyalty_tier, hotel_voucher_issued, earliest_acceptable_departure, agent_note)
values
  ('TEST-SPLIT', 4, 'TEST Family of four', 'TEST-0001', 'DEN', 'TUS', '2026-11-17 13:10', '2026-11-17 14:10',
   'Wanna Get Away', 632.00, true, true, false, false, 'None', false, '2026-11-18 08:30', 'Two adults and two children.'),
  ('TEST-NOFLIGHT', 2, 'TEST No flight', 'TEST-0002', 'DEN', 'ABQ', '2026-11-17 13:20', '2026-11-17 14:05',
   'Wanna Get Away', 316.00, true, false, false, false, 'None', false, '2026-11-18 08:30', null);

-- To clear practice confirmations before a timed run:
--   delete from public.rebooking_confirmations;

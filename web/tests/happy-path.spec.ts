import { expect, test } from '@playwright/test'
import { booking, fakeService, flight } from './fixtures'

const other = booking({ booking_id: 'BKG-10007', lead_passenger_name: 'A. Osei', party_size: 1, flights: [flight({ flight_no: 'WN1044', seats_assigned: 1 })] })

test('each row shows the booking, one suggestion, its status and Confirm', async ({ page }) => {
  await fakeService(page, [booking(), other])
  await page.goto('/')
  const row = page.getByRole('listitem').filter({ hasText: 'BKG-10050' })
  for (const text of ['Ready', 'ready_to_confirm', 'P. Lindgren', '4 people', 'DEN to PHX', 'Nov 18, 8:30 AM', 'WN1028']) {
    await expect(row).toContainText(text)
  }
  await expect(row.getByRole('button', { name: 'Confirm BKG-10050' })).toBeVisible()
  await expect(page.getByRole('listitem').first()).toContainText('BKG-10050') // service order is kept
})

test('opening a booking shows seats, departure, waiver and the reason on the same screen', async ({ page }) => {
  await fakeService(page, [booking(), other])
  await page.goto('/')
  await page.getByRole('button', { name: /P. Lindgren/ }).click()
  const details = page.getByRole('region', { name: 'BKG-10050 details' })
  for (const text of [
    'WN1028',
    'Nov 18, 6:20 PM',
    '7 open seats, most together 3',
    'Waiver eligible: yes. No fare difference',
    'Earliest flight with room for all four.',
  ]) {
    await expect(details).toContainText(text)
  }
  await expect(details).toContainText('3 together, 1 apart on the same plane')
  await expect(page).toHaveURL('/')
})

test('one click confirms, and the booking leaves the list', async ({ page }) => {
  const confirms = await fakeService(page, [booking(), other])
  await page.goto('/')
  await page.getByRole('button', { name: 'Confirm BKG-10050' }).click()
  await expect(page.getByRole('status')).toContainText('BKG-10050 confirmed')
  await expect(page.getByRole('status')).toContainText('ready_to_confirm')
  await expect(page.getByRole('listitem').filter({ hasText: 'BKG-10050' })).toHaveCount(0)
  await expect(page.getByRole('listitem')).toHaveCount(1)
  expect(confirms).toEqual([{ id: 'BKG-10050', body: { flight_nos: ['WN1028'], adult_confirmed: false, opened_at: null } }])
})

test('the open time is sent, so each itinerary can be timed', async ({ page }) => {
  const confirms = await fakeService(page, [booking()])
  await page.goto('/')
  await page.getByRole('button', { name: /P. Lindgren/ }).click()
  await page.getByRole('button', { name: 'Confirm BKG-10050' }).click()
  await expect(page.getByRole('status')).toContainText('confirmed')
  expect(Date.parse(confirms[0].body.opened_at as string)).toBeGreaterThan(Date.now() - 60_000)
})

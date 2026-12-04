import { expect, test } from '@playwright/test'
import { booking, fakeService, flight, noFlightBooking, splitBooking } from './fixtures'

test.describe('family of four split', () => {
  test('shows three together with the lead, and the fourth passenger on another flight', async ({ page }) => {
    await fakeService(page, [splitBooking])
    await page.goto('/')
    await page.getByRole('button', { name: /TEST Family/ }).click()
    const details = page.getByRole('region', { name: 'TEST-SPLIT details' })
    await expect(details).toContainText('3 together, including the lead passenger')
    await expect(details).toContainText(/TEST-9001.*Wed, Nov 18, 6:20 PM/)
    await expect(details).toContainText(/TEST-9002.*Thu, Nov 19, 7:30 AM/)
    await expect(details).toContainText('1 seat')
  })

  test('cannot be confirmed until the adult check is ticked', async ({ page }) => {
    const confirms = await fakeService(page, [splitBooking])
    await page.goto('/')
    const confirm = page.getByRole('button', { name: 'Confirm TEST-SPLIT' })
    await confirm.click() // opens the booking at the check instead of confirming
    const adult = page.getByRole('checkbox', { name: /each flight has an adult/i })
    await expect(adult).toBeFocused()
    expect(confirms).toHaveLength(0)

    await adult.check()
    await confirm.click()
    await expect(page.getByRole('status')).toContainText('TEST-SPLIT confirmed')
    await expect(page.getByRole('status')).toContainText('split_party_confirm')
    expect(confirms[0].body).toMatchObject({ flight_nos: ['TEST-9001', 'TEST-9002'], adult_confirmed: true })
  })
})

test('a booking with no flight opens, says so, and can be decided', async ({ page }) => {
  await fakeService(page, [noFlightBooking])
  await page.goto('/')
  await page.getByRole('button', { name: /TEST-NOFLIGHT, / }).click()
  const details = page.getByRole('region', { name: 'TEST-NOFLIGHT details' })
  await expect(details).toContainText('No flight met the rules')
  await expect(details).toContainText('Revenue Management')
  await page.getByRole('button', { name: 'Confirm TEST-NOFLIGHT' }).click()
  await expect(page.getByRole('status')).toContainText('take this booking to Revenue Management')
  await expect(page.getByText('No bookings are waiting')).toBeVisible()
})

test('seats just taken: says so, keeps the booking and shows its new flight', async ({ page }) => {
  await fakeService(page, [booking()], {
    confirm: { status: 409, body: { detail: 'Seats just taken by another agent. Check the new suggestion.' } },
    afterConfirm: [booking({ flights: [flight({ flight_no: 'WN1056' })] })],
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Confirm BKG-10050' }).click()
  await expect(page.getByRole('alert')).toContainText('Seats just taken')
  await expect(page.getByRole('listitem').first()).toContainText('WN1056')
  await expect(page.getByRole('status')).toBeEmpty()
})

test('already confirmed by another agent: says so and leaves the list', async ({ page }) => {
  await fakeService(page, [booking(), splitBooking], {
    confirm: { status: 409, body: { detail: 'BKG-10050 was already confirmed.' } },
    afterConfirm: [splitBooking],
  })
  await page.goto('/')
  await page.getByRole('button', { name: 'Confirm BKG-10050' }).click()
  await expect(page.getByRole('alert')).toContainText('BKG-10050 was already confirmed.')
  await expect(page.getByRole('listitem').filter({ hasText: 'BKG-10050' })).toHaveCount(0)
})

test('a double click confirms only once', async ({ page }) => {
  const confirms = await fakeService(page, [booking()])
  await page.goto('/')
  await page.getByRole('button', { name: 'Confirm BKG-10050' }).dblclick()
  await expect(page.getByRole('status')).toContainText('confirmed')
  expect(confirms).toHaveLength(1)
})

test('without a model answer, the page says so and can ask again', async ({ page }) => {
  await fakeService(page, [booking({ suggested_by: 'rules', reason: null })])
  let answers = 0
  await page.route('**/api/bookings/*/suggestion', (route) =>
    answers++ === 0
      ? route.fulfill({ status: 502, json: { detail: 'The model gave no usable answer. Try again.' } })
      : route.fulfill({ json: booking({ reason: 'A fresh reason from the model.' }) }),
  )
  await page.goto('/')
  await page.getByRole('button', { name: /P. Lindgren/ }).click()
  await expect(page.getByText('The model has not explained this one.')).toBeVisible()
  const retry = page.getByRole('button', { name: 'Ask the model again' })
  await retry.click()
  await expect(page.getByRole('alert')).toContainText('The model gave no usable answer')
  await retry.click()
  await expect(page.getByText('A fresh reason from the model.')).toBeVisible()
})

test('service not running: says what to check, then recovers', async ({ page }) => {
  let up = false
  await page.route('**/api/waiting-bookings', (route) => (up ? route.fulfill({ json: [booking()] }) : route.fulfill({ status: 500, body: '' })))
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('The rebooking service is not working')
  up = true
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('listitem')).toHaveCount(1)
})

test('reminders and money owed show first, fare details open on request', async ({ page }) => {
  await fakeService(page, [
    booking({
      waiver_eligible: false,
      fare_difference_usd: 25.6,
      checks: ['Check the connection to WN3115'],
      fare_summary: 'Original Wanna Get Away rules apply.',
    }),
  ])
  await page.goto('/')
  await page.getByRole('button', { name: /P. Lindgren/ }).click()
  await expect(page.getByText('Check the connection to WN3115')).toBeVisible()
  await expect(page.getByText('Waiver eligible: no. Collect $25.60')).toBeVisible()
  await expect(page.getByText('Original Wanna Get Away rules apply.')).toBeHidden()
  await page.getByText('Fare details and notes').click()
  await expect(page.getByText('Original Wanna Get Away rules apply.')).toBeVisible()
})

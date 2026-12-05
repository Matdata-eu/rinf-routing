// The brake response time for the whole train (#315, braking estimate from PR 314).
import { expect, isPlanner, mockPlanner, test } from './fixtures';

test('the brake response time is empty with 2 s assumed, takes seconds, and is saved and sent', async ({ page }) => {
  await mockPlanner(page);
  const bodies: { values?: Record<string, unknown> }[] = [];
  await page.route((u) => isPlanner(u) && u.pathname === '/api/trains/combine', (r) => {
    const t = r.request().postDataJSON();
    bodies.push(t);
    return r.fulfill({ json: { train: t.id, values: [] } });
  });
  await page.route((u) => isPlanner(u) && u.pathname === '/api/eratv', (r) => r.fulfill({ json: { lookup: true, stored: 0, ready: true, source: 'eratv' } }));
  await page.goto('/#screen=trains');
  await page.getByRole('combobox', { name: 'Open a train' }).selectOption({ label: 'Passenger EMU, 6 cars (example)' });
  const field = page.getByRole('spinbutton', { name: 'Brake response time' });
  await expect(field).toHaveValue('');
  await expect(field).toHaveAccessibleDescription(/Empty: 2 s is assumed/);

  await field.fill('-3');
  await field.press('Tab');
  await expect(page.locator('#train-response-err')).toHaveText('Write a number of seconds from 0 to 120.');
  await expect(field).toHaveAttribute('aria-invalid', 'true');

  await page.getByRole('spinbutton', { name: 'Brake response time' }).fill('6.5');
  await page.getByRole('spinbutton', { name: 'Brake response time' }).press('Tab');
  await expect.poll(() => bodies.at(-1)?.values?.brakeResponseTime).toBe(6.5);
  await page.getByRole('button', { name: 'Save train' }).click();
  const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('rr.trains') ?? '[]')[0]?.values);
  expect(await saved()).toEqual({ brakeResponseTime: 6.5 });

  await page.getByRole('spinbutton', { name: 'Brake response time' }).fill('');
  await page.getByRole('spinbutton', { name: 'Brake response time' }).press('Tab');
  await page.getByRole('button', { name: 'Save train' }).click();
  expect(await saved() ?? {}).toEqual({});
});

test('the plan shows the braking estimate: the distance, and for a failure the speed that fits', async ({ page }) => {
  const answer = JSON.parse(JSON.stringify((await import('../src/api/fixtures/journey-antwerpen-milano.json', { with: { type: 'json' } })).default));
  const f = answer.plans[1].legs[0].segments[4].findings[0];
  Object.assign(f, { key: 'brakingDeceleration', result: 'fail', mitigation: ['replan_train', 'other_route'], infra_value: '1000 m', train_value: '0.5 m/s²',
    message: 'The track allows a braking distance of 1000 m and the train, braking at 0.5 m/s², needs more on this estimate. Estimated braking distance from 160 km/h: 2064 m (2 s response time). It meets the 1000 m at up to 143 km/h.' });
  await mockPlanner(page, undefined, () => ({ status: 200, json: answer }));
  await page.goto('/#env=uat&screen=detail&plan=simplon&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)');
  const card = page.locator('article.finding').filter({ hasText: 'Estimated braking distance' });
  await expect(card.locator('.msg')).toContainText('Estimated braking distance from 160 km/h: 2064 m (2 s response time).');
  await expect(card.locator('.msg')).toContainText('It meets the 1000 m at up to 143 km/h.');
});

// A track that asks for a specific check makes a finding B, but it is not missing data
// (mitigation specific_check, rinf-atlas#162, PR 322).
import { expect, mockPlanner, test } from './fixtures';
import EXAMPLE from '../src/api/fixtures/journey-antwerpen-milano.json' with { type: 'json' };

test('a finding that needs a specific check says so, not "data missing"', async ({ page }) => {
  const answer = structuredClone(EXAMPLE) as typeof EXAMPLE;
  // Plan 2 (Simplon), Domodossola-Novara: the braking finding is now a check the IM asks for.
  const f = answer.plans[1].legs[0].segments[5].findings[0] as Record<string, unknown>;
  Object.assign(f, { key: 'brakingDeceleration', result: 'unknown', mitigation: ['specific_check'], infra_value: '1000 m', train_value: '0.7 m/s²',
    message: 'Specific check needed: the infrastructure manager publishes more braking requirements.' });
  await mockPlanner(page, undefined, () => ({ status: 200, json: answer }));
  await page.goto('/#env=uat&screen=detail&plan=simplon&from=op:BE00ANR&to=op:IT00MIS&trn=Container+train+600+m+(example)');
  const card = page.locator('article.finding').filter({ hasText: 'Specific check needed' });
  await expect(card.locator('.lv-badge')).toHaveText(/B · Check needed/);
  await expect(card.getByRole('list', { name: 'What you can do' })).toHaveText(/Ask RFI for the specific check it names\./);
  await expect(card.getByRole('list', { name: 'What you can do' })).not.toContainText('publish');
  // A gauging finding without a value still reads as data missing.
  await expect(page.locator('article.finding').filter({ hasText: 'RINF has no gauging profile' }).locator('.lv-badge')).toHaveText(/B · Data missing/);

  await page.getByRole('tab', { name: /Data/ }).click();
  const data = page.locator('.data');
  await expect(data).toContainText('Specific checks the infrastructure managers ask for');
  await expect(data).toContainText(/Braking deceleration: 89 km\./i);
  await expect(data.locator('li', { hasText: /braking/i }).filter({ hasText: 'not checked' })).toHaveCount(0);

  // The print sheet's segment badge says the same.
  await page.evaluate(() => { window.print = () => {}; });
  await page.getByRole('button', { name: 'Print' }).click();
  const seg = page.locator('.print-sheet .ps-seg').filter({ hasText: 'Specific check needed' });
  await expect(seg.locator('h3 .lv-badge')).toHaveText(/B · Check needed/);
});

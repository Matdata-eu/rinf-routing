import { expect, META, mockPlanner, test } from './fixtures';
import type { Page } from '@playwright/test';

/** Asks Antwerpen to Milano (example plans), then opens plan 2's detail from its card. */
async function openDetail(page: Page, meta = META) {
  const requests = await mockPlanner(page, meta);
  await page.goto('/#env=uat');
  const from = page.getByRole('combobox', { name: 'From' });
  await from.fill('Antwerpen');
  await from.press('Enter');
  const to = page.getByRole('combobox', { name: 'To' });
  await to.fill('Milano');
  await to.press('Enter');
  await page.getByLabel('With', { exact: true }).selectOption('example-container');
  await page.getByRole('button', { name: 'Find routes' }).click();
  await page.getByRole('link', { name: 'Why C? Findings and data of plan 2' }).click();
  await expect(page).toHaveURL(/screen=detail&.*plan=simplon|plan=simplon.*screen=detail/);
  return requests;
}

test('plan detail: findings grouped by segment, worst first, with values and links', async ({ page }) => {
  const requests = await openDetail(page);
  await expect(page.getByRole('heading', { level: 2 })).toHaveText('Via Brig and Domodossola');
  await expect(page.getByRole('navigation', { name: 'Screens' }).getByRole('link', { name: 'Plans' })).toHaveAttribute('aria-current', 'page');
  await expect(page.getByText('The train fits the track everywhere')).toBeVisible();
  await expect(page.getByText(/operational rule fails on 38 km/)).toBeVisible();

  const tab = page.getByRole('tab', { name: 'Findings (3)' });
  await expect(tab).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('.seg-group h3')).toHaveText([/Brig – Domodossola/, /Liège – Aachen/, /Domodossola – Novara/]);

  const first = page.locator('.finding').first();
  await expect(first).toContainText('The maximum train length is 550 m and the train is 600 m.');
  await expect(first).toContainText('Max train length · operational');
  await expect(first.getByRole('list', { name: 'What you can do' })).toContainText('Plan the train differently');
  await first.getByText('Values, elements and how this is checked').click();
  await expect(first.locator('dl')).toContainText('Infrastructure550 m');
  await expect(first.locator('dl')).toContainText('Train600 m');
  await expect(first.locator('dl')).toContainText('Set byThe whole train');
  await expect(first.locator('dl')).toContainText('SBB Infrastructure (CH)');
  await expect(first.getByRole('link', { name: /EXAMPLE_Brig_Domodossola_1/ })).toHaveAttribute('href', 'http://data.europa.eu/949/functionalInfrastructure/tracks/EXAMPLE_Brig_Domodossola_1');
  // Until the planner sends describe_url, element links go to the IRI.
  await expect(first.locator('dl')).toContainText('RuleMax train length maxTrainLength');
  await expect(first.getByRole('link', { name: /maxTrainLength/ })).toHaveCount(0);

  await expect(page.getByText('4 of 7 segments pass every rule')).toBeVisible();
  // Plans and detail share one answer: the planner was asked once.
  expect(requests.filter((r) => r.url.pathname === '/api/journeys')).toHaveLength(1);
});

test('plan detail: element links follow the environment\'s describe_url when meta has one', async ({ page }) => {
  const meta = { ...META, environments: META.environments.map((e) => ({ ...e, describe_url: 'https://describe.example/describe?uri={iri}&env={env}' })) };
  await openDetail(page, meta);
  const first = page.locator('.finding').first();
  await first.getByText('Values, elements and how this is checked').click();
  await expect(first.getByRole('link', { name: /EXAMPLE_Brig_Domodossola_1/ })).toHaveAttribute('href', `https://describe.example/describe?uri=${encodeURIComponent('http://data.europa.eu/949/functionalInfrastructure/tracks/EXAMPLE_Brig_Domodossola_1')}&env=uat`);
});

test('plan detail: rule names and help come from /api/meta; actions name the infrastructure manager', async ({ page }) => {
  const meta = { ...META, rules: [{ iri: 'http://w3id.org/rinf-routing/rules#gaugingProfile', key: 'gaugingProfile', label: 'Gauging profile', category: 'technical' as const, derogable: true, mitigation: [], help: 'The track’s profile must include the one the wagons need.' }] };
  await openDetail(page, meta);
  const gauge = page.locator('.finding').filter({ hasText: 'RINF has no gauging profile' });
  await expect(gauge).toContainText('Gauging profile · technical, can be waived');
  await expect(gauge.getByRole('list', { name: 'What you can do' })).toContainText('Ask Infrabel to publish the value in RINF.');
  await gauge.getByText('Values, elements and how this is checked').click();
  await expect(gauge).toContainText('How is this checked? The track’s profile must include the one the wagons need.');
  await expect(gauge.locator('dl')).toContainText('Infrastructureno value in RINF');
});

test('plan detail: data tab by keyboard, with datasets, network share and missing data', async ({ page }) => {
  await openDetail(page);
  await page.getByRole('tab', { name: 'Findings (3)' }).focus();
  await page.keyboard.press('ArrowRight');
  const data = page.getByRole('tab', { name: 'Data and coverage' });
  await expect(data).toBeFocused();
  await expect(data).toHaveAttribute('aria-selected', 'true');
  const panel = page.getByRole('tabpanel', { name: 'Data and coverage' });
  await expect(panel).toContainText('Computed for today on RINF UAT (data 2026-12-02).');
  await expect(panel.getByRole('table', { name: 'Datasets' }).getByRole('row')).toHaveCount(8);
  await expect(panel.getByRole('row', { name: 'Infrabel (BE) 18 Nov 2026' })).toBeVisible();
  await expect(panel).toContainText(/micro topology: \d+ %/);
  await expect(panel).toContainText('Domodossola – Novara, Novara – Milano');
  await expect(panel).toContainText('Gauging profile: 46 km not checked, no value in RINF (Infrabel).');
  await expect(panel).toContainText('Directive (EU) 2016/797');
});

test('plan detail: back to all plans, and links that cannot be shown', async ({ page }) => {
  await openDetail(page);
  await page.getByRole('link', { name: '← All 4 plans' }).click();
  await expect(page).toHaveURL(/screen=plans/);
  await expect(page).not.toHaveURL(/plan=/);
  await expect(page.locator('.plan-card')).toHaveCount(4);

  await page.goto('/#screen=detail&plan=nope&env=uat');
  await page.reload();
  await expect(page.getByText('This link has no journey, or names a train this browser does not have.')).toBeVisible();
});

test('plan detail: dark screenshot at 1440 px', async ({ page }, info) => {
  await page.addInitScript(() => localStorage.setItem('rr.theme', 'dark'));
  await openDetail(page);
  await page.locator('.finding').first().getByText('Values, elements and how this is checked').click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: info.outputPath('detail-dark-1440.png') });
  await page.emulateMedia({ colorScheme: 'light' });
  await page.getByRole('button', { name: /^Theme: dark/ }).click(); // dark -> system (light here)
  await page.waitForTimeout(300);
  await page.screenshot({ path: info.outputPath('detail-1440.png') });
});

test('plan detail: the vehicle that sets the train value is named from the train', async ({ page }) => {
  await openDetail(page);
  await page.getByRole('link', { name: '← All 4 plans' }).click();
  await page.getByRole('link', { name: 'Why D? Findings and data of plan 3' }).click();
  const gauge = page.locator('.finding').filter({ hasText: 'The gauging profile here is GB' });
  await expect(gauge).toContainText('technical, can be waived');
  await expect(gauge.getByRole('list', { name: 'What you can do' })).toContainText('Ask ÖBB-Infrastruktur for an exceptional transport.');
  await gauge.getByText('Values, elements and how this is checked').click();
  await expect(gauge.locator('dl')).toContainText("Set byContainer wagon Sgns 60'");
});

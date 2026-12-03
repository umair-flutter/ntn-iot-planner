import { expect, test, type Page } from '@playwright/test';

import { fixtureFor } from '../tests/fixtures/planner';

async function mockApi(page: Page) {
  await page.route('**/api/v1/**', async (route) => {
    const body = fixtureFor(route.request().url());
    await route.fulfill({ status: body === null ? 404 : 200, json: body });
  });
  // No map tiles in CI: the page must still work with the coordinate inputs.
  await page.route('**/tiles.openfreemap.org/**', (route) => route.abort());
}

test('planner shows a plan and keeps it in a shareable URL', async ({ page }) => {
  await mockApi(page);
  await page.goto('/');
  await expect(page).toHaveURL(/c=test-constellation/);
  await expect(page.getByText('4 h 30 min')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Passes (1)' })).toBeVisible();
  await expect(page.getByRole('img', { name: /delay/i }).first()).toBeVisible();

  await page.getByRole('spinbutton', { name: /Report every/ }).fill('15');
  await page.getByRole('button', { name: 'Run plan' }).click();
  await expect(page).toHaveURL(/every=15/);

  // Opening the shared link restores the inputs.
  const shared = page.url();
  const other = await page.context().newPage();
  await mockApi(other);
  await other.goto(shared);
  await expect(other.getByRole('spinbutton', { name: /Report every/ })).toHaveValue('15');
});

test('UTC toggle and dark theme', async ({ page }) => {
  await mockApi(page);
  await page.goto('/?c=test-constellation');
  await page.getByRole('button', { name: 'UTC', exact: true }).click();
  await expect(page).toHaveURL(/tz=utc/);
  await expect(page.getByText('Times: UTC')).toBeVisible();
  await page.getByRole('combobox', { name: 'Theme' }).selectOption('dark');
  await expect(page.locator('html')).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator('html')).toHaveClass(/dark/); // remembered
});

test('status page is reachable from the nav', async ({ page }) => {
  await mockApi(page);
  await page.goto('/');
  await page.getByRole('link', { name: 'Status' }).click();
  await expect(page.getByRole('heading', { name: 'System status' })).toBeVisible();
});

test('payload designer shares its schema in the URL', async ({ page }) => {
  await page.route('**/api/v1/payload/design', async (route) => {
    const body = route.request().postDataJSON() as { definition: { fields: unknown[] } };
    const n = body.definition.fields.length;
    await route.fulfill({
      json: {
        packed_bytes: n,
        json_bytes: 10 * n,
        cbor_bytes: 6 * n,
        layout: [],
        sample: {},
        packed_hex: '00',
        max_payload_bytes: null,
        warnings: [],
        files: [{ language: 'c', filename: 'x.h', code: `/* ${n} fields */` }],
      },
    });
  });
  await page.goto('/payload');
  await expect(page.getByText('/* 4 fields */')).toBeVisible();
  await page.getByRole('button', { name: '+ Add field' }).click();
  await expect(page.getByText('/* 5 fields */')).toBeVisible();
  const shared = page.url();
  expect(shared).toContain('s=');
  await page.goto(shared);
  await expect(page.getByRole('textbox', { name: 'Name of field 5' })).toHaveValue('field_5');
});

import { expect, test, type Page } from '@playwright/test';

import { fixtureFor } from '../tests/fixtures/planner';

const ORG = 'org-1';
const H = 3_600_000;
const iso = (msAgo: number) => new Date(Date.now() - msAgo).toISOString();

const token = {
  access_token: 'tok',
  token_type: 'bearer',
  expires_at: new Date(Date.now() + 15 * 60_000).toISOString(),
  user: {
    id: 'u1',
    email: 'ada@example.com',
    name: 'Ada',
    memberships: [
      { organisation_id: ORG, organisation_name: 'Lab', organisation_slug: 'lab', role: 'owner' },
    ],
  },
};
const device = {
  id: 'd1',
  organisation_id: ORG,
  name: 'sim-01 Barcelona area',
  external_id: null,
  description: null,
  payload_schema_id: null,
  constellation_id: 'c-test',
  modem_profile_id: null,
  latitude: 41.4,
  longitude: 2.2,
  altitude_m: 0,
  reporting_interval_s: 3600,
  battery_capacity_mah: null,
  is_simulated: true,
  api_key_prefix: 'abc',
  last_measured_at: iso(3 * H),
  last_received_at: iso(H),
  created_at: iso(100 * H),
  updated_at: iso(100 * H),
  mqtt_topic: 'orgs/org-1/devices/d1/up',
};

async function mockFleet(page: Page) {
  let signedIn = false;
  await page.route('**/tiles.openfreemap.org/**', (route) => route.abort());
  await page.route('**/api/v1/**', async (route) => {
    const url = route.request().url();
    const json = (body: unknown, status = 200) => route.fulfill({ status, json: body });
    if (url.endsWith('/auth/refresh')) return signedIn ? json(token) : json({ detail: 'no' }, 401);
    if (url.endsWith('/auth/login')) {
      signedIn = true;
      return json(token);
    }
    if (url.endsWith(`/orgs/${ORG}/devices`)) return json([device]);
    if (url.includes('/readings?')) {
      return json(
        [3, 4, 5].map((h) => ({
          measured_at: iso(h * H),
          received_at: iso((h - 2) * H),
          delay_s: 2 * 3600,
          values: { temperature: 20 + h },
          source: 'simulator',
        })),
      );
    }
    if (url.includes('/alert-events')) return json([]);
    if (url.endsWith('/constellations')) {
      return json([{ id: 'c-test', name: 'Test constellation', slug: 'test' }]);
    }
    if (url.includes('/positions')) {
      return json({
        at: new Date().toISOString(),
        track_minutes: 90,
        satellites: [
          {
            satellite_id: 's1',
            name: 'TESTSAT-1',
            norad_id: 1,
            latitude: 10,
            longitude: 20,
            altitude_km: 550,
            tle_epoch: new Date().toISOString(),
            track: [
              [
                [20, 10],
                [25, 15],
              ],
            ],
          },
        ],
      });
    }
    if (url.endsWith('/delay-model')) return json(fixtureFor(url));
    return json([]);
  });
}

test('sign in, see the fleet dashboard and a device', async ({ page }) => {
  await mockFleet(page);
  await page.goto('/app');
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByLabel('Email').fill('ada@example.com');
  await page.getByLabel('Password').fill('a long enough password');
  await page.getByRole('button', { name: 'Sign in' }).click();

  await expect(page).toHaveURL(new RegExp(`/app/${ORG}$`));
  await expect(page.getByText(/built-in simulator/)).toBeVisible();
  await page.getByText('Satellite positions table').click();
  await expect(page.getByRole('cell', { name: 'TESTSAT-1' })).toBeVisible();

  await page.getByRole('link', { name: 'sim-01 Barcelona area' }).click();
  await expect(page.getByRole('heading', { name: /sim-01 Barcelona area/ })).toBeVisible();
  await expect(page.getByRole('img', { name: /measured delivery delays/i })).toBeVisible();
  await expect(page.getByText('Contacts in this period')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Download CSV' })).toBeVisible();
});

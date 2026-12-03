// Screenshots of the signed-in fleet pages of a running demo stack (docker compose up).
//   node scripts/fleet-screenshots.mjs http://127.0.0.1:5173 ../docs/images
// Signs in with DEMO_EMAIL / DEMO_PASSWORD (defaults: the dev demo account).
import { chromium } from '@playwright/test';

const [base = 'http://127.0.0.1:5173', outDir = '../docs/images'] = process.argv.slice(2);
const email = process.env.DEMO_EMAIL ?? 'demo@example.com';
const password = process.env.DEMO_PASSWORD ?? 'ntn-demo-password';

const browser = await chromium.launch();
for (const theme of ['light', 'dark']) {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    colorScheme: theme,
  });
  await page.goto(`${base}/login`);
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.waitForURL(/\/app\/[^/]+$/);
  await page.waitForTimeout(8000); // map tiles and satellite positions
  await page.screenshot({ path: `${outDir}/dashboard-${theme}.png` });
  if (theme === 'dark') break;

  const org = page.url().split('/app/')[1];
  await page
    .getByRole('link', { name: /^sim-01/ })
    .first()
    .click();
  await page.waitForTimeout(6000);
  await page.screenshot({ path: `${outDir}/device-detail.png`, fullPage: true });
  await page.goto(`${base}/app/${org}/alerts`);
  await page.waitForTimeout(3000);
  await page.screenshot({ path: `${outDir}/alerts.png` });
  await page.close();
}
await browser.close();

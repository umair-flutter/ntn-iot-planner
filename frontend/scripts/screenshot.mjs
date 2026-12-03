// Full-page screenshot of a running app: node scripts/screenshot.mjs URL OUT [light|dark] [width]
import { chromium } from '@playwright/test';

const [url, out, theme = 'light', width = '1440', wait = '6000'] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({
  viewport: { width: Number(width), height: 900 },
  colorScheme: theme === 'dark' ? 'dark' : 'light',
});
await page.goto(url);
await page.waitForTimeout(Number(wait));
await page.screenshot({ path: out, fullPage: true });
await browser.close();

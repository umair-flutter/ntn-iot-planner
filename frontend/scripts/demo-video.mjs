// Records a captioned walk-through of a running demo stack (docker compose up) as a WebM.
//   node scripts/demo-video.mjs http://127.0.0.1:5173 ../docs/video
// Then convert: ffmpeg -i <out>/raw.webm -c:v libx264 -pix_fmt yuv420p -movflags +faststart demo.mp4
// Signs in with DEMO_EMAIL / DEMO_PASSWORD (defaults: the dev demo account).
import { chromium } from '@playwright/test';
import { mkdirSync, renameSync } from 'node:fs';
import { join } from 'node:path';

const [base = 'http://127.0.0.1:5173', outDir = '../docs/video'] = process.argv.slice(2);
const email = process.env.DEMO_EMAIL ?? 'demo@example.com';
const password = process.env.DEMO_PASSWORD ?? 'ntn-demo-password';
const repo = process.env.REPO_URL ?? 'github.com/umair-flutter/ntn-iot-planner';
const size = { width: 1280, height: 720 };
mkdirSync(outDir, { recursive: true });

const OVERLAY = `
(() => {
  if (window.__demo) return;
  const css = document.createElement('style');
  css.textContent = \`
    #demo-cap { position: fixed; left: 50%; bottom: 28px; transform: translateX(-50%);
      max-width: 1000px; padding: 14px 24px; border-radius: 12px; z-index: 2147483647;
      background: rgba(15, 23, 42, .92); color: #fff; font: 600 22px/1.35 system-ui, sans-serif;
      text-align: center; box-shadow: 0 6px 24px rgba(0,0,0,.35); transition: opacity .35s; opacity: 0;
      pointer-events: none; }
    #demo-card { position: fixed; inset: 0; z-index: 2147483647; display: flex; flex-direction: column;
      align-items: center; justify-content: center; gap: 18px; background: #0f172a; color: #fff;
      font-family: system-ui, sans-serif; text-align: center; padding: 40px; transition: opacity .5s; }
    #demo-card h1 { font-size: 52px; margin: 0; }
    #demo-card p { font-size: 26px; margin: 0; max-width: 1000px; color: #cbd5e1; line-height: 1.4; }
    #demo-card small { font-size: 18px; color: #94a3b8; }
    #demo-cursor { position: fixed; width: 22px; height: 22px; border-radius: 50%; z-index: 2147483646;
      background: rgba(239, 68, 68, .55); border: 2px solid #fff; pointer-events: none;
      transform: translate(-50%, -50%); transition: left .5s ease, top .5s ease; left: -50px; top: -50px; }
  \`;
  const cap = document.createElement('div'); cap.id = 'demo-cap';
  const cur = document.createElement('div'); cur.id = 'demo-cursor';
  const add = () => { document.head.appendChild(css); document.body.append(cap, cur); };
  document.body ? add() : document.addEventListener('DOMContentLoaded', add);
  window.__demo = {
    caption(t) { cap.style.opacity = t ? '1' : '0'; if (t) cap.innerHTML = t; },
    card(html) {
      let c = document.getElementById('demo-card');
      if (!html) { if (c) { c.style.opacity = '0'; setTimeout(() => c.remove(), 500); } return; }
      if (!c) { c = document.createElement('div'); c.id = 'demo-card'; document.body.appendChild(c); }
      c.innerHTML = html;
    },
    cursor(x, y) { cur.style.left = x + 'px'; cur.style.top = y + 'px'; },
  };
})();`;

const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: size,
  colorScheme: 'light',
  recordVideo: { dir: outDir, size },
});
await context.addInitScript(OVERLAY);
const page = await context.newPage();

const wait = (ms) => page.waitForTimeout(ms);
const caption = async (text, ms = 0) => {
  await page.evaluate((t) => window.__demo.caption(t), text);
  if (ms) await wait(ms);
};
const card = (html) => page.evaluate((h) => window.__demo.card(h), html);
// Scroll the window by script, not the mouse wheel: the wheel would zoom the map under it.
async function scroll(px, steps = 30, stepMs = 40) {
  for (let i = 0; i < steps; i++) {
    await page.evaluate((d) => window.scrollBy(0, d), px / steps);
    await wait(stepMs);
  }
}
const hideCursor = () => page.evaluate(() => window.__demo.cursor(-50, -50));
async function scrollTo(locator, offset = 90) {
  const y = await locator.evaluate((el, o) => el.getBoundingClientRect().top - o, offset);
  await scroll(y, Math.max(10, Math.round(Math.abs(y) / 25)));
  await wait(400);
}
async function point(locator) {
  const b = await locator.boundingBox();
  if (!b) return;
  await page.evaluate(
    ([x, y]) => window.__demo.cursor(x, y),
    [b.x + b.width / 2, b.y + b.height / 2],
  );
  await wait(700);
}
async function click(locator) {
  await point(locator);
  await locator.click();
  await hideCursor();
}

// ---------- 1. Title ----------
const plannerUrl = `${base}/?lat=-0.42&lon=36.95&alt=1800&c=sateliot&days=2&min_el=15&every=360&mah=3400`;
await page.goto(plannerUrl);
await card(`<h1>NTN IoT Planner</h1>
  <p>Plan and run NB-IoT devices that connect through LEO satellites (3GPP NTN)</p>
  <small>Independent open-source project · not affiliated with any satellite operator</small>`);
await wait(5000);
await card(`<p style="font-size:30px;color:#fff">Three questions every satellite-IoT engineer asks:</p>
  <p>1. When is a satellite overhead?<br>2. How late will store-and-forward data arrive?<br>
  3. How long will the battery last, and how small must the message be?</p>`);
await wait(7000);
await card('');
await wait(1500); // passes and charts load behind the card

// ---------- 2. Planner ----------
await caption('The public planner, no account needed. A farm sensor in rural Kenya.', 4500);
await caption(
  'Real orbit data from CelesTrak (satellites named SATELIOT), predicted with SGP4.',
  4500,
);
await point(page.getByText('Next pass').first());
await caption(
  'Next satellite pass over the device, with its maximum elevation and duration.',
  5000,
);
await point(page.getByText(/Delivery delay/).first());
await caption(
  'Store-and-forward delay: median, p90 and worst case, and % delivered within 1 h / 6 h / 24 h.',
  6000,
);
await point(page.getByText('Battery life').first());
await caption('Battery life from the real number of radio sessions per day.', 5000);
await hideCursor();
const timeline = page.getByText('Contact timeline').first();
await scrollTo(timeline, 70);
await caption(
  'Contact timeline. Uplink when a satellite is over the device (top row); delivery when it sees a ground station.',
  7000,
);
const cdf = page.getByText('How late does data arrive?').first();
if (await cdf.count()) await scrollTo(cdf, 70);
else await scroll(500);
await caption(
  'Delay distribution: store-and-forward compared with an always-connected bent-pipe link.',
  6000,
);
await scrollTo(page.getByText('Battery life and reporting interval').first(), 70);
await caption('Battery life and delay against reporting interval: pick the right trade-off.', 6000);
await scroll(700);
await caption('Every chart has a data table; times in local time or UTC.', 4000);
await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
await wait(1200);
const share = page.getByRole('button', { name: /share/i }).first();
if (await share.count()) await point(share);
await caption(
  'Every input is in the URL: "Copy share link" reproduces the exact plan for a colleague.',
  4500,
);
await hideCursor();
await caption('');

// ---------- 3. Payload designer ----------
await page.goto(`${base}/payload`);
await wait(1500);
await caption('Messages must be tiny. The payload designer packs sensor fields into bytes.', 5000);
const sizes = page.getByText(/JSON/).first();
if (await sizes.count()) await scrollTo(sizes, 160);
await caption('Packed binary vs CBOR vs JSON size, and the exact byte layout.', 5000);
const code = page.getByRole('heading', { name: /code/i }).first();
if (await code.count()) await scrollTo(code);
else await scroll(600);
await caption(
  'Generated encoder/decoder: C for the device firmware, Python and TypeScript for the backend.',
  6000,
);
await caption('');

// ---------- 4. Fleet dashboard ----------
await page.goto(`${base}/login`);
await page.getByLabel('Email').fill(email);
await page.getByLabel('Password').fill(password);
await caption('Once devices are deployed: the fleet dashboard (signed in).', 0);
await click(page.getByRole('button', { name: 'Sign in' }));
await page.waitForURL(/\/app\/[^/]+$/);
const org = page.url().split('/app/')[1];
await wait(5000); // map tiles and satellite positions
await caption(
  'These 6 devices are <u>simulated</u> and the ground stations are examples. Both are labelled in the app.',
  5500,
);
const map = page.locator('.maplibregl-canvas').first();
if (await map.count()) await scrollTo(map, 120);
await caption(
  'Live map: devices, satellites now (every 10 s), ground tracks for 90 min, ground-station coverage.',
  7000,
);
await caption(
  'Devices report over HTTP or MQTT (per-device keys and topics). Freshness allows for store-and-forward gaps.',
  6000,
);
await caption('');

// ---------- 5. Device page ----------
await scroll(-3000, 15, 30);
const kenya = page.getByRole('link', { name: /Kenya/ }).first();
if (await kenya.count()) await click(kenya);
else
  await page
    .getByRole('link', { name: /^sim-0/ })
    .first()
    .click();
await wait(5000);
await caption('One device, rural Kenya.', 3000);
const hist = page.getByRole('heading', { name: /delay/i }).first();
if (await hist.count()) await scrollTo(hist);
else await scroll(500);
await caption(
  "Measured delivery delay next to the model's prediction for the same place and period.",
  6000,
);
await caption(
  'If the real network behaves differently from the plan, you see it here immediately.',
  5000,
);
const contacts = page.getByRole('heading', { name: /contact|timeline/i }).first();
if (await contacts.count()) await scrollTo(contacts);
else await scroll(500);
await caption('Contact timeline: passes over the device and over each ground station.', 5000);
await scroll(700);
await caption('A chart per sensor value, and CSV export of all readings.', 4500);
await caption('');

// ---------- 6. Alerts ----------
await page.goto(`${base}/app/${org}/alerts`);
await wait(2500);
await caption(
  'Alerts: no data, battery low, value thresholds, and delay worse than the model predicts.',
  6000,
);
await caption(
  'Notified by email or signed webhook, once when an alert opens and once when it clears.',
  5000,
);
await caption('');

// ---------- 7. End ----------
await card(`<h1>NTN IoT Planner</h1>
  <p>Open source · FastAPI, TimescaleDB, MQTT, React · one-command Docker demo</p>
  <p style="color:#fff;font-size:30px">${repo}</p>
  <small>Simulated devices and example ground stations are labelled as such. No operator data is hard-coded.</small>`);
await wait(7000);

const video = page.video();
await context.close();
await browser.close();
const raw = join(outDir, 'raw.webm');
renameSync(await video.path(), raw);
console.log(raw);

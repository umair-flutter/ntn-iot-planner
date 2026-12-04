# NTN IoT Planner

Open-source planning tool and fleet dashboard for engineers building NB-IoT devices that
connect through LEO satellite networks using 3GPP NTN (Release 17+).

It answers three questions:

1. **When can my device talk to a satellite?** Pass prediction from real orbit data (CelesTrak + SGP4).
2. **How late will my data arrive?** Store-and-forward delay modelling (uplink pass, then ground-station contact).
3. **How long will my battery last, and how small must my messages be?** Payload and power budgeting.

Then it runs the fleet: devices, HTTP and MQTT ingest, a live map, measured delay against
the model, alerts and CSV export.

> **Status:** all 8 planned phases are done. The planner and payload designer are public
> (no account); the fleet features need an account.

![Fleet dashboard](docs/images/dashboard-light.png)

## One-command demo

Requires Docker Desktop (or Docker Engine) with Compose v2.24+.

```bash
docker compose up --build
```

Open http://127.0.0.1:5173 and sign in as `demo@example.com` / `ntn-demo-password`
(development only; change with `DEMO_EMAIL` / `DEMO_PASSWORD`, skip with `DEMO=false`).
You get "Demo organisation (simulated data)" with 6 **simulated** devices, 3 days of
history, live data and two example alert rules. Satellites come from CelesTrak, or from a
bundled CelesTrak snapshot when offline. Ground stations are labelled examples.

| Service | URL |
| --- | --- |
| Web app | http://127.0.0.1:5173 |
| API docs (OpenAPI) | http://127.0.0.1:8000/docs |
| Readiness (DB + Redis) | http://127.0.0.1:8000/api/v1/health/ready |
| Mailpit (dev email: invitations, alerts) | http://127.0.0.1:8025 |
| MQTT broker | `127.0.0.1:1883` (per-device accounts) |

All ports bind to `127.0.0.1` only. Copy `infra/.env.example` to `.env` to change settings;
every value has a development default.

**Production** on one server (HTTPS, MQTT over TLS, backups): see
[docs/deployment.md](docs/deployment.md).

## Screenshots

| Planner | Payload designer |
| --- | --- |
| ![Planner, light theme](docs/images/planner-light.png) | ![Payload designer](docs/images/payload-designer.png) |
| **Device page** (measured delay vs model, contacts, values) | **Alerts** |
| ![Device page](docs/images/device-detail.png) | ![Alerts](docs/images/alerts.png) |

Dark theme: [planner](docs/images/planner-dark.png), [dashboard](docs/images/dashboard-dark.png).

## Features

### Planning (public)

- **Orbit data:** search CelesTrak by name (e.g. `SATELIOT`), add satellites to a
  constellation, or upload your own TLE text for test constellations. Every TLE is kept
  with its epoch (full history); TLEs older than 3 days are flagged as stale. CelesTrak
  queries are cached for 2 h and paused for 1 h after an HTTP 403/429; a worker refreshes
  TLEs every 6 h.
- **Pass prediction:** AOS, LOS, maximum elevation, duration and azimuths for 1-7 days, plus
  a next-pass countdown. 7 days x 20 satellites takes about 0.4 s uncached, 10 ms cached.
- **Delay model:** median / p90 / worst delivery delay, % delivered within 1 h / 6 h / 24 h
  and the longest coverage gap, with a bent-pipe comparison. Options: bundling, minimum pass
  length, per-satellite buffer limit, ground latency. See [docs/delay-model.md](docs/delay-model.md).
- **Power planner:** modem profiles (3 generic examples), mAh/day, battery life and a sweep
  of battery life against reporting interval, using the delay model's radio sessions per day.
- **Planner UI:** map or coordinates, pass table, contact timeline, delay CDF and battery
  charts. Every input lives in the URL, so "Copy share link" reproduces the plan. Local time
  or UTC, light/dark/system theme, a data table for every chart.
- **Payload designer** (`/payload`): define fields (u8…i32, f32, bool, fixed-point
  scale/offset, optional version byte), compare packed binary vs CBOR vs JSON sizes, see the
  byte layout and download a C header (C99, no dynamic memory, `-Wconversion` clean), a
  Python module and a TypeScript module. Generated code is round-trip tested against the
  reference codec. A size warning appears only for a limit you enter (or `PAYLOAD_MAX_BYTES`).

### Fleet (signed in)

- **Accounts and organisations:** email + password (bcrypt), short-lived JWT access tokens
  kept in memory, rotating refresh tokens in an httpOnly SameSite=strict cookie (reusing an
  old one revokes the session). Roles: **owner** (members), **engineer** (devices),
  **viewer** (read). Owners invite by email. Other organisations' data answers 404.
- **Devices:** location, reporting interval, payload schema, constellation and modem
  profile. API keys are shown once, stored only as SHA-256 hashes, and can be rotated.
- **HTTP ingest:** `POST /api/ingest` with header `X-API-Key`; one reading or up to 500, as
  JSON values or packed bytes (`payload_base64` / `payload_hex`) decoded with the device's
  schema. Duplicates are ignored.
- **MQTT ingest:** per-device accounts (username = device id, password = API key); a device
  can publish only to `orgs/{org}/devices/{device}/up`. JSON, or binary: 4-byte
  little-endian Unix time followed by the packed payload.
- **Storage:** TimescaleDB hypertable with `measured_at` and `received_at`, so
  store-and-forward delay is visible per reading.
- **Simulator** (labelled ◇ Simulated everywhere): delivers each measurement at the next
  predicted pass plus ground-station contact, through the real HTTP and MQTT paths.
- **Dashboard:** freshness counts, open alerts, and a live map with device markers, satellite
  positions every 10 s, 90-minute ground tracks and ground-station coverage circles.
  Freshness: "fresh" allows the reporting interval plus 12 h (store-and-forward data arrives
  in bursts), "late" up to twice that, then "stale".
- **Device page:** a chart per value, measured delivery delay as a histogram next to the
  model's prediction, the contact timeline and the latest readings.
- **Alerts:** value thresholds, battery low, no data, and delay worse than the model
  predicts. Checked every minute; notifies once on open and once on clear, by email and/or
  signed webhook (`X-NTN-Signature: sha256=<HMAC>`, no redirects, private addresses refused).
- **CSV export:** per organisation or device and time range, with a `simulated` column, UTC
  times and spreadsheet formula injection neutralised.

The full REST API is under `/api/v1`, documented at `/docs`.

## Using it without the demo

Start with `DEMO=false docker compose up -d --build`, then load reference data and query passes:

```bash
docker compose exec api python -m app.cli seed-examples
docker compose exec api python -m app.cli create-constellation "Sateliot" --slug sateliot
docker compose exec api python -m app.cli add-from-celestrak sateliot --search SATELIOT
curl "http://127.0.0.1:8000/api/v1/passes?lat=41.39&lon=2.17&alt=50&constellation=sateliot&days=2&min_el=15"
```

Sign up at http://127.0.0.1:5173/register. To add simulated devices (ORG_ID is the id in
the `/app/<id>` URL) with three days of history:

```bash
docker compose exec api python -m app.simulator add-devices ORG_ID --count 4 --constellation sateliot --schema env_sensor
docker compose exec api python -m app.simulator backfill --days 3
```

Send a reading yourself (the key is shown when you create the device):

```bash
curl -X POST http://127.0.0.1:8000/api/ingest -H "X-API-Key: ntn_..." -H "Content-Type: application/json" \
  -d '{"measured_at": "2026-12-04T10:00:00Z", "values": {"temperature": 21.5}}'
mosquitto_pub -h 127.0.0.1 -u <device id> -P ntn_... -t orgs/<org id>/devices/<device id>/up \
  -m '{"measured_at": "2026-12-04T10:00:00Z", "values": {"temperature": 21.5}}'
```

Other CLI commands: `celestrak-search NAME`, `add-from-celestrak SLUG --catnr 25544`,
`upload-tles SLUG file.tle`, `refresh-tles`, `demo`.

## Development

Backend (Python 3.12):

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows; use `source .venv/bin/activate` on Linux/macOS
pip install -e ".[dev]"
python -m app                 # dev server on http://127.0.0.1:8000; needs `docker compose up -d db redis`
pytest                        # DB tests run when TEST_DATABASE_URL is set, otherwise skip
# e.g. TEST_DATABASE_URL=postgresql+psycopg://ntn:ntn_dev_password@127.0.0.1:5432/ntn_test
# (use a separate database: the migration test drops and recreates tables)
ruff check . && ruff format --check . && mypy app
```

Frontend (Node 24):

```bash
cd frontend
npm install
npm run dev                   # proxies /api to http://127.0.0.1:8000
npm test && npm run lint && npm run typecheck
npx playwright test           # end-to-end against a production build, API mocked
```

Layout:

```
backend/    FastAPI app (api, core, db, models, schemas, services, simulator, workers), Alembic, tests
frontend/   React 18 + TypeScript + Vite + Tailwind + TanStack Query, MapLibre, ECharts
infra/      docker-compose.yml (dev), docker-compose.prod.yml, Caddy/Mosquitto config, env examples
docs/       architecture, delay model, accuracy report, deployment
compose.yaml  root entry point for `docker compose up`
```

More: [docs/architecture.md](docs/architecture.md).

## Roadmap

1. ✅ Foundation: repo, Docker Compose, FastAPI skeleton, database and migrations, CI
2. ✅ Orbit core: CelesTrak TLE fetch, pass prediction, ground stations, accuracy validation (external run pending)
3. ✅ Delay and power models
4. ✅ Public planner UI with shareable URLs
5. ✅ Payload designer and C/Python/TypeScript code generation
6. ✅ Fleet: auth, organisations, devices, HTTP + MQTT ingest, simulator, TimescaleDB readings
7. ✅ Dashboard: live map, charts, freshness, delay histogram, alerts, CSV export
8. ✅ Polish: docs, screenshots, one-command demo, deployment guide

## Data honesty

- No operator's satellites, ground stations, payload limits or prices are hard-coded. These are configurable.
- Example ground stations, modem profiles and simulated devices are labelled as examples everywhere.
- No real operator API is implemented or imitated; the simulator stands in until a real integration exists.

## Known limitations

- Pass accuracy is validated against an independent in-repo implementation (within 0.23 s
  on 20 ISS passes). The external check against N2YO or Heavens-Above still needs an N2YO
  API key or an exported pass list; see [docs/accuracy-report.md](docs/accuracy-report.md).
- SGP4 accuracy decreases with TLE age (roughly 1-3 km/day in LEO); stale TLEs are flagged
  but still used.
- Alpha-5 catalogue numbers (NORAD IDs of 100000 and above) are not supported yet.
- Shared reference data (constellations, ground stations, modem profiles, payload schemas)
  is readable without an account so the planner stays public. Changing it needs a signed-in
  user; set `ADMIN_EMAILS` to restrict it to administrators.
- Not load-tested.
- In development, if `JWT_SECRET` is empty a random secret is generated at start-up, so
  sessions do not survive restarts.
- Running the backend natively on Windows: use `python -m app` (async psycopg cannot use
  Windows' default Proactor event loop). Docker and Linux are unaffected.
- Use `127.0.0.1` rather than `localhost`: Compose binds to IPv4 loopback only, and on some
  systems `localhost` tries IPv6 first and stalls.

## License

MIT, see [LICENSE](LICENSE).

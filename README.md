# NTN IoT Planner

Open-source planning tool and fleet dashboard for engineers building NB-IoT devices that
connect through LEO satellite networks using 3GPP NTN (Release 17+).

It answers three questions:

1. **When can my device talk to a satellite?** Pass prediction from real orbit data (CelesTrak + SGP4).
2. **How late will my data arrive?** Store-and-forward delay modelling (uplink pass, then ground-station contact).
3. **How long will my battery last, and how small must my messages be?** Payload and power budgeting.

> **Status: Phase 5 of 8.** The public planner and the payload designer work end to end in
> the browser; both keep their state in the URL so a result can be shared as a link.

![Planner (light theme)](docs/images/planner-light.png)

## What works today

- **Orbit data:** search CelesTrak by name (e.g. `SATELIOT`), add satellites to a
  constellation, or upload your own TLE text for test constellations. Every TLE is kept
  with its epoch (full history). TLEs older than 3 days are flagged as stale.
- **Respectful fetching:** each CelesTrak query is cached for 2 h (their update interval);
  after an HTTP 403/429 nothing is sent for 1 h. A worker refreshes TLEs every 6 h.
- **Pass prediction:** `GET /api/v1/passes?lat=&lon=&alt=&constellation=&days=&min_el=` gives
  AOS, LOS, time and value of maximum elevation, duration and azimuths for 1-7 days, plus a
  next-pass countdown. Results are cached in Redis per TLE version, location and parameters.
- **Ground stations:** CRUD API, plus six seeded stations clearly marked as examples.
- **Accuracy:** an independent re-implementation agrees with the predictor to within 0.23 s
  on 20 ISS passes. The external comparison (N2YO / Heavens-Above) is not run yet; see
  [docs/accuracy-report.md](docs/accuracy-report.md).
- **Speed:** 7 days x 20 satellites in about 0.4 s uncached, about 10 ms cached.
- **Delay model:** `POST /api/v1/delay-model` gives median / p90 / worst delivery delay,
  % delivered within 1 h / 6 h / 24 h and the longest coverage gap, with a bent-pipe
  comparison. Options: bundling, minimum pass length, per-satellite buffer limit, ground
  latency. See [docs/delay-model.md](docs/delay-model.md).
- **Power planner:** modem profiles (3 seeded generic examples), and `POST /api/v1/power-plan`
  for mAh/day, battery life and a sweep of battery life against reporting interval. It uses
  the delay model's real radio sessions per day.
- **Planner UI** (http://127.0.0.1:5173): map or coordinate input, next-pass countdown,
  pass table, contact timeline (device uplink and ground-station downlink), delay CDF
  (store-and-forward vs bent-pipe), battery life and delay against reporting interval.
  Every input lives in the URL, so "Copy share link" reproduces the exact plan. Times in
  local time or UTC; light, dark or system theme; every chart has a data table.
- **Payload designer** (`/payload`): define message fields (u8…i32, f32, bool, fixed-point
  scale/offset, optional version byte), compare packed binary vs CBOR vs JSON sizes, see
  the byte layout and download generated code: a C header (encoder and decoder,
  little-endian by shifts, no dynamic memory, C99 with `-Wconversion` clean), a Python
  module and a TypeScript module. Round-trip tests run each generated file (C via `cc`,
  TypeScript via Node) against the reference codec. A size warning appears only for a
  limit you enter (or `PAYLOAD_MAX_BYTES`); no operator limit is built in.
  API: `POST /api/v1/payload/design`, `POST /api/v1/payload/decode`, `/api/v1/payload-schemas`.

## Try it

```bash
docker compose up -d --build
docker compose exec api python -m app.cli seed-examples
docker compose exec api python -m app.cli create-constellation "Sateliot" --slug sateliot
docker compose exec api python -m app.cli add-from-celestrak sateliot --search SATELIOT
curl "http://127.0.0.1:8000/api/v1/passes?lat=41.39&lon=2.17&alt=50&constellation=sateliot&days=2&min_el=15"
```

Other CLI commands: `celestrak-search NAME`, `add-from-celestrak SLUG --catnr 25544`,
`upload-tles SLUG file.tle`, `refresh-tles`. Everything is also available in the API
(see `/docs`).

## Quick start (Docker)

Requires Docker Desktop (or Docker Engine) with Compose v2.24+.

```bash
cp infra/.env.example .env     # optional: every value has a development default
docker compose up --build
```

| Service | URL |
| --- | --- |
| Web app | http://localhost:5173 |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Liveness | http://localhost:8000/api/v1/health/live |
| Readiness (DB + Redis) | http://localhost:8000/api/v1/health/ready |

All ports bind to `127.0.0.1` only.

## Local development without Docker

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
```

## Repository layout

```
backend/    FastAPI app (api, core, db, models, schemas, services, workers), Alembic, tests
frontend/   React 18 + TypeScript + Vite + Tailwind + TanStack Query
simulator/  Device simulator (Phase 6)
infra/      docker-compose.yml, mosquitto.conf, .env.example
docs/       architecture, delay model, accuracy report
```

## Roadmap

1. ✅ Foundation: repo, Docker Compose, FastAPI skeleton, database and migrations, CI
2. ✅ Orbit core: CelesTrak TLE fetch, skyfield pass prediction, ground stations, `/passes`, accuracy validation (external run pending)
3. ✅ Delay and power models
4. ✅ Public planner UI with shareable URLs
5. ✅ Payload designer and C/Python/TypeScript code generation
6. Fleet: auth, organisations, devices, HTTP + MQTT ingest, simulator, TimescaleDB readings
7. Dashboard: live map, charts, freshness, delay histogram, alerts, CSV export
8. Polish: docs, screenshots, one-command demo, VPS deployment guide

## Data honesty

- No operator's satellites, ground stations, payload limits or prices are hard-coded. These are configurable.
- Example ground stations, modem profiles and simulated devices are labelled as examples everywhere.
- No real operator API is implemented or imitated; the simulator stands in until a real integration exists.

## Known limitations

- No authentication yet (Phase 6): every endpoint, including writes and the CelesTrak search,
  is open. Keep the stack on `127.0.0.1` until then.
- Pass accuracy is validated against an independent in-repo implementation only. The external
  check against N2YO or Heavens-Above still needs to be run (needs an N2YO API key or an
  exported pass list).
- SGP4 accuracy itself decreases with TLE age (roughly 1-3 km/day in LEO); stale TLEs are
  flagged but still used.
- Alpha-5 catalogue numbers (NORAD IDs of 100000 and above) are not supported yet.
- In development, if `JWT_SECRET` is empty a random secret is generated at start-up, so tokens do not survive restarts.
- The Mosquitto config allows anonymous local connections; per-device auth and ACLs arrive in Phase 6.
- Running the backend natively on Windows: use `python -m app` (or pass
  `--loop app.core.eventloop:new_selector_loop` to uvicorn). Async psycopg cannot use
  Windows' default Proactor event loop. Docker and Linux are unaffected.
- Use `127.0.0.1` rather than `localhost` for local connections: Compose binds ports to IPv4
  loopback only, and on some systems `localhost` tries IPv6 first and stalls.

## License

MIT, see [LICENSE](LICENSE).

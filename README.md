# NTN IoT Planner

Open-source planning tool and fleet dashboard for engineers building NB-IoT devices that
connect through LEO satellite networks using 3GPP NTN (Release 17+).

It answers three questions:

1. **When can my device talk to a satellite?** Pass prediction from real orbit data (CelesTrak + SGP4).
2. **How late will my data arrive?** Store-and-forward delay modelling (uplink pass, then ground-station contact).
3. **How long will my battery last, and how small must my messages be?** Payload and power budgeting.

> **Status: Phase 1 (foundation) of 8.** The stack runs, the API serves health checks and
> OpenAPI docs, migrations work, and CI is in place. Orbit, delay, power, payload and fleet
> features are added in later phases (see [Roadmap](#roadmap)).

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
2. Orbit core: CelesTrak TLE fetch, skyfield pass prediction, ground stations, `/passes`, accuracy validation
3. Delay and power models
4. Public planner UI with shareable URLs
5. Payload designer and C/Python/TypeScript code generation
6. Fleet: auth, organisations, devices, HTTP + MQTT ingest, simulator, TimescaleDB readings
7. Dashboard: live map, charts, freshness, delay histogram, alerts, CSV export
8. Polish: docs, screenshots, one-command demo, VPS deployment guide

## Data honesty

- No operator's satellites, ground stations, payload limits or prices are hard-coded. These are configurable.
- Example ground stations, modem profiles and simulated devices are labelled as examples everywhere.
- No real operator API is implemented or imitated; the simulator stands in until a real integration exists.

## Known limitations

- Phase 1 only: no planning features yet.
- In development, if `JWT_SECRET` is empty a random secret is generated at start-up, so tokens do not survive restarts.
- The Mosquitto config allows anonymous local connections; per-device auth and ACLs arrive in Phase 6.
- Running the backend natively on Windows: use `python -m app` (or pass
  `--loop app.core.eventloop:new_selector_loop` to uvicorn). Async psycopg cannot use
  Windows' default Proactor event loop. Docker and Linux are unaffected.
- Use `127.0.0.1` rather than `localhost` for local connections: Compose binds ports to IPv4
  loopback only, and on some systems `localhost` tries IPv6 first and stalls.

## License

MIT, see [LICENSE](LICENSE).

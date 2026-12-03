# Architecture

```mermaid
flowchart LR
  subgraph Clients
    W[Web app<br/>React + Vite]
    D[Devices / simulator]
  end
  W -- REST /api/v1 --> A[API<br/>FastAPI]
  D -- HTTP /api/v1/ingest --> A
  D -- MQTT orgs/{org}/devices/{id}/up --> M[(Mosquitto)]
  M --> S[MQTT subscriber]
  S --> P
  A --> P[(PostgreSQL 16<br/>+ TimescaleDB)]
  A --> R[(Redis<br/>cache + broker)]
  K[Celery worker + beat] --> R
  K --> P
  K -- TLE refresh --> C[CelesTrak GP API]
```

## Components

| Component | Role | Status |
| --- | --- | --- |
| `api` | FastAPI app, OpenAPI docs at `/docs`, runs Alembic migrations on start | Phase 1 |
| `worker` | Celery worker with embedded beat scheduler (TLE refresh, pass pre-compute) | Phase 1 skeleton, jobs in Phase 2 |
| `db` | PostgreSQL 16 + TimescaleDB; readings become a hypertable | Phase 1 |
| `redis` | Celery broker/result backend and pass-result cache | Phase 1 |
| `mqtt` | Eclipse Mosquitto for device uplinks | Phase 1 (dev config), auth in Phase 6 |
| `web` | React SPA; Vite dev server proxies `/api` to the API | Phase 1 shell |

## Conventions

- **Time:** everything is stored and computed in UTC (`timestamptz`); the UI converts to the user's time zone.
- **Tenancy:** `organisations` is the tenant boundary. Every tenant-owned table carries `organisation_id`, and every query is scoped by it (enforced and tested from Phase 6).
- **Config and secrets:** environment variables only (`pydantic-settings`). Production refuses to start without `JWT_SECRET`.
- **Health:** `/api/v1/health/live` never touches dependencies; `/api/v1/health/ready` checks DB and Redis, returns 503 when degraded and does not leak error details.
- **Migrations:** Alembic, with a test that applies all migrations, checks the models match them, and reverses them.

## Orbit core (Phase 2)

```mermaid
flowchart LR
  CT[CelesTrak GP API] -- "NAME= / CATNR=, FORMAT=TLE" --> CC[CelesTrakClient<br/>2 h cache, 1 h back-off]
  CC --> R[refresh / import]
  U[TLE upload] --> R
  R --> DB[(constellations, satellites,<br/>tles history, ground_stations)]
  DB --> PS[pass_service<br/>latest TLE per satellite]
  PS -- "key: TLE version, location,<br/>min_el, days, 10-min bucket" --> RC[(Redis)]
  PS --> P[predict_passes<br/>skyfield SGP4 + find_events]
  P --> API["GET /api/v1/passes"]
```

- **TLE history:** a TLE row is never updated. `(satellite_id, epoch)` is unique, so
  re-fetching unchanged data adds nothing. "Latest TLE per satellite" uses
  `DISTINCT ON (satellite_id) ... ORDER BY epoch DESC`.
- **Cache invalidation:** the pass cache key contains a hash of every satellite's latest TLE
  id (the "TLE version"). A refresh that brings a new epoch changes the key, so stale
  predictions are never served.
- **Time buckets:** predictions start at the beginning of a 10-minute bucket, so all requests
  in that bucket share one entry. Passes that already ended are filtered per request.
- **Clipping:** passes already in progress at the window start, or still in progress at its
  end, are clipped and flagged `truncated_start` / `truncated_end`.
- **Validation:** `app/services/orbit/reference.py` is an independent brute-force
  implementation used by tests and by `scripts/validate_accuracy.py`.

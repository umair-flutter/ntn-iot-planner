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

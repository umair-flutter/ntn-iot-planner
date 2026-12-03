# Architecture

```mermaid
flowchart LR
  subgraph Clients
    B[Browser<br/>React SPA]
    D[Devices]
    SIM[Simulator<br/>labelled as simulated]
  end
  B -- "HTTPS /api/v1 (JWT)" --> CADDY[Caddy<br/>TLS, static files]
  CADDY --> A[API<br/>FastAPI]
  D -- "HTTPS /api/ingest (X-API-Key)" --> CADDY
  D -- "MQTTS :8883 per-device account" --> M[(Mosquitto<br/>dynamic security)]
  SIM -- HTTP / MQTT --> A
  SIM --> M
  M -- "orgs/+/devices/+/up" --> S[mqtt-ingest]
  S --> P
  A -- "create device accounts + ACLs" --> M
  A --> P[(PostgreSQL 16 + TimescaleDB<br/>readings hypertable)]
  A --> R[(Redis<br/>cache, rate limits, broker)]
  K[Celery worker + beat<br/>TLE refresh, alerts] --> R
  K --> P
  K -- TLE refresh --> C[CelesTrak GP API]
  K -- "email / signed webhook" --> N[SMTP, webhook receivers]
```

In development, Vite serves the SPA and proxies `/api` (no Caddy), Mosquitto listens on
plain 1883 on 127.0.0.1, and Mailpit catches email.

## Components

| Component | Role |
| --- | --- |
| `api` | FastAPI app, OpenAPI at `/docs`; runs Alembic migrations on start; provisions MQTT accounts |
| `worker` | Celery worker with embedded beat: TLE refresh every 6 h, alert evaluation every minute |
| `mqtt-ingest` | Subscribes to every device topic and stores readings through the same code as HTTP ingest |
| `db` | PostgreSQL 16 + TimescaleDB; `readings` is a hypertable on `measured_at` |
| `redis` | Celery broker, pass/geometry cache, rate-limit counters |
| `mqtt` | Eclipse Mosquitto 2 with the dynamic security plugin (no anonymous access) |
| `web` | Development: Vite dev server. Production: Caddy serving the built SPA, proxying the API, HTTPS |
| `simulator` | Optional. Sends readings for devices marked simulated, through the real ingest paths |
| `demo-seed` | Development only. Seeds examples and the labelled demo organisation, then exits |

## Conventions

- **Time:** everything is stored and computed in UTC (`timestamptz`); the UI converts to the user's time zone.
- **Tenancy:** `organisations` is the tenant boundary. Every tenant-owned table carries `organisation_id`, and every query is scoped by it. Other organisations' resources answer 404 (not 403), so ids cannot be probed; tests cover this for every route family.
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

## Fleet, ingest and alerts (Phases 6-7)

```mermaid
sequenceDiagram
  participant Dev as Device
  participant Sat as Satellite (store-and-forward)
  participant GS as Ground station
  participant API as Ingest (HTTP or MQTT)
  participant DB as readings
  Dev->>Dev: measure (measured_at)
  Dev->>Sat: uplink during a pass
  Sat->>GS: downlink at the next ground-station contact
  GS->>API: reading
  API->>DB: store with received_at = now
  Note over DB: delay = received_at - measured_at
```

- **Authentication:** bcrypt passwords; HS256 access tokens (15 min) held in memory by the
  SPA; opaque refresh tokens (SHA-256 stored) in an httpOnly, SameSite=strict, Secure (in
  production) cookie scoped to `/api/v1/auth`. Every refresh rotates the token; reusing an
  old one revokes the whole session family. Login answers identically for unknown users
  and wrong passwords, with the same bcrypt cost.
- **Roles:** owner > engineer > viewer, per organisation, checked by one dependency
  (`require_role`). Shared reference data (constellations, ground stations, modem
  profiles, payload schemas) is public to read; changing it needs a signed-in user,
  optionally limited by `ADMIN_EMAILS`.
- **Device keys:** `ntn_<prefix>_<secret>` (256-bit secret), stored as SHA-256, looked up by
  prefix and compared in constant time. The same key is the device's MQTT password.
- **Ingest:** one service for HTTP and MQTT. Readings are decoded with the device's payload
  schema when they are packed binary, deduplicated on `(device_id, measured_at)` (first copy
  wins), and rejected when more than 5 minutes in the future or older than a year.
- **Rate limits:** fixed windows in Redis: login and registration per IP and per email,
  ingest per device. Behind Caddy, uvicorn takes the client address from
  `X-Forwarded-For`, which Caddy overwrites.
- **Alerts:** `app/services/alerts/rules.py` holds each condition as a pure function of a
  device snapshot; `engine.py` loads snapshots in bulk, keeps at most one open event per
  rule and device (a partial unique index), and notifies on open and on resolve.
  Webhooks are signed (`X-NTN-Signature: sha256=HMAC(secret, body)`), never follow
  redirects, and refuse hosts that resolve to private or internal addresses.
- **Live map:** `GET /constellations/{id}/positions` propagates each satellite's latest TLE
  for now and the next 90 minutes (60 s steps) and splits tracks at the antimeridian.
  Ground-station coverage uses the footprint radius for the constellation's mean altitude
  and the station's minimum elevation.

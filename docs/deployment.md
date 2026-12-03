# Deploying on a single server

This guide runs the whole stack on one Linux server (a small VPS is enough for hundreds of
devices) with Docker Compose. You get:

- the web app and API on `https://<your host>` with automatic Let's Encrypt certificates (Caddy)
- MQTT over TLS for devices on port `8883`
- PostgreSQL + TimescaleDB, Redis and the worker reachable only inside Docker

The stack definition is [`infra/docker-compose.prod.yml`](../infra/docker-compose.prod.yml).
It was tested locally end to end (HTTPS, security headers, sign-up, device creation, HTTP
ingest and MQTT over TLS). It has not been load-tested.

## 1. Server

- Ubuntu 24.04 or Debian 12, 2 vCPU, 4 GB RAM, 40 GB disk (readings grow by roughly
  1 KB per reading including indexes; 100 devices reporting hourly is about 1 GB a year).
- Docker Engine with the Compose plugin (v2.24+): <https://docs.docker.com/engine/install/>.
- A DNS `A` (and optionally `AAAA`) record for your host name, e.g. `ntn.example.org`,
  pointing at the server.
- Firewall: allow 22 (SSH), 80 and 443 (HTTP/HTTPS, including UDP 443 for HTTP/3) and
  8883 (MQTT over TLS). Nothing else needs to be open.

```bash
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw allow 443/udp \
  && sudo ufw allow 8883/tcp && sudo ufw enable
```

Note that Docker publishes ports through its own iptables rules. The production compose
file only publishes 80, 443 and 8883, so the database and Redis are never exposed.

## 2. Code and secrets

```bash
git clone <your fork or this repository> ntn-iot-planner && cd ntn-iot-planner
cp infra/.env.prod.example .env
chmod 600 .env
```

Fill in `.env`:

| Variable | What to put |
| --- | --- |
| `SITE_ADDRESS` | Your host name, e.g. `ntn.example.org` (no `https://`) |
| `ACME_EMAIL` | Email for Let's Encrypt expiry notices |
| `POSTGRES_PASSWORD`, `JWT_SECRET`, `MQTT_ADMIN_PASSWORD`, `MQTT_INGEST_PASSWORD` | Long random values: `openssl rand -base64 48` each |
| `ALLOW_REGISTRATION` | `false` (default) = invitations only after the first account; see step 4 |
| `ADMIN_EMAILS` | Who may change constellations, ground stations, modem profiles and payload schemas |
| `SMTP_*` | Your mail provider, for invitations and alerts |

The API refuses to start in production with a missing or short `JWT_SECRET`, or with the
development default. `MQTT_ADMIN_PASSWORD` is applied only on the broker's first start; to
change it later, use `mosquitto_ctrl` or recreate the `mqtt-data` volume (devices are
re-provisioned when you rotate their keys).

## 3. MQTT certificate

Caddy obtains the web certificate by itself. Mosquitto needs the certificate files for the
same host name in `infra/certs/`:

```text
infra/certs/fullchain.pem
infra/certs/privkey.pem
```

The simplest way is certbot's standalone mode before the first start (port 80 must be free
at that moment), then copying the files:

```bash
sudo apt install certbot
sudo certbot certonly --standalone -d ntn.example.org
sudo cp /etc/letsencrypt/live/ntn.example.org/{fullchain,privkey}.pem infra/certs/
```

For renewals, add a deploy hook that copies the files again and restarts the broker:

```bash
sudo tee /etc/letsencrypt/renewal-hooks/deploy/ntn-mqtt.sh >/dev/null <<'EOF'
#!/bin/sh
cp /etc/letsencrypt/live/ntn.example.org/fullchain.pem /etc/letsencrypt/live/ntn.example.org/privkey.pem /path/to/ntn-iot-planner/infra/certs/
cd /path/to/ntn-iot-planner && docker compose -f infra/docker-compose.prod.yml --env-file .env restart mqtt
EOF
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/ntn-mqtt.sh
```

Certbot's renewal also needs port 80 while it runs, but Caddy holds port 80 then. Use
`--preferred-challenges dns` with your DNS provider's plugin, or set
`pre_hook`/`post_hook` to stop and start the `web` service. The broker copies the files at
start, with the right owner, so host file permissions do not matter.

## 4. Start

```bash
docker compose -f infra/docker-compose.prod.yml --env-file .env up -d --build
docker compose -f infra/docker-compose.prod.yml --env-file .env ps
```

The API applies database migrations on start. Then:

1. **First account:** with `ALLOW_REGISTRATION=false`, registration is closed. For the first
   owner, start once with `ALLOW_REGISTRATION=true`, register at `https://<host>/register`,
   then set it back to `false` and run `up -d` again. Everyone else joins by invitation.
2. **Reference data:** load the example ground stations, modem profiles and payload schema
   (all labelled as examples), and your constellation:

   ```bash
   C="docker compose -f infra/docker-compose.prod.yml --env-file .env exec api python -m app.cli"
   $C seed-examples
   $C create-constellation "Sateliot" --slug sateliot
   $C add-from-celestrak sateliot --search SATELIOT
   ```

   Replace the example ground stations with your operator's real network when you have it
   (`/api/v1/ground-stations`, or the API docs at `/docs`).
3. **Optional simulated devices** (labelled as simulated everywhere):
   `docker compose -f infra/docker-compose.prod.yml --env-file .env --profile simulator up -d`
   and `python -m app.simulator add-devices <org id>` through the `exec api` command above.
   The `demo` command refuses to run in production.

## 5. Devices

- HTTP: `POST https://<host>/api/ingest` with header `X-API-Key: <device key>`.
- MQTT: host `<host>`, port `8883`, TLS, username = device id, password = device key, topic
  `orgs/<org id>/devices/<device id>/up`. Each device can publish only to its own topic.

## 6. Operations

**Updates**

```bash
git pull
docker compose -f infra/docker-compose.prod.yml --env-file .env up -d --build
```

**Backups** (daily, kept off the server):

```bash
docker compose -f infra/docker-compose.prod.yml --env-file .env exec -T db \
  pg_dump -U ntn -Fc ntn > backup-$(date +%F).dump
```

Restore into an empty database with `pg_restore --clean --if-exists -d ntn`. With
TimescaleDB, run `SELECT timescaledb_pre_restore();` before and
`SELECT timescaledb_post_restore();` after the restore. Also back up `.env` and the
`mqtt-data` volume (device broker accounts; they can be recreated by rotating device keys).

**Logs:** `docker compose -f infra/docker-compose.prod.yml logs -f api worker mqtt-ingest`.

**Health:** `https://<host>/api/v1/health/ready` returns 200 when the database and Redis are
reachable (503 otherwise). Point an uptime monitor at it.

## Security checklist

- [ ] `.env` is `chmod 600` and not in git (it is in `.gitignore`).
- [ ] Every secret is long and random; none is a development default.
- [ ] `ALLOW_REGISTRATION=false` after the first account.
- [ ] `ADMIN_EMAILS` set, so only administrators change shared reference data.
- [ ] Only ports 22, 80, 443 and 8883 are reachable from the internet.
- [ ] SMTP credentials are for a sending-only account.
- [ ] Backups run and a restore has been tested.

What the stack already does: HTTPS with HSTS, a strict Content-Security-Policy for the app,
`X-Frame-Options: DENY`, `nosniff`; refresh cookies are httpOnly, Secure and
SameSite=strict; rate limits on login, registration and ingest; hashed device keys and
refresh tokens; no anonymous MQTT and per-device topic ACLs; webhooks refuse internal
addresses; the API and database are not published.

#!/bin/sh
# Creates the dynamic security config with the admin account on first start.
set -eu
CFG=/mosquitto/data/dynamic-security.json
if [ ! -f "$CFG" ]; then
  if [ -z "${MQTT_ADMIN_PASSWORD:-}" ]; then
    echo "MQTT_ADMIN_PASSWORD must be set on first start" >&2
    exit 1
  fi
  mosquitto_ctrl dynsec init "$CFG" "${MQTT_ADMIN_USER:-admin}" "$MQTT_ADMIN_PASSWORD"
  chown mosquitto:mosquitto "$CFG"
  chmod 600 "$CFG"
fi
# TLS certificates (production): copied from the read-only mount so the mosquitto user
# can read the key whatever the host file ownership is. Restart after renewing them.
if [ -d /mosquitto/certs-in ]; then
  mkdir -p /mosquitto/certs
  cp /mosquitto/certs-in/fullchain.pem /mosquitto/certs-in/privkey.pem /mosquitto/certs/
  chown mosquitto:mosquitto /mosquitto/certs/*.pem
  chmod 600 /mosquitto/certs/privkey.pem
fi
exec /docker-entrypoint.sh mosquitto -c "${MOSQUITTO_CONF:-/mosquitto/config/mosquitto.conf}"

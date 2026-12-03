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
exec /docker-entrypoint.sh mosquitto -c /mosquitto/config/mosquitto.conf

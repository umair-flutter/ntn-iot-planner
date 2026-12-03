"""Application settings, read only from environment variables (or a local .env file).

Secrets are never hard-coded. In development a random JWT secret is generated at
start-up when none is provided, so `docker compose up` works out of the box; in
production a missing secret is a hard error.
"""

from __future__ import annotations

import secrets
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_ignore_empty=True,  # `KEY=` in .env or Compose means "use the default"
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "NTN IoT Planner"
    environment: Environment = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"

    # psycopg 3 driver works for both the async app engine and sync Alembic/Celery.
    # 127.0.0.1, not "localhost": Compose binds ports to IPv4 loopback only, and on some
    # systems "localhost" resolves to ::1 first, which stalls until a timeout.
    database_url: str = "postgresql+psycopg://ntn:ntn_dev_password@127.0.0.1:5432/ntn"
    redis_url: str = "redis://127.0.0.1:6379/0"
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883

    jwt_secret: SecretStr | None = None
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # Orbit data (used from Phase 2 on). CelesTrak asks clients not to over-poll.
    celestrak_base_url: str = "https://celestrak.org/NORAD/elements/gp.php"
    tle_refresh_hours: int = Field(default=6, ge=1, le=72)
    tle_stale_days: float = Field(default=3.0, gt=0)
    # Never re-request the same CelesTrak query within this interval (they update ~2 h).
    celestrak_min_interval_minutes: int = Field(default=120, ge=30)
    # After HTTP 403/429 from CelesTrak, send nothing for this long.
    celestrak_backoff_minutes: int = Field(default=60, ge=5)

    # Pass prediction cache: results are computed from the start of a time bucket so
    # requests within the same bucket share one cache entry.
    pass_cache_bucket_s: int = Field(default=600, ge=60)
    pass_cache_ttl_s: int = Field(default=900, ge=60)
    pass_max_days: float = Field(default=7.0, gt=0, le=14)

    # Payload designer: optional default size limit for the "too large" warning. No
    # operator limit is built in; set the one from your operator's documentation.
    payload_max_bytes: int | None = Field(default=None, gt=0, le=65535)

    # Auth. Access tokens are short-lived JWTs; refresh tokens are opaque, rotated, and
    # sent as an httpOnly cookie.
    access_token_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_days: int = Field(default=30, ge=1, le=365)
    invitation_days: int = Field(default=7, ge=1, le=60)
    allow_registration: bool = True
    # Who may change shared reference data (constellations, ground stations, modem profiles,
    # payload schemas): empty = any signed-in user; otherwise a comma-separated email list.
    admin_emails: str = ""

    # Alerts: evaluation period, and whether webhooks may target private addresses
    # (only for development; it allows requests into the server's own network).
    alert_eval_seconds: int = Field(60, ge=10, le=3600)
    webhook_allow_private: bool = False
    # Used in invitation links and alert emails.
    public_base_url: str = "http://127.0.0.1:5173"

    # Rate limits (per client IP for auth, per device for ingest), per minute.
    auth_rate_per_minute: int = Field(default=10, ge=1)
    ingest_rate_per_minute: int = Field(default=120, ge=1)

    # Outgoing email (invitations, alerts). Without SMTP_HOST, emails are only logged.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str = "NTN IoT Planner <noreply@localhost>"
    smtp_starttls: bool = True

    # MQTT: the ingest service subscribes with its own account; the admin account is
    # used only to create per-device accounts via the broker's dynamic security plugin.
    mqtt_ingest_user: str = "ntn-ingest"
    mqtt_ingest_password: SecretStr | None = None
    mqtt_admin_user: str = "admin"
    mqtt_admin_password: SecretStr | None = None

    @model_validator(mode="after")
    def _secrets(self) -> Settings:
        if self.jwt_secret is None or not self.jwt_secret.get_secret_value():
            if self.environment == "production":
                raise ValueError("JWT_SECRET must be set when ENVIRONMENT=production")
            self.jwt_secret = SecretStr(secrets.token_urlsafe(48))
        elif self.environment == "production":
            value = self.jwt_secret.get_secret_value()
            if len(value) < 32 or value.startswith("dev-only"):
                raise ValueError("JWT_SECRET must be a real secret of 32+ characters in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def admin_email_set(self) -> frozenset[str]:
        return frozenset(e.strip().lower() for e in self.admin_emails.split(",") if e.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()

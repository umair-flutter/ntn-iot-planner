"""Passwords (bcrypt), access tokens (JWT, HS256), opaque tokens and device API keys."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import Settings

ALGORITHM = "HS256"
# bcrypt only uses the first 72 bytes; longer passwords are rejected, not silently cut.
MAX_PASSWORD_BYTES = 72
API_KEY_PREFIX = "ntn"


def hash_password(password: str) -> str:
    raw = password.encode()
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError("password is longer than 72 bytes")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    raw = password.encode()
    if len(raw) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(raw, hashed.encode())
    except ValueError:
        return False


# A valid hash to compare against when the user does not exist, so login takes the same
# time either way (no user enumeration by timing).
DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt(rounds=12)).decode()


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_token() -> str:
    """256-bit URL-safe random token (refresh tokens, invitations)."""
    return secrets.token_urlsafe(32)


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    expires_at: datetime


class TokenError(Exception):
    pass


def create_access_token(settings: Settings, user_id: uuid.UUID) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=settings.access_token_minutes)
    assert settings.jwt_secret is not None
    token = jwt.encode(
        {"sub": str(user_id), "type": "access", "iat": now, "exp": exp, "iss": "ntn-iot-planner"},
        settings.jwt_secret.get_secret_value(),
        algorithm=ALGORITHM,
    )
    return token, exp


def decode_access_token(settings: Settings, token: str) -> AccessClaims:
    assert settings.jwt_secret is not None
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            issuer="ntn-iot-planner",
            options={"require": ["exp", "sub", "iss"]},
        )
    except jwt.PyJWTError as e:
        raise TokenError(str(e)) from e
    if claims.get("type") != "access":
        raise TokenError("not an access token")
    try:
        user_id = uuid.UUID(claims["sub"])
    except ValueError as e:
        raise TokenError("bad subject") from e
    return AccessClaims(user_id=user_id, expires_at=datetime.fromtimestamp(claims["exp"], UTC))


# ---------------------------------------------------------------- device API keys


@dataclass(frozen=True)
class ApiKey:
    key: str  # shown to the user once
    prefix: str  # stored, used to find the device
    hash: str  # stored


def new_api_key() -> ApiKey:
    """Format: ntn_<12 hex prefix>_<43 char secret>."""
    prefix = secrets.token_hex(6)
    key = f"{API_KEY_PREFIX}_{prefix}_{secrets.token_urlsafe(32)}"
    return ApiKey(key=key, prefix=prefix, hash=sha256_hex(key))


def api_key_prefix(key: str) -> str | None:
    parts = key.split("_", 2)
    if len(parts) != 3 or parts[0] != API_KEY_PREFIX or len(parts[1]) != 12:
        return None
    return parts[1]


def api_key_matches(key: str, stored_hash: str) -> bool:
    return hmac.compare_digest(sha256_hex(key), stored_hash)

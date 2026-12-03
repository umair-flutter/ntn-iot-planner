from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings


def test_dev_generates_random_secret_when_missing() -> None:
    a = Settings(environment="development", jwt_secret=None)
    b = Settings(environment="development", jwt_secret=None)
    assert a.jwt_secret is not None and b.jwt_secret is not None
    assert len(a.jwt_secret.get_secret_value()) >= 32
    assert a.jwt_secret.get_secret_value() != b.jwt_secret.get_secret_value()


def test_production_requires_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET must be set"):
        Settings(environment="production", jwt_secret=None)


def test_production_rejects_short_secret() -> None:
    with pytest.raises(ValidationError, match=r"32\+ characters"):
        Settings(environment="production", jwt_secret=SecretStr("short"))


def test_secret_not_in_repr() -> None:
    s = Settings(environment="production", jwt_secret=SecretStr("x" * 40))
    assert "x" * 40 not in repr(s)


def test_tle_refresh_bounds() -> None:
    with pytest.raises(ValidationError):
        Settings(tle_refresh_hours=0)


def test_empty_env_values_mean_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYLOAD_MAX_BYTES", "")
    assert Settings().payload_max_bytes is None
    monkeypatch.setenv("PAYLOAD_MAX_BYTES", "51")
    assert Settings().payload_max_bytes == 51

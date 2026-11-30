from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.auth_rate_limit import enforce_auth_rate_limit
from app.core.config import Settings
from pydantic import SecretStr, ValidationError


def request(remote="203.0.113.7"):
    return SimpleNamespace(client=SimpleNamespace(host=remote))


def test_auth_rate_limit_returns_retry_after_without_identifier_leak(monkeypatch):
    calls = []

    class Client:
        def eval(self, script, numkeys, key, window):
            calls.append((key, window))
            return (4, 123)

        def close(self):
            pass

    monkeypatch.setattr("app.core.auth_rate_limit.redis.Redis.from_url", lambda *args, **kwargs: Client())
    email = "private.user@example.test"
    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="register", email=email)
    assert raised.value.status_code == 429
    assert raised.value.headers["Retry-After"] == "123"
    assert email not in str(raised.value.detail)
    assert all(email not in key for key, _ in calls)
    assert len(calls) == 2


def test_auth_rate_limit_fails_closed_if_redis_is_unavailable(monkeypatch, caplog):
    from redis.exceptions import ConnectionError

    class Client:
        def eval(self, *args, **kwargs):
            raise ConnectionError("connection details must not be exposed")

        def close(self):
            pass

    monkeypatch.setattr("app.core.auth_rate_limit.redis.Redis.from_url", lambda *args, **kwargs: Client())
    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="login", email="hidden@example.test")
    assert raised.value.status_code == 503
    assert "hidden@example.test" not in caplog.text
    assert "connection details must not be exposed" not in caplog.text


def test_production_settings_reject_known_or_short_auth_secrets():
    with pytest.raises(ValidationError):
        Settings(app_env="production", auth_secret=SecretStr("local-development-only"))
    with pytest.raises(ValidationError):
        Settings(app_env="prod", auth_secret=SecretStr("replace-with-a-random-local-secret"))
    settings = Settings(app_env="production", auth_secret=SecretStr("a" * 40))
    assert settings.app_env == "production"

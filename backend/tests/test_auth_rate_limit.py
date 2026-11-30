from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import SecretStr, ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import MaxConnectionsError
from redis.exceptions import NoPermissionError
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.auth_rate_limit import _INCREMENT_WITH_TTL, _connection_pool, enforce_auth_rate_limit
from app.core.config import Settings


def request(remote="203.0.113.7"):
    return SimpleNamespace(client=SimpleNamespace(host=remote))


class FakeRedis:
    def __init__(self, results=None):
        self.results = iter(results or [(1, 60)])
        self.error = None
        self.probe_error = None
        self.eval_calls = 0
        self.closed = False

    def eval(self, script, numkeys, key, window):
        self.eval_calls += 1
        if self.error:
            raise self.error
        return next(self.results)

    def ping(self):
        if self.probe_error:
            raise self.probe_error
        return True

    def close(self):
        self.closed = True


def patch_client(monkeypatch, client):
    monkeypatch.setattr("app.core.auth_rate_limit._new_client", lambda: client)


def test_auth_rate_limit_allows_requests_below_threshold(monkeypatch):
    client = FakeRedis(results=[(1, 60)])
    patch_client(monkeypatch, client)

    enforce_auth_rate_limit(request(), action="login")

    assert client.eval_calls == 1
    assert client.closed


def test_auth_rate_limit_returns_retry_after_without_identifier_leak(monkeypatch):
    client = FakeRedis(results=[(1, 123), (4, 123)])
    patch_client(monkeypatch, client)
    email = "private.user@example.test"

    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="register", email=email)

    assert raised.value.status_code == 429
    assert raised.value.headers["Retry-After"] == "123"
    assert email not in str(raised.value.detail)
    assert client.eval_calls == 2
    assert client.closed


def test_rate_limit_script_repairs_a_counter_without_expiry():
    assert "local ttl = redis.call('TTL', KEYS[1])" in _INCREMENT_WITH_TTL
    assert "if ttl < 0 then" in _INCREMENT_WITH_TTL
    assert "redis.call('EXPIRE', KEYS[1], ARGV[1])" in _INCREMENT_WITH_TTL


def test_redis_command_failure_is_sanitized_and_fails_closed(monkeypatch, caplog):
    client = FakeRedis()
    client.error = ResponseError("secret command, key and password details")
    patch_client(monkeypatch, client)

    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="login", email="hidden@example.test")

    assert raised.value.status_code == 503
    assert raised.value.detail["code"] == "SERVICE_UNAVAILABLE"
    assert "operation=eval_increment" in caplog.text
    assert "exception_class=ResponseError" in caplog.text
    assert "error_category=command_response" in caplog.text
    assert "redis_reachable=true" in caplog.text
    assert "secret command" not in caplog.text
    assert "hidden@example.test" not in caplog.text
    assert client.closed


def test_redis_connection_failure_is_sanitized_and_fails_closed(monkeypatch, caplog):
    client = FakeRedis()
    client.error = RedisConnectionError("redis://user:password@private-host")
    client.probe_error = RedisConnectionError("same private connection detail")
    patch_client(monkeypatch, client)

    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="register")

    assert raised.value.status_code == 503
    assert "exception_class=ConnectionError" in caplog.text
    assert "error_category=connection" in caplog.text
    assert "redis_reachable=false" in caplog.text
    assert "password" not in caplog.text
    assert "private-host" not in caplog.text
    assert client.closed


def test_connection_pool_exhaustion_fails_closed(monkeypatch, caplog):
    client = FakeRedis()
    client.error = MaxConnectionsError("internal pool message")
    client.probe_error = MaxConnectionsError("internal pool message")
    patch_client(monkeypatch, client)

    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="login")

    assert raised.value.status_code == 503
    assert "error_category=connection_pool_exhausted" in caplog.text
    assert "internal pool message" not in caplog.text


def test_rate_limiter_recovers_after_redis_becomes_available(monkeypatch):
    clients = [FakeRedis(), FakeRedis(results=[(1, 60)])]
    clients[0].error = RedisConnectionError("unavailable")
    clients[0].probe_error = RedisConnectionError("unavailable")
    monkeypatch.setattr("app.core.auth_rate_limit._new_client", lambda: clients.pop(0))

    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="login")
    assert raised.value.status_code == 503

    enforce_auth_rate_limit(request(), action="login")


def test_invalid_script_response_fails_closed(monkeypatch, caplog):
    client = FakeRedis(results=[(1, -1)])
    patch_client(monkeypatch, client)

    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="login")

    assert raised.value.status_code == 503
    assert "error_category=invalid_script_response" in caplog.text


def test_production_settings_reject_known_or_short_auth_secrets():
    with pytest.raises(ValidationError):
        Settings(app_env="production", auth_secret=SecretStr("local-development-only"))
    with pytest.raises(ValidationError):
        Settings(app_env="prod", auth_secret=SecretStr("replace-with-a-random-local-secret"))
    settings = Settings(app_env="production", auth_secret=SecretStr("a" * 40))
    assert settings.app_env == "production"


def test_rate_limit_redis_pool_limit_is_bounded_configuration():
    assert Settings(auth_rate_limit_redis_max_connections=32).auth_rate_limit_redis_max_connections == 32
    with pytest.raises(ValidationError):
        Settings(auth_rate_limit_redis_max_connections=0)
    with pytest.raises(ValidationError):
        Settings(auth_rate_limit_redis_max_connections=257)


def test_shared_pool_uses_the_configured_bound(monkeypatch):
    captured = {}
    pool = object()

    def fake_from_url(url, **kwargs):
        captured.update(url=url, **kwargs)
        return pool

    _connection_pool.cache_clear()
    monkeypatch.setattr("app.core.auth_rate_limit.redis.ConnectionPool.from_url", fake_from_url)
    try:
        assert _connection_pool("redis://example.test/0", 7) is pool
    finally:
        _connection_pool.cache_clear()

    assert captured["max_connections"] == 7
    assert captured["socket_connect_timeout"] == 1
    assert captured["socket_timeout"] == 1


@pytest.mark.parametrize(
    ("error", "category", "reachable"),
    [
        (NoPermissionError("ACL details must not escape"), "command_permission", "true"),
        (RedisTimeoutError("private endpoint timed out"), "timeout", "false"),
    ],
)
def test_acl_and_timeout_failures_stay_closed_and_sanitized(
    monkeypatch, caplog, error, category, reachable
):
    client = FakeRedis()
    client.error = error
    if reachable == "false":
        client.probe_error = RedisTimeoutError("probe timeout details")
    patch_client(monkeypatch, client)

    with pytest.raises(HTTPException) as raised:
        enforce_auth_rate_limit(request(), action="login")

    assert raised.value.status_code == 503
    assert f"error_category={category}" in caplog.text
    assert f"redis_reachable={reachable}" in caplog.text
    assert "ACL details" not in caplog.text
    assert "private endpoint" not in caplog.text

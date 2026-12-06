"""Redis-backed fixed-window rate limits for public authentication endpoints."""

import hashlib
import hmac
import logging
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import redis
from fastapi import HTTPException, Request, status
from redis.exceptions import (
    AuthenticationError,
    ConnectionError as RedisConnectionError,
    MaxConnectionsError,
    NoPermissionError,
    RedisError,
    ResponseError,
    TimeoutError as RedisTimeoutError,
)

from app.core.config import get_settings

logger = logging.getLogger("portsync.auth.rate_limit")

_INCREMENT_WITH_TTL = """
local count = redis.call('INCR', KEYS[1])
local ttl = redis.call('TTL', KEYS[1])
-- Repair a counter left without an expiry after a transient script failure.
if ttl < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
  ttl = redis.call('TTL', KEYS[1])
end
return {count, ttl}
"""


@dataclass(frozen=True)
class RateLimit:
    limit: int
    window_seconds: int


class RateLimiterResponseError(Exception):
    """Redis returned a value that does not match the limiter script contract."""


@lru_cache(maxsize=4)
def _connection_pool(redis_url: str, max_connections: int) -> redis.ConnectionPool:
    """Share a bounded, reconnecting pool across auth requests in this process."""
    return redis.ConnectionPool.from_url(
        redis_url,
        socket_connect_timeout=1,
        socket_timeout=1,
        decode_responses=False,
        max_connections=max_connections,
    )


def _new_client() -> redis.Redis:
    settings = get_settings()
    return redis.Redis(
        connection_pool=_connection_pool(
            settings.redis_url, settings.auth_rate_limit_redis_max_connections
        )
    )


def _error_category(exc: Exception) -> str:
    if isinstance(exc, MaxConnectionsError):
        return "connection_pool_exhausted"
    if isinstance(exc, RedisTimeoutError):
        return "timeout"
    if isinstance(exc, RedisConnectionError):
        return "connection"
    if isinstance(exc, AuthenticationError):
        return "authentication"
    if isinstance(exc, NoPermissionError):
        return "command_permission"
    if isinstance(exc, ResponseError):
        return "command_response"
    if isinstance(exc, RateLimiterResponseError):
        return "invalid_script_response"
    return "redis_error"


def _redis_reachable(client: Any) -> bool | None:
    """Probe safely; a Redis command error still proves the server replied."""
    try:
        client.ping()
        return True
    except (RedisConnectionError, RedisTimeoutError, MaxConnectionsError):
        return False
    except RedisError:
        return True
    except Exception:
        return None


def _script_result(result: Any) -> tuple[int, int]:
    if not isinstance(result, (tuple, list)) or len(result) != 2:
        raise RateLimiterResponseError
    try:
        count, ttl = (int(value) for value in result)
    except (TypeError, ValueError, OverflowError) as exc:
        raise RateLimiterResponseError from exc
    if count < 1 or ttl < 0:
        raise RateLimiterResponseError
    return count, ttl


def _key(action: str, dimension: str, value: str, window_seconds: int) -> str:
    secret = get_settings().auth_secret.get_secret_value().encode("utf-8")
    digest = hmac.new(secret, value.encode("utf-8"), hashlib.sha256).hexdigest()
    bucket = int(time.time()) // window_seconds
    return f"portsync:auth:rate:{action}:{dimension}:{bucket}:{digest}"


def enforce_auth_rate_limit(request: Request, *, action: str, email: str | None = None) -> None:
    """Fail closed if the shared limiter is unavailable; never log PII/key material."""
    settings = get_settings()
    remote = request.client.host if request.client is not None else "unknown"
    if action == "register":
        window = settings.registration_rate_window_seconds
        limits = [("ip", remote, settings.registration_ip_limit)]
        if email:
            limits.append(("email", email, settings.registration_email_limit))
    elif action == "login":
        window = settings.login_rate_window_seconds
        limits = [("ip", remote, settings.login_ip_limit)]
        if email:
            limits.append(("email", email, settings.login_email_limit))
    elif action in ("evaluator_session", "evaluator_planning"):
        window = 60
        limits = [("ip", remote, 12)]
    else:
        raise ValueError("unsupported authentication rate-limit action")

    client: redis.Redis | None = None
    try:
        client = _new_client()
        exceeded = False
        retry_after = window
        for dimension, value, limit in limits:
            result = client.eval(
                _INCREMENT_WITH_TTL,
                1,
                _key(action, dimension, value, window),
                window,
            )
            count, ttl = _script_result(result)
            if int(count) > limit:
                exceeded = True
                retry_after = max(1, int(ttl))
        if exceeded:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={"code": "AUTH_RATE_LIMITED", "message": "Authentication request limit reached; try again later", "details": {}},
                headers={"Retry-After": str(retry_after)},
            )
    except (RedisError, RateLimiterResponseError) as exc:
        reachable = _redis_reachable(client) if client is not None else None
        logger.warning(
            "Authentication rate limiter unavailable: operation=eval_increment "
            "action=%s exception_class=%s error_category=%s redis_reachable=%s",
            action,
            type(exc).__name__,
            _error_category(exc),
            str(reachable).lower() if reachable is not None else "unknown",
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "SERVICE_UNAVAILABLE", "message": "Authentication service is temporarily unavailable", "details": {}},
        ) from exc
    finally:
        if client is not None:
            client.close()

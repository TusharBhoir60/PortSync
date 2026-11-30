"""Redis-backed fixed-window rate limits for public authentication endpoints."""

import hashlib
import hmac
import logging
import time
from dataclasses import dataclass

import redis
from fastapi import HTTPException, Request, status
from redis.exceptions import RedisError

from app.core.config import get_settings

logger = logging.getLogger("portsync.auth.rate_limit")

_INCREMENT_WITH_TTL = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
local ttl = redis.call('TTL', KEYS[1])
return {count, ttl}
"""


@dataclass(frozen=True)
class RateLimit:
    limit: int
    window_seconds: int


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
    else:
        raise ValueError("unsupported authentication rate-limit action")

    client = redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=1,
        socket_timeout=1,
        decode_responses=False,
    )
    try:
        exceeded = False
        retry_after = window
        for dimension, value, limit in limits:
            count, ttl = client.eval(_INCREMENT_WITH_TTL, 1, _key(action, dimension, value, window), window)
            if int(count) > limit:
                exceeded = True
                retry_after = max(1, int(ttl))
        if exceeded:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={"code": "AUTH_RATE_LIMITED", "message": "Authentication request limit reached; try again later", "details": {}},
                headers={"Retry-After": str(retry_after)},
            )
    except RedisError as exc:
        logger.warning("Authentication rate limiter unavailable: exception_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "SERVICE_UNAVAILABLE", "message": "Authentication service is temporarily unavailable", "details": {}},
        ) from exc
    finally:
        client.close()

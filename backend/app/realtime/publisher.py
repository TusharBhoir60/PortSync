from __future__ import annotations

import logging
from functools import lru_cache

import redis

from app.core.config import get_settings
from app.realtime.contracts import ResourceStateEvent

logger = logging.getLogger("portsync.realtime.publisher")
RESOURCE_STATE_CHANNEL = "portsync:resource-state:v1"


@lru_cache
def get_redis_client() -> redis.Redis:
    """Return a process-local client; redis-py reconnects its pool on later commands."""
    return redis.Redis.from_url(
        get_settings().redis_url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
    )


def publish_resource_state_event(event: ResourceStateEvent) -> bool:
    """Publish best-effort after the caller commits authoritative PostgreSQL state."""
    try:
        message = event.serialize()
        get_redis_client().publish(RESOURCE_STATE_CHANNEL, message)
    except Exception as exc:
        # Never let transient notification failure undo or mask committed state.
        logger.warning(
            "Resource-state event publication failed: event_id=%s resource_id=%s exception_type=%s",
            event.event_id,
            event.data.resource_id,
            type(exc).__name__,
        )
        return False
    return True

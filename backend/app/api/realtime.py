from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any, get_args

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import resolve_access_token
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.models import User
from app.realtime.contracts import ResourceStateEvent
from app.realtime.publisher import RESOURCE_STATE_CHANNEL
from app.schemas.entities import UserRole

logger = logging.getLogger("portsync.realtime.websocket")
router = APIRouter(tags=["real-time events"])
RESOURCE_STATE_READ_ROLES = frozenset(get_args(UserRole))
AUTH_TIMEOUT_SECONDS = 5
AUTH_RECHECK_INTERVAL_SECONDS = 30


def create_async_redis_client() -> Redis:
    return Redis.from_url(
        get_settings().redis_url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )


def _load_active_role(access_token: str) -> str | None:
    session = get_session_factory()()
    try:
        user: User | None = resolve_access_token(access_token, session)
        return user.role if user is not None else None
    finally:
        session.close()


async def _reject(websocket: WebSocket, code: int, reason: str) -> None:
    try:
        await websocket.close(code=code, reason=reason)
    except (WebSocketDisconnect, RuntimeError):
        # Authentication can finish after the client has already gone away.
        pass


async def _send_control_frame(websocket: WebSocket, frame: dict[str, Any]) -> bool:
    try:
        await websocket.send_json(frame)
    except (WebSocketDisconnect, RuntimeError):
        # A client may close between the disconnect check and this send.
        return False
    return True


async def _read_auth_frame(websocket: WebSocket) -> tuple[str, str] | None:
    try:
        message = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_SECONDS)
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError):
        return None
    if not isinstance(message, dict) or message.get("type") != "authenticate":
        return None
    access_token = message.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        return None
    role = await run_in_threadpool(_load_active_role, access_token)
    return (access_token, role) if role is not None else None


async def _wait_for_websocket_close(websocket: WebSocket) -> None:
    while True:
        message = await websocket.receive()
        if message.get("type") == "websocket.disconnect":
            return


async def _wait_for_subscription(pubsub: Any, disconnect_task: asyncio.Task[None]) -> bool:
    """Wait for Redis SUBSCRIBE confirmation while still detecting client close."""
    while True:
        if disconnect_task.done():
            return False
        confirmation = await pubsub.get_message(ignore_subscribe_messages=False, timeout=0.25)
        if confirmation and confirmation.get("type") == "subscribe":
            return True


async def _stream_subscription(
    websocket: WebSocket,
    pubsub: Any,
    disconnect_task: asyncio.Task[None],
    access_token: str,
) -> None:
    loop = asyncio.get_running_loop()
    next_auth_check = loop.time() + AUTH_RECHECK_INTERVAL_SECONDS
    while True:
        if disconnect_task.done():
            return

        if loop.time() >= next_auth_check:
            role = await run_in_threadpool(_load_active_role, access_token)
            if role is None:
                await _reject(websocket, 4401, "Authentication expired or account disabled")
                return
            if role not in RESOURCE_STATE_READ_ROLES:
                await _reject(websocket, 4403, "Resource-state read access denied")
                return
            next_auth_check = loop.time() + AUTH_RECHECK_INTERVAL_SECONDS

        timeout = min(0.25, max(0.01, next_auth_check - loop.time()))
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=timeout)
        if not message or message.get("type") != "message":
            continue
        raw_event = message.get("data")
        try:
            event = ResourceStateEvent.model_validate_json(raw_event)
        except (ValidationError, TypeError, ValueError):
            logger.warning("Discarded invalid resource-state event received from Redis")
            continue
        try:
            await websocket.send_text(event.serialize())
        except (WebSocketDisconnect, RuntimeError):
            # A Redis message can become available in the same loop turn that
            # the client disconnects. Starlette may then reject this send
            # because the close frame has already been sent.
            return


@router.websocket("/ws/resource-state")
async def resource_state_websocket(websocket: WebSocket) -> None:
    # Browser WebSocket APIs cannot set Authorization headers. Authenticate with
    # the same bearer token in the first frame, never in the URL or log output.
    await websocket.accept()
    auth_frame = await _read_auth_frame(websocket)
    if auth_frame is None:
        await _reject(websocket, 4401, "Authentication required")
        return
    access_token, role = auth_frame
    if role not in RESOURCE_STATE_READ_ROLES:
        await _reject(websocket, 4403, "Resource-state read access denied")
        return

    client = create_async_redis_client()
    disconnect_task = asyncio.create_task(_wait_for_websocket_close(websocket))
    backoff = 0.25
    reconnecting_notice_sent = False
    try:
        while not disconnect_task.done():
            pubsub = client.pubsub()
            try:
                await pubsub.subscribe(RESOURCE_STATE_CHANNEL)
                if not await _wait_for_subscription(pubsub, disconnect_task):
                    break
                current_role = await run_in_threadpool(_load_active_role, access_token)
                if current_role is None:
                    await _reject(websocket, 4401, "Authentication expired or account disabled")
                    break
                if current_role not in RESOURCE_STATE_READ_ROLES:
                    await _reject(websocket, 4403, "Resource-state read access denied")
                    break
                if not await _send_control_frame(
                    websocket,
                    {"type": "connection.ready", "schema_version": 1},
                ):
                    break
                backoff = 0.25
                reconnecting_notice_sent = False
                await _stream_subscription(websocket, pubsub, disconnect_task, access_token)
                break
            except (RedisError, OSError, asyncio.TimeoutError) as exc:
                logger.warning(
                    "Resource-state Redis subscription unavailable; retrying: exception_type=%s",
                    type(exc).__name__,
                )
                if not reconnecting_notice_sent:
                    if not await _send_control_frame(
                        websocket,
                        {"type": "connection.reconnecting", "schema_version": 1},
                    ):
                        break
                    reconnecting_notice_sent = True
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 5)
            finally:
                with contextlib.suppress(Exception):
                    await pubsub.aclose()
    except WebSocketDisconnect:
        pass
    finally:
        disconnect_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect):
            await disconnect_task
        with contextlib.suppress(Exception):
            await client.aclose()

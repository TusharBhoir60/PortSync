import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from app.api import realtime
from app.core.security import create_access_token
from app.main import app
from app.realtime.contracts import ResourceStateEvent
from app.realtime.publisher import RESOURCE_STATE_CHANNEL, publish_resource_state_event


def sample_event():
    return ResourceStateEvent.create(
        resource_id="T01",
        resource_type="TRUCK",
        version=9,
        state={"fuel_pct": 62.5},
        ts=datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc),
    )


def test_resource_state_event_serializes_and_validates_versioned_contract():
    event = sample_event()
    serialized = event.serialize()
    validated = ResourceStateEvent.model_validate_json(serialized)
    envelope = validated.model_dump(mode="json", exclude_unset=True)

    assert validated.type == "resource.updated"
    assert validated.schema_version == 1
    assert UUID(envelope["event_id"]) == event.event_id
    assert envelope["data"] == {
        "resource_id": "T01",
        "resource_type": "TRUCK",
        "version": 9,
        "state": {"fuel_pct": 62.5},
    }
    with pytest.raises(ValidationError):
        ResourceStateEvent.model_validate_json(serialized.replace('"schema_version":1', '"schema_version":2'))


def test_resource_state_event_requires_a_valid_state_delta():
    with pytest.raises(ValidationError):
        ResourceStateEvent.create(
            resource_id="T01",
            resource_type="TRUCK",
            version=1,
            state={},
            ts=datetime.now(timezone.utc),
        )
    with pytest.raises(ValidationError):
        ResourceStateEvent.create(
            resource_id="T01",
            resource_type="TRUCK",
            version=1,
            state={"fuel_pct": 101},
            ts=datetime.now(timezone.utc),
        )


def test_redis_publisher_uses_dedicated_channel_and_fails_best_effort(monkeypatch, caplog):
    published = []
    monkeypatch.setattr(realtime, "RESOURCE_STATE_CHANNEL", RESOURCE_STATE_CHANNEL)

    class RedisClient:
        def publish(self, channel, message):
            published.append((channel, message))

    monkeypatch.setattr("app.realtime.publisher.get_redis_client", lambda: RedisClient())
    event = sample_event()
    assert publish_resource_state_event(event) is True
    assert published == [(RESOURCE_STATE_CHANNEL, event.serialize())]

    class BrokenRedisClient:
        def publish(self, _channel, _message):
            raise OSError("redis unavailable")

    monkeypatch.setattr("app.realtime.publisher.get_redis_client", lambda: BrokenRedisClient())
    assert publish_resource_state_event(event) is False
    assert "exception_type=OSError" in caplog.text
    assert "redis unavailable" not in caplog.text


class FakePubSub:
    def __init__(self, event=None):
        self.messages = asyncio.Queue()
        self.closed = False
        self.channels = []
        self.event = event

    async def subscribe(self, channel):
        self.channels.append(channel)
        await self.messages.put({"type": "subscribe", "channel": channel})
        if self.event is not None:
            await self.messages.put({"type": "message", "data": self.event})

    async def get_message(self, *, ignore_subscribe_messages, timeout):
        try:
            return await asyncio.wait_for(self.messages.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    async def aclose(self):
        self.closed = True


class FakeRedisClient:
    def __init__(self, event=None):
        self.pubsub_instance = FakePubSub(event)
        self.closed = False

    def pubsub(self):
        return self.pubsub_instance

    async def aclose(self):
        self.closed = True


class FakeSession:
    def __init__(self, role):
        self.user = SimpleNamespace(id=1, role=role, active=True, account_status="ACTIVE")
        self.closed = False

    def get(self, _model, user_id):
        return self.user if user_id == 1 else None

    def close(self):
        self.closed = True


def setup_websocket(monkeypatch, role="PORT_OPERATOR", *, event=None):
    session = FakeSession(role)
    redis_clients = []
    monkeypatch.setattr(realtime, "get_session_factory", lambda: lambda: session)

    def create_client():
        client = FakeRedisClient(event=event)
        redis_clients.append(client)
        return client

    monkeypatch.setattr(realtime, "create_async_redis_client", create_client)
    token, _ttl = create_access_token(1)
    return token, session, redis_clients


def authenticate(socket, token):
    socket.send_json({"type": "authenticate", "access_token": token})


def test_authenticated_websocket_receives_resource_event_and_cleans_up(monkeypatch):
    event = sample_event()
    token, session, redis_clients = setup_websocket(monkeypatch, event=event.serialize())
    with TestClient(app).websocket_connect("/api/ws/resource-state") as socket:
        authenticate(socket, token)
        assert socket.receive_json() == {"type": "connection.ready", "schema_version": 1}
        message = socket.receive_json()
        assert message["event_id"] == str(event.event_id)
        assert message["data"]["resource_id"] == "T01"
        assert message["data"]["state"] == {"fuel_pct": 62.5}

    assert session.closed
    assert len(redis_clients) == 1
    assert redis_clients[0].pubsub_instance.channels == [RESOURCE_STATE_CHANNEL]
    assert redis_clients[0].pubsub_instance.closed
    assert redis_clients[0].closed


def test_websocket_closes_after_account_is_disabled(monkeypatch):
    token, session, _clients = setup_websocket(monkeypatch)
    monkeypatch.setattr(realtime, "AUTH_RECHECK_INTERVAL_SECONDS", 0)
    with TestClient(app).websocket_connect("/api/ws/resource-state") as socket:
        authenticate(socket, token)
        assert socket.receive_json() == {"type": "connection.ready", "schema_version": 1}
        session.user.account_status = "DISABLED"
        session.user.active = False
        with pytest.raises(WebSocketDisconnect) as disconnected:
            socket.receive_json()
        assert disconnected.value.code == 4401


def test_unauthenticated_websocket_is_rejected_before_redis_subscription(monkeypatch):
    _token, _session, redis_clients = setup_websocket(monkeypatch)
    with TestClient(app).websocket_connect("/api/ws/resource-state") as socket:
        socket.send_json({"type": "authenticate", "access_token": "invalid-token"})
        with pytest.raises(WebSocketDisconnect) as disconnected:
            socket.receive_json()
        assert disconnected.value.code == 4401
    assert redis_clients == []


def test_unknown_role_is_rejected_without_changing_defined_role_policy(monkeypatch):
    token, _session, redis_clients = setup_websocket(monkeypatch, role="UNKNOWN_ROLE")
    with TestClient(app).websocket_connect("/api/ws/resource-state") as socket:
        authenticate(socket, token)
        with pytest.raises(WebSocketDisconnect) as disconnected:
            socket.receive_json()
        assert disconnected.value.code == 4403
    assert redis_clients == []


def test_websocket_stream_supports_multiple_authenticated_clients(monkeypatch):
    event = sample_event().serialize()
    session = FakeSession("EQUIPMENT_OPERATOR")
    clients = []
    monkeypatch.setattr(realtime, "get_session_factory", lambda: lambda: session)

    def create_client():
        client = FakeRedisClient(event=event)
        clients.append(client)
        return client

    monkeypatch.setattr(realtime, "create_async_redis_client", create_client)
    token, _ttl = create_access_token(1)
    with TestClient(app) as test_client:
        with test_client.websocket_connect("/api/ws/resource-state") as first:
            authenticate(first, token)
            assert first.receive_json()["type"] == "connection.ready"
            with test_client.websocket_connect("/api/ws/resource-state") as second:
                authenticate(second, token)
                assert second.receive_json()["type"] == "connection.ready"
                assert first.receive_json()["data"]["resource_id"] == "T01"
                assert second.receive_json()["data"]["resource_id"] == "T01"
    assert len(clients) == 2
    assert all(client.closed and client.pubsub_instance.closed for client in clients)


def test_websocket_recreates_redis_subscription_after_connection_failure(monkeypatch):
    token, _session, _unused = setup_websocket(monkeypatch)

    class FailingPubSub(FakePubSub):
        async def subscribe(self, _channel):
            raise OSError("redis unavailable")

    class ReconnectingRedisClient:
        def __init__(self):
            self.pubsubs = [FailingPubSub(), FakePubSub(event=sample_event().serialize())]
            self.created_pubsubs = list(self.pubsubs)
            self.closed = False

        def pubsub(self):
            return self.pubsubs.pop(0)

        async def aclose(self):
            self.closed = True

    redis_client = ReconnectingRedisClient()
    monkeypatch.setattr(realtime, "create_async_redis_client", lambda: redis_client)
    with TestClient(app).websocket_connect("/api/ws/resource-state") as socket:
        authenticate(socket, token)
        assert socket.receive_json() == {"type": "connection.reconnecting", "schema_version": 1}
        assert socket.receive_json() == {"type": "connection.ready", "schema_version": 1}
        assert socket.receive_json()["data"]["resource_id"] == "T01"
    assert redis_client.pubsubs == []
    assert redis_client.closed
    assert all(pubsub.closed for pubsub in redis_client.created_pubsubs)


def test_websocket_stream_tolerates_client_disconnect_during_event_send():
    event = sample_event().serialize()

    class ClosedWebSocket:
        async def send_text(self, _message):
            raise RuntimeError("websocket.send after websocket.close")

    async def run_stream():
        disconnect_task = asyncio.create_task(asyncio.Event().wait())
        pubsub = FakePubSub(event=event)
        try:
            await pubsub.subscribe(RESOURCE_STATE_CHANNEL)
            await realtime._stream_subscription(
                ClosedWebSocket(),
                pubsub,
                disconnect_task,
                    "test-token",
            )
        finally:
            disconnect_task.cancel()
            try:
                await disconnect_task
            except asyncio.CancelledError:
                pass

    asyncio.run(run_stream())


def test_websocket_rejection_tolerates_client_disconnect_during_close():
    class ClosedWebSocket:
        async def close(self, **_kwargs):
            raise RuntimeError("websocket.close after websocket.close")

    asyncio.run(realtime._reject(ClosedWebSocket(), 4401, "Authentication required"))

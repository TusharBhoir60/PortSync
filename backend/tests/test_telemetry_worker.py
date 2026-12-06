import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.telemetry import worker
from app.telemetry.ingest import TelemetryRejected


class FakeClient:
    def __init__(self, **kwargs):
        self.options = kwargs
        self.subscriptions = []
        self.ack_calls = []
        self.disconnect_calls = 0
        self._user_data = None

    def user_data_set(self, value):
        self._user_data = value

    def user_data_get(self):
        return self._user_data

    def username_pw_set(self, username, password):
        self.credentials = (username, password)

    def tls_set(self, *, ca_certs):
        self.tls_enabled = True
        self.ca_certs = ca_certs

    def reconnect_delay_set(self, **kwargs):
        self.reconnect_delays = kwargs

    def subscribe(self, subscriptions):
        self.subscriptions.append(subscriptions)
        return worker.mqtt.MQTT_ERR_SUCCESS, 1

    def ack(self, mid, qos):
        self.ack_calls.append((mid, qos, self.transaction_calls.copy()))
        return worker.mqtt.MQTT_ERR_SUCCESS

    def disconnect(self):
        self.disconnect_calls += 1
        return worker.mqtt.MQTT_ERR_SUCCESS


class Transaction:
    def __init__(self, calls, session, *, commit_error=False):
        self.calls = calls
        self.session = session
        self.commit_error = commit_error

    def __enter__(self):
        self.calls.append("begin")
        return self.session

    def __exit__(self, exc_type, _exc, _traceback):
        if exc_type is not None:
            self.calls.append("rollback")
            return False
        self.calls.append("commit_attempt" if self.commit_error else "commit")
        if self.commit_error:
            self.calls.append("rollback")
            raise RuntimeError("commit failed")
        return False


class Factory:
    def __init__(self, calls, session, *, commit_error=False):
        self.calls = calls
        self.session = session
        self.commit_error = commit_error

    def begin(self):
        return Transaction(self.calls, self.session, commit_error=self.commit_error)


def setup_worker(monkeypatch, *, commit_error=False, ingest_result="accepted", ingest_error=None):
    client = FakeClient()
    client.transaction_calls = []
    client.session = SimpleNamespace(scalar=lambda _statement: None)

    def make_client(**kwargs):
        client.options.update(kwargs)
        return client

    monkeypatch.setattr(worker.mqtt, "Client", make_client)
    monkeypatch.setattr(worker, "get_settings", lambda: SimpleNamespace(
        mqtt_username=None, mqtt_password=None, mqtt_tls=True, mqtt_ca_file="/etc/secrets/mqtt-ca.pem",
    ))
    monkeypatch.setattr(
        worker,
        "get_session_factory",
        lambda: Factory(client.transaction_calls, client.session, commit_error=commit_error),
    )

    def ingest(_session, _topic, _payload):
        client.transaction_calls.append("ingest")
        if ingest_error is not None:
            raise ingest_error
        return ingest_result

    monkeypatch.setattr(worker, "ingest_message", ingest)
    worker.build_client()
    return client


def deliver(client, *, qos=1):
    message = SimpleNamespace(
        topic="portsync/v1/truck/T01/fuel",
        payload=json.dumps({
            "device_id": "worker-test-device",
            "resource_id": "T01",
            "seq": 1,
            "ts": datetime.now(timezone.utc).isoformat(),
            "metric": "fuel",
            "value": 72,
            "unit": "percent",
            "source": "real",
        }).encode(),
        mid=17,
        qos=qos,
    )
    client.on_message(client, None, message)
    return message


def test_worker_uses_manual_ack_and_persistent_mqtt_session(monkeypatch):
    client = setup_worker(monkeypatch)
    assert client.options["manual_ack"] is True
    assert client.options["clean_session"] is False
    assert client.options["client_id"] == "portsync-telemetry-ingest"
    assert client.tls_enabled is True
    assert client.ca_certs == "/etc/secrets/mqtt-ca.pem"


def test_worker_subscribes_only_documented_topics_at_qos_one(monkeypatch):
    client = setup_worker(monkeypatch)
    client.on_connect(client, None, None, SimpleNamespace(is_failure=False), None)
    assert not worker.worker_is_ready(client)
    assert client.subscriptions == [list(worker.TELEMETRY_SUBSCRIPTIONS)]
    assert {topic for topic, _qos in client.subscriptions[0]} == {
        "portsync/v1/crane/+/vibration",
        "portsync/v1/crane/+/temperature",
        "portsync/v1/crane/+/current",
        "portsync/v1/truck/+/fuel",
        "portsync/v1/truck/+/location",
        "portsync/v1/gate/+/rfid",
    }
    assert {qos for _topic, qos in client.subscriptions[0]} == {1}


def test_worker_becomes_ready_only_after_all_subscriptions_are_accepted(monkeypatch, caplog):
    caplog.set_level("INFO", logger="portsync.telemetry.worker")
    client = setup_worker(monkeypatch)
    client.on_connect(client, None, None, SimpleNamespace(is_failure=False), None)
    assert not worker.worker_is_ready(client)

    accepted = [SimpleNamespace(value=1, is_failure=False) for _ in worker.TELEMETRY_SUBSCRIPTIONS]
    client.on_subscribe(client, None, 1, accepted, None)

    assert worker.worker_is_ready(client)
    assert caplog.text.count("MQTT subscription accepted:") == len(worker.TELEMETRY_SUBSCRIPTIONS)
    assert "worker is ready" in caplog.text


def test_rejected_subscription_keeps_worker_not_ready(monkeypatch, caplog):
    client = setup_worker(monkeypatch)
    client.on_connect(client, None, None, SimpleNamespace(is_failure=False), None)
    results = [SimpleNamespace(value=1, is_failure=False) for _ in worker.TELEMETRY_SUBSCRIPTIONS]
    results[2] = SimpleNamespace(value=128, is_failure=True)

    client.on_subscribe(client, None, 1, results, None)

    assert not worker.worker_is_ready(client)
    assert "MQTT subscription rejected: topic=portsync/v1/crane/+/current" in caplog.text
    assert "subscriptions failed" in caplog.text


def test_insufficient_granted_qos_keeps_worker_not_ready(monkeypatch, caplog):
    client = setup_worker(monkeypatch)
    client.on_connect(client, None, None, SimpleNamespace(is_failure=False), None)
    results = [SimpleNamespace(value=1, is_failure=False) for _ in worker.TELEMETRY_SUBSCRIPTIONS]
    results[0] = SimpleNamespace(value=0, is_failure=False)

    client.on_subscribe(client, None, 1, results, None)

    assert not worker.worker_is_ready(client)
    assert "MQTT subscription granted insufficient QoS" in caplog.text
    assert "required=1 granted=0" in caplog.text


def test_readiness_resets_on_reconnect_and_returns_after_resubscription(monkeypatch):
    client = setup_worker(monkeypatch)
    accepted = [SimpleNamespace(value=1, is_failure=False) for _ in worker.TELEMETRY_SUBSCRIPTIONS]
    client.on_connect(client, None, None, SimpleNamespace(is_failure=False), None)
    client.on_subscribe(client, None, 1, accepted, None)
    assert worker.worker_is_ready(client)

    client.on_disconnect(client, None, None, SimpleNamespace(is_failure=True), None)
    assert not worker.worker_is_ready(client)

    client.on_connect(client, None, None, SimpleNamespace(is_failure=False), None)
    assert not worker.worker_is_ready(client)
    client.on_subscribe(client, None, 1, accepted, None)
    assert worker.worker_is_ready(client)


def test_successful_persistence_is_committed_before_ack(monkeypatch):
    client = setup_worker(monkeypatch)
    deliver(client)
    assert client.transaction_calls == ["begin", "ingest", "commit"]
    assert client.ack_calls == [(17, 1, ["begin", "ingest", "commit"])]
    assert client.disconnect_calls == 0


def test_permanently_invalid_message_is_logged_and_acked(monkeypatch, caplog):
    client = setup_worker(monkeypatch, ingest_error=TelemetryRejected("invalid test payload"))
    deliver(client)
    assert client.transaction_calls == ["begin", "ingest", "rollback"]
    assert client.ack_calls == [(17, 1, ["begin", "ingest", "rollback"])]
    assert "permanently rejected and discarded" in caplog.text
    assert "portsync/v1/truck/T01/fuel" in caplog.text


def test_duplicate_is_acked_after_transaction_completes(monkeypatch):
    client = setup_worker(monkeypatch, ingest_result="duplicate")
    deliver(client)
    assert client.transaction_calls == ["begin", "ingest", "commit"]
    assert client.ack_calls == [(17, 1, ["begin", "ingest", "commit"])]


def test_resource_state_event_publishes_only_after_successful_commit(monkeypatch):
    client = setup_worker(monkeypatch)
    resource = SimpleNamespace(id="T01", type="TRUCK", fuel_pct=50, version=4)
    client.session = SimpleNamespace(scalar=lambda _statement: resource)

    def ingest(_session, _topic, _payload):
        client.transaction_calls.append("ingest")
        resource.fuel_pct = 72
        return "accepted"

    published = []

    def publish(event):
        client.transaction_calls.append("publish")
        published.append(event)
        return True

    monkeypatch.setattr(worker, "ingest_message", ingest)
    monkeypatch.setattr(worker, "publish_resource_state_event", publish)
    deliver(client)

    assert client.transaction_calls == ["begin", "ingest", "commit", "publish"]
    assert len(published) == 1
    assert published[0].data.resource_id == "T01"
    assert published[0].data.version == 4
    assert published[0].data.state.fuel_pct == 72
    assert client.ack_calls == [(17, 1, ["begin", "ingest", "commit", "publish"])]


def test_resource_state_event_is_not_published_when_commit_fails(monkeypatch):
    client = setup_worker(monkeypatch, commit_error=True)
    resource = SimpleNamespace(id="T01", type="TRUCK", fuel_pct=50, version=4)
    client.session = SimpleNamespace(scalar=lambda _statement: resource)

    def ingest(_session, _topic, _payload):
        client.transaction_calls.append("ingest")
        resource.fuel_pct = 72
        return "accepted"

    published = []
    monkeypatch.setattr(worker, "ingest_message", ingest)
    monkeypatch.setattr(worker, "publish_resource_state_event", published.append)
    deliver(client)

    assert client.transaction_calls == ["begin", "ingest", "commit_attempt", "rollback"]
    assert published == []
    assert client.ack_calls == []


def test_redis_publication_failure_does_not_roll_back_committed_ingestion(monkeypatch, caplog):
    client = setup_worker(monkeypatch)
    resource = SimpleNamespace(id="T01", type="TRUCK", fuel_pct=50, version=4)
    client.session = SimpleNamespace(scalar=lambda _statement: resource)

    def ingest(_session, _topic, _payload):
        client.transaction_calls.append("ingest")
        resource.fuel_pct = 72
        return "accepted"

    def fail_publish(_event):
        client.transaction_calls.append("publish")
        raise OSError("redis unavailable")

    monkeypatch.setattr(worker, "ingest_message", ingest)
    monkeypatch.setattr(worker, "publish_resource_state_event", fail_publish)
    deliver(client)

    assert client.transaction_calls == ["begin", "ingest", "commit", "publish"]
    assert client.ack_calls == [(17, 1, ["begin", "ingest", "commit", "publish"])]
    assert client.disconnect_calls == 0
    assert "notification failed after commit" in caplog.text


def test_unchanged_resource_snapshot_does_not_publish_event(monkeypatch):
    client = setup_worker(monkeypatch)
    resource = SimpleNamespace(id="T01", type="TRUCK", fuel_pct=72, version=4)
    client.session = SimpleNamespace(scalar=lambda _statement: resource)
    monkeypatch.setattr(worker, "ingest_message", lambda *_args: "accepted")
    published = []
    monkeypatch.setattr(worker, "publish_resource_state_event", published.append)

    deliver(client)

    assert published == []
    assert client.ack_calls


def test_database_failure_rolls_back_disconnects_and_is_not_acked(monkeypatch, caplog):
    client = setup_worker(monkeypatch, ingest_error=RuntimeError("database unavailable"))
    deliver(client)
    assert client.transaction_calls == ["begin", "ingest", "rollback"]
    assert client.ack_calls == []
    assert client.disconnect_calls == 1
    assert "delivery remains unacknowledged" in caplog.text
    assert "mid=17" in caplog.text
    assert "exception_type=RuntimeError" in caplog.text


def test_database_commit_failure_is_not_acked(monkeypatch, caplog):
    client = setup_worker(monkeypatch, commit_error=True)
    deliver(client)
    assert client.transaction_calls == ["begin", "ingest", "commit_attempt", "rollback"]
    assert client.ack_calls == []
    assert client.disconnect_calls == 1
    assert "delivery remains unacknowledged" in caplog.text


def test_worker_rejects_qos_zero_without_claiming_it_was_persisted(monkeypatch, caplog):
    client = setup_worker(monkeypatch)
    deliver(client, qos=0)
    assert client.transaction_calls == []
    assert client.ack_calls == []
    assert "QoS 1 required" in caplog.text


def test_worker_restarts_network_loop_after_requested_disconnect(monkeypatch):
    calls = []

    class LoopClient:
        def connect_async(self, host, port, *, keepalive):
            calls.append(("connect", host, port, keepalive))

        def loop_forever(self, *, retry_first_connection):
            calls.append(("loop", retry_first_connection))
            if calls.count(("loop", True)) == 2:
                raise KeyboardInterrupt
            return worker.mqtt.MQTT_ERR_SUCCESS

    monkeypatch.setattr(worker, "get_settings", lambda: SimpleNamespace(mqtt_host="broker", mqtt_port=1883))
    monkeypatch.setattr(worker, "build_client", LoopClient)
    monkeypatch.setattr(worker.time, "sleep", lambda _seconds: None)
    with pytest.raises(KeyboardInterrupt):
        worker.run_worker()
    assert calls == [
        ("connect", "broker", 1883, 60),
        ("loop", True),
        ("connect", "broker", 1883, 60),
        ("loop", True),
    ]

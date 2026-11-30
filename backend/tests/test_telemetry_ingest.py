import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier, Event, local
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.models import Resource, Telemetry
from app.telemetry import ingest
from app.telemetry.ingest import TelemetryRejected, ingest_message, parse_message

NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def body(**updates):
    message = {
        "device_id": "device-test-01",
        "resource_id": "TEL-TRUCK-01",
        "seq": 1,
        "ts": NOW.isoformat().replace("+00:00", "Z"),
        "metric": "fuel",
        "value": 72.5,
        "unit": "percent",
        "source": "real",
    }
    message.update(updates)
    return json.dumps(message, allow_nan=True).encode()


def add_resource(session, resource_id="TEL-TRUCK-01", resource_type="TRUCK"):
    resource = Resource(id=resource_id, type=resource_type)
    session.add(resource)
    session.flush()
    return resource


def test_parses_valid_contract_payload_and_five_segment_topic(monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    parsed = parse_message("portsync/v1/truck/TEL-TRUCK-01/fuel", body(), now=NOW)
    assert parsed["resource_id"] == "TEL-TRUCK-01"
    assert parsed["ts"] == NOW
    assert parsed["topic_device_type"] == "truck"


@pytest.mark.parametrize(
    ("device_type", "resource_id", "metric", "unit", "value"),
    [
        ("crane", "C1", "vibration", "mm/s", 1.25),
        ("crane", "C1", "temperature", "degC", 32.5),
        ("crane", "C1", "current", "A", 24.0),
        ("truck", "T01", "fuel", "percent", 72.5),
        ("truck", "T01", "location", "wgs84", {"lat": 1.0, "lon": 2.0}),
        ("gate", "G1", "rfid", "tag", "CONT-001"),
    ],
)
def test_accepts_every_documented_device_metric_combination(
    device_type, resource_id, metric, unit, value, monkeypatch
):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    parsed = parse_message(
        f"portsync/v1/{device_type}/{resource_id}/{metric}",
        body(resource_id=resource_id, metric=metric, unit=unit, value=value),
        now=NOW,
    )
    assert parsed["metric"] == metric


def test_rejects_payload_resource_that_differs_from_topic(monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    with pytest.raises(TelemetryRejected, match="resource ID"):
        parse_message("portsync/v1/truck/T01/fuel", body(), now=NOW)


@pytest.mark.parametrize("payload", [b"[]", b"null", b"{", b"{\"seq\":1,\"seq\":2}"])
def test_rejects_invalid_json_or_payload_shape(payload, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    with pytest.raises(TelemetryRejected):
        parse_message("portsync/v1/truck/TEL-TRUCK-01/fuel", payload, now=NOW)


def test_rejects_missing_and_extra_fields(monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    missing = json.loads(body())
    missing.pop("source")
    extra = json.loads(body()) | {"extra": "not allowed"}
    for value in (missing, extra):
        with pytest.raises(TelemetryRejected, match="fields"):
            parse_message("portsync/v1/truck/TEL-TRUCK-01/fuel", json.dumps(value).encode(), now=NOW)


@pytest.mark.parametrize(
    ("topic", "updates"),
    [
        ("portsync/v1/crane/TEL-TRUCK-01/fuel", {}),
        ("portsync/v1/truck/TEL-TRUCK-01/fuel", {"unit": "mm/s"}),
        ("portsync/v1/truck/TEL-TRUCK-01/unknown", {}),
        ("portsync/v1/gate/TEL-TRUCK-01/location", {"metric": "location", "unit": "wgs84", "value": {"lat": 1, "lon": 2}}),
        ("portsync/v1/truck/TEL-TRUCK-01/fuel/extra", {}),
    ],
)
def test_rejects_unsupported_metrics_units_and_topic_mismatches(topic, updates, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    with pytest.raises(TelemetryRejected):
        parse_message(topic, body(**updates), now=NOW)


@pytest.mark.parametrize(
    ("metric", "unit", "value"),
    [
        ("fuel", "percent", 100.1),
        ("fuel", "percent", -0.1),
        ("fuel", "percent", True),
        ("vibration", "mm/s", -1),
        ("temperature", "degC", float("nan")),
        ("current", "A", float("inf")),
        ("location", "wgs84", {"lat": True, "lon": 0}),
        ("location", "wgs84", {"lat": 91, "lon": 0}),
        ("location", "wgs84", {"lat": 0, "lon": 181}),
        ("location", "wgs84", {"lat": 0, "lon": 1, "alt": 3}),
        ("rfid", "tag", "   "),
    ],
)
def test_rejects_invalid_metric_values(metric, unit, value, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    device, resource = {
        "vibration": ("crane", "TEL-CRANE-01"),
        "temperature": ("crane", "TEL-CRANE-01"),
        "current": ("crane", "TEL-CRANE-01"),
        "fuel": ("truck", "TEL-TRUCK-01"),
        "location": ("truck", "TEL-TRUCK-01"),
        "rfid": ("gate", "TEL-GATE-01"),
    }[metric]
    topic = f"portsync/v1/{device}/{resource}/{metric}"
    with pytest.raises(TelemetryRejected):
        parse_message(topic, body(resource_id=resource, metric=metric, unit=unit, value=value), now=NOW)


@pytest.mark.parametrize(
    "timestamp",
    ["2026-01-02T03:04:05", "2026-01-02 03:04:05Z", "not-a-date", "2026-02-30T03:04:05Z"],
)
def test_rejects_invalid_or_timezone_free_timestamps(timestamp, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    with pytest.raises(TelemetryRejected):
        parse_message("portsync/v1/truck/TEL-TRUCK-01/fuel", body(ts=timestamp), now=NOW)


def test_rejects_sequence_outside_database_type(monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    with pytest.raises(TelemetryRejected):
        parse_message("portsync/v1/truck/TEL-TRUCK-01/fuel", body(seq=2**63), now=NOW)


@pytest.mark.parametrize("app_env", ["production", "prod", "live"])
def test_rejects_synthetic_source_in_production_modes(app_env, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env=app_env))
    with pytest.raises(TelemetryRejected, match="synthetic"):
        parse_message(
            "portsync/v1/truck/TEL-TRUCK-01/fuel",
            body(source="synthetic"),
            now=NOW,
        )


def test_rejects_readings_more_than_five_seconds_in_future(monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    future = (NOW + timedelta(seconds=6)).isoformat().replace("+00:00", "Z")
    with pytest.raises(TelemetryRejected, match="future"):
        parse_message("portsync/v1/truck/TEL-TRUCK-01/fuel", body(ts=future), now=NOW)


def test_persists_valid_reading_and_updates_fuel_snapshot(override_db, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    session = override_db
    resource = add_resource(session)
    result = ingest_message(session, "portsync/v1/truck/TEL-TRUCK-01/fuel", body(), now=NOW)
    session.flush()
    assert result == "accepted"
    assert resource.fuel_pct == 72.5
    stored = session.scalar(select(Telemetry).where(Telemetry.device_id == "device-test-01"))
    assert stored is not None
    assert stored.ts == NOW
    assert stored.source == "real"


def test_duplicate_sequence_with_changed_timestamp_is_ignored(override_db, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    session = override_db
    add_resource(session)
    topic = "portsync/v1/truck/TEL-TRUCK-01/fuel"
    assert ingest_message(session, topic, body(), now=NOW) == "accepted"
    changed_timestamp = (NOW + timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
    assert ingest_message(session, topic, body(ts=changed_timestamp, value=80), now=NOW) == "duplicate"
    count = session.scalar(select(func.count()).select_from(Telemetry).where(Telemetry.device_id == "device-test-01"))
    assert count == 1


def test_late_reading_is_retained_without_replacing_newer_fuel(override_db, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    session = override_db
    resource = add_resource(session)
    topic = "portsync/v1/truck/TEL-TRUCK-01/fuel"
    newer = body(seq=2, ts=(NOW + timedelta(seconds=2)).isoformat().replace("+00:00", "Z"), value=61)
    older = body(seq=1, ts=NOW.isoformat().replace("+00:00", "Z"), value=99)
    assert ingest_message(session, topic, newer, now=NOW) == "accepted"
    assert resource.fuel_pct == 61
    assert ingest_message(session, topic, older, now=NOW) == "late"
    assert resource.fuel_pct == 61
    assert len(session.scalars(select(Telemetry).where(Telemetry.resource_id == resource.id)).all()) == 2


def test_rejects_unknown_resource_and_resource_type_mismatch(override_db, monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    session = override_db
    with pytest.raises(TelemetryRejected, match="does not exist"):
        ingest_message(session, "portsync/v1/truck/MISSING/fuel", body(resource_id="MISSING"), now=NOW)
    add_resource(session, "TEL-WRONG-TYPE", "TRUCK")
    with pytest.raises(TelemetryRejected, match="resource type"):
        ingest_message(
            session,
            "portsync/v1/crane/TEL-WRONG-TYPE/vibration",
            body(resource_id="TEL-WRONG-TYPE", metric="vibration", value=1, unit="mm/s"),
            now=NOW,
        )


def test_concurrent_duplicate_sequence_is_inserted_once(monkeypatch):
    """Independent PostgreSQL transactions serialize duplicate keys by advisory lock."""
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    engine = get_engine()
    suffix = uuid4().hex
    resource_ids = (f"TEL-RACE-A-{suffix}", f"TEL-RACE-B-{suffix}")
    device_id = f"device-race-{suffix}"
    sequence = 1
    topic_template = "portsync/v1/truck/{resource_id}/fuel"
    now = datetime.now(timezone.utc)
    payloads = {
        "leader": body(
            device_id=device_id,
            resource_id=resource_ids[0],
            seq=sequence,
            ts=now.isoformat().replace("+00:00", "Z"),
            value=70,
        ),
        "contender": body(
            device_id=device_id,
            resource_id=resource_ids[1],
            seq=sequence,
            ts=(now + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
            value=71,
        ),
    }

    # These unique resources and telemetry identity are owned by this test. The
    # two sessions hold distinct connections and the rows are removed in finally.
    with engine.begin() as connection:
        connection.execute(
            Resource.__table__.insert(),
            [{"id": resource_id, "type": "TRUCK"} for resource_id in resource_ids],
        )

    original_lock = ingest._lock_deduplication_key
    at_lock = Barrier(2)
    leader_holds_lock = Event()
    contender_calling_lock = Event()
    thread_context = local()
    backend_pids: dict[str, int] = {}

    def wait_until_contender_is_blocked(pid: int) -> None:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with engine.connect() as observer:
                wait_state = observer.execute(
                    text(
                        "SELECT wait_event_type, wait_event "
                        "FROM pg_stat_activity WHERE pid = :pid"
                    ),
                    {"pid": pid},
                ).one_or_none()
            if wait_state == ("Lock", "advisory"):
                return
            # Poll a PostgreSQL lock state rather than asserting based on a delay.
            Event().wait(0.01)
        raise AssertionError("contending transaction never waited on the advisory lock")

    def coordinated_lock(session, locked_device_id: str, locked_sequence: int) -> None:
        role = thread_context.role
        at_lock.wait(timeout=10)
        if role == "leader":
            original_lock(session, locked_device_id, locked_sequence)
            leader_holds_lock.set()
            assert contender_calling_lock.wait(timeout=10)
            wait_until_contender_is_blocked(backend_pids["contender"])
        else:
            assert leader_holds_lock.wait(timeout=10)
            contender_calling_lock.set()
            original_lock(session, locked_device_id, locked_sequence)

    monkeypatch.setattr(ingest, "_lock_deduplication_key", coordinated_lock)

    def attempt(role: str, resource_id: str) -> str:
        thread_context.role = role
        with Session(engine) as session:
            with session.begin():
                backend_pids[role] = session.scalar(text("SELECT pg_backend_pid()"))
                return ingest_message(
                    session,
                    topic_template.format(resource_id=resource_id),
                    payloads[role],
                    now=now + timedelta(seconds=2),
                )

    try:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="telemetry-dedupe") as executor:
            leader = executor.submit(attempt, "leader", resource_ids[0])
            contender = executor.submit(attempt, "contender", resource_ids[1])
            results = (leader.result(timeout=20), contender.result(timeout=20))

        assert sorted(results) == ["accepted", "duplicate"]
        with engine.connect() as connection:
            matching_count = connection.scalar(
                select(func.count())
                .select_from(Telemetry)
                .where(Telemetry.device_id == device_id, Telemetry.seq == sequence)
            )
        assert matching_count == 1
    finally:
        with engine.begin() as connection:
            connection.execute(delete(Telemetry).where(Telemetry.device_id == device_id))
            connection.execute(delete(Resource).where(Resource.id.in_(resource_ids)))

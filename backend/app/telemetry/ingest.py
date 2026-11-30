from __future__ import annotations

import json
import math
import re
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Resource, Telemetry

TOPIC_PREFIX = ("portsync", "v1")
DEVICE_METRICS = {
    "crane": {"vibration", "temperature", "current"},
    "truck": {"fuel", "location"},
    "gate": {"rfid"},
}
RESOURCE_TYPES = {"crane": "CRANE", "truck": "TRUCK", "gate": "GATE"}
METRIC_UNITS = {
    "vibration": "mm/s",
    "temperature": "degC",
    "current": "A",
    "fuel": "percent",
    "location": "wgs84",
    "rfid": "tag",
}
REQUIRED_FIELDS = {"device_id", "resource_id", "seq", "ts", "metric", "value", "unit", "source"}
RFC3339_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$",
    re.IGNORECASE,
)
MAX_SEQUENCE = (2**63) - 1


class TelemetryRejected(ValueError):
    """A telemetry message failed contract or resource validation."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise TelemetryRejected("payload contains duplicate object keys")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise TelemetryRejected("payload contains a non-JSON numeric value")


def _is_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _validate_value(metric: str, value: Any) -> None:
    if metric in {"vibration", "temperature", "current", "fuel"}:
        if not _is_number(value):
            raise TelemetryRejected(f"{metric} value must be a finite number")
        if metric == "vibration" and value < 0:
            raise TelemetryRejected("vibration cannot be negative")
        if metric == "fuel" and not 0 <= value <= 100:
            raise TelemetryRejected("fuel must be between 0 and 100")
    elif metric == "location":
        if not isinstance(value, dict) or set(value) != {"lat", "lon"}:
            raise TelemetryRejected("location must contain exactly lat and lon")
        lat, lon = value["lat"], value["lon"]
        if not _is_number(lat) or not _is_number(lon):
            raise TelemetryRejected("location coordinates must be finite numbers")
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise TelemetryRejected("location coordinates are out of range")
    elif metric == "rfid":
        if not isinstance(value, str) or not value.strip():
            raise TelemetryRejected("rfid value must be non-empty text")


def parse_topic(topic: str) -> tuple[str, str, str]:
    """Return (device type, resource ID, metric) for a supported telemetry topic."""
    if not isinstance(topic, str):
        raise TelemetryRejected("topic must be text")
    parts = topic.split("/")
    if len(parts) != 5 or tuple(parts[:2]) != TOPIC_PREFIX or any(not part for part in parts):
        raise TelemetryRejected("topic must follow portsync/v1/{device_type}/{resource_id}/{metric}")
    _, _, device_type, resource_id, metric = parts
    if device_type not in DEVICE_METRICS or metric not in DEVICE_METRICS[device_type]:
        raise TelemetryRejected("unsupported device type and metric combination")
    return device_type, resource_id, metric


def parse_message(topic: str, payload: bytes, *, now: datetime | None = None) -> dict[str, Any]:
    device_type, topic_resource_id, topic_metric = parse_topic(topic)
    if not isinstance(payload, bytes):
        raise TelemetryRejected("payload must be UTF-8 JSON bytes")
    try:
        decoded_payload = payload.decode("utf-8")
        message = json.loads(
            decoded_payload,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except TelemetryRejected:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, RecursionError) as exc:
        raise TelemetryRejected("payload must be valid UTF-8 JSON") from exc
    if not isinstance(message, dict):
        raise TelemetryRejected("payload must be a JSON object")
    if set(message) != REQUIRED_FIELDS:
        raise TelemetryRejected("payload fields do not match telemetry v1 contract")

    for field in ("device_id", "resource_id"):
        value = message[field]
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise TelemetryRejected(f"{field} must be non-empty text")
    if message["resource_id"] != topic_resource_id:
        raise TelemetryRejected("topic resource ID does not match payload")

    sequence = message["seq"]
    if isinstance(sequence, bool) or not isinstance(sequence, int) or not 0 <= sequence <= MAX_SEQUENCE:
        raise TelemetryRejected("seq must be a non-negative PostgreSQL bigint")
    if message["metric"] != topic_metric:
        raise TelemetryRejected("topic metric does not match payload")
    if message["unit"] != METRIC_UNITS[topic_metric]:
        raise TelemetryRejected("metric unit does not match telemetry contract")
    if not isinstance(message["source"], str) or message["source"] not in {"real", "synthetic"}:
        raise TelemetryRejected("source must be real or synthetic")
    if message["source"] == "synthetic" and get_settings().app_env.lower() in {"production", "prod", "live"}:
        raise TelemetryRejected("synthetic telemetry is disabled in production mode")

    _validate_value(topic_metric, message["value"])
    timestamp_value = message["ts"]
    if not isinstance(timestamp_value, str) or not RFC3339_TIMESTAMP.fullmatch(timestamp_value):
        raise TelemetryRejected("ts must be an ISO 8601 date-time with a timezone")
    try:
        timestamp = datetime.fromisoformat(timestamp_value[:-1] + "+00:00" if timestamp_value[-1:].lower() == "z" else timestamp_value)
    except ValueError as exc:
        raise TelemetryRejected("ts must be a valid ISO 8601 date-time") from exc
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise TelemetryRejected("ts must include a timezone")
    timestamp = timestamp.astimezone(timezone.utc)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if timestamp > current.astimezone(timezone.utc) + timedelta(seconds=5):
        raise TelemetryRejected("ts is more than 5 seconds in the future")

    message["ts"] = timestamp
    message["topic_device_type"] = device_type
    return message


def _lock_deduplication_key(session: Session, device_id: str, sequence: int) -> None:
    # The existing partitioned table cannot enforce UNIQUE(device_id, seq) at
    # the parent-table level because its primary key includes ts. This
    # transaction-scoped advisory lock serializes this worker's dedupe check.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:dedupe_key, 0))"),
        {"dedupe_key": f"portsync-telemetry:{device_id}:{sequence}"},
    )


def ingest_message(session: Session, topic: str, payload: bytes, *, now: datetime | None = None) -> str:
    message = parse_message(topic, payload, now=now)
    resource = session.scalar(
        select(Resource).where(Resource.id == message["resource_id"]).with_for_update()
    )
    if resource is None:
        raise TelemetryRejected("resource does not exist")
    expected_type = RESOURCE_TYPES[message["topic_device_type"]]
    if resource.type != expected_type:
        raise TelemetryRejected("topic device type does not match resource type")

    _lock_deduplication_key(session, message["device_id"], message["seq"])
    duplicate = session.scalar(
        select(Telemetry.device_id)
        .where(Telemetry.device_id == message["device_id"], Telemetry.seq == message["seq"])
        .limit(1)
    )
    if duplicate is not None:
        return "duplicate"

    reading = Telemetry(
        device_id=message["device_id"],
        seq=message["seq"],
        ts=message["ts"],
        resource_id=message["resource_id"],
        metric=message["metric"],
        value=message["value"],
        unit=message["unit"],
        source=message["source"],
    )
    session.add(reading)
    session.flush()

    latest = session.scalar(
        select(Telemetry)
        .where(Telemetry.resource_id == resource.id, Telemetry.metric == message["metric"])
        .order_by(Telemetry.ts.desc(), Telemetry.seq.desc())
        .limit(1)
    )
    if latest and latest.device_id == message["device_id"] and latest.seq == message["seq"]:
        if message["metric"] == "fuel":
            resource.fuel_pct = Decimal(str(message["value"]))
        return "accepted"
    return "late"

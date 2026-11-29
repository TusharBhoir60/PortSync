from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Resource, Telemetry

METRIC_UNITS = {
    "vibration": "mm/s",
    "temperature": "degC",
    "current": "A",
    "fuel": "percent",
    "location": "wgs84",
    "rfid": "tag",
}
TOPIC_PREFIX = "portsync/v1"


class TelemetryRejected(ValueError):
    """A telemetry message failed contract or resource validation."""


def _validate_value(metric: str, value: Any) -> None:
    if metric in {"vibration", "temperature", "current", "fuel"}:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TelemetryRejected(f"{metric} value must be numeric")
        if metric == "vibration" and value < 0:
            raise TelemetryRejected("vibration cannot be negative")
        if metric == "fuel" and not 0 <= value <= 100:
            raise TelemetryRejected("fuel must be between 0 and 100")
    elif metric == "location":
        if not isinstance(value, dict) or set(value) != {"lat", "lon"}:
            raise TelemetryRejected("location must contain exactly lat and lon")
        lat, lon = value["lat"], value["lon"]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (lat, lon)):
            raise TelemetryRejected("location coordinates must be numeric")
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise TelemetryRejected("location coordinates are out of range")
    elif metric == "rfid":
        if not isinstance(value, str) or not value.strip():
            raise TelemetryRejected("rfid value must be non-empty text")


def parse_message(topic: str, payload: bytes, *, now: datetime | None = None) -> dict[str, Any]:
    parts = topic.split("/")
    if len(parts) != 6 or parts[:2] != ["portsync", "v1"]:
        raise TelemetryRejected("topic must follow portsync/v1/{crane|truck|gate}/{id}/{metric}")
    device_type, resource_id, topic_metric = parts[2], parts[3], parts[4] if len(parts) == 5 else parts[5]
    if device_type not in {"crane", "truck", "gate"}:
        raise TelemetryRejected("unsupported telemetry topic device type")
    try:
        message = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TelemetryRejected("payload must be valid UTF-8 JSON") from exc
    if not isinstance(message, dict):
        raise TelemetryRejected("payload must be a JSON object")
    required = {"device_id", "resource_id", "seq", "ts", "metric", "value", "unit", "source"}
    if set(message) != required:
        raise TelemetryRejected("payload fields do not match telemetry v1 contract")
    if not isinstance(message["device_id"], str) or not message["device_id"].strip():
        raise TelemetryRejected("device_id must be non-empty text")
    if message["resource_id"] != resource_id:
        raise TelemetryRejected("topic resource ID does not match payload")
    if isinstance(message["seq"], bool) or not isinstance(message["seq"], int) or message["seq"] < 0:
        raise TelemetryRejected("seq must be a non-negative integer")
    if message["metric"] != topic_metric or topic_metric not in METRIC_UNITS:
        raise TelemetryRejected("topic metric does not match payload")
    if message["unit"] != METRIC_UNITS[topic_metric]:
        raise TelemetryRejected("metric unit does not match telemetry contract")
    if message["source"] not in {"real", "synthetic"}:
        raise TelemetryRejected("source must be real or synthetic")
    if message["source"] == "synthetic" and get_settings().app_env.lower() in {"production", "prod"}:
        raise TelemetryRejected("synthetic telemetry is disabled in production")
    _validate_value(topic_metric, message["value"])
    try:
        timestamp = datetime.fromisoformat(message["ts"].replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise TelemetryRejected("ts must be an ISO 8601 timestamp") from exc
    if timestamp.tzinfo is None:
        raise TelemetryRejected("ts must include a timezone")
    current = now or datetime.now(timezone.utc)
    if timestamp > current + timedelta(seconds=5):
        raise TelemetryRejected("ts is more than 5 seconds in the future")
    message["ts"] = timestamp.astimezone(timezone.utc)
    message["topic_device_type"] = device_type
    return message


def ingest_message(session: Session, topic: str, payload: bytes, *, now: datetime | None = None) -> str:
    message = parse_message(topic, payload, now=now)
    resource = session.get(Resource, message["resource_id"])
    if resource is None:
        raise TelemetryRejected("resource does not exist")
    expected_type = {"crane": "CRANE", "truck": "TRUCK", "gate": "GATE"}[message["topic_device_type"]]
    if resource.type != expected_type:
        raise TelemetryRejected("topic device type does not match resource type")

    duplicate = session.scalar(
        select(Telemetry.device_id).where(
            Telemetry.device_id == message["device_id"],
            Telemetry.seq == message["seq"],
        ).limit(1)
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

    # Late readings remain durable history but never overwrite a newer snapshot.
    latest = session.scalar(
        select(Telemetry)
        .where(
            Telemetry.resource_id == resource.id,
            Telemetry.metric == message["metric"],
        )
        .order_by(Telemetry.ts.desc(), Telemetry.seq.desc())
        .limit(1)
    )
    if latest and latest.device_id == message["device_id"] and latest.seq == message["seq"]:
        if message["metric"] == "fuel":
            resource.fuel_pct = message["value"]
        return "accepted"
    return "late"

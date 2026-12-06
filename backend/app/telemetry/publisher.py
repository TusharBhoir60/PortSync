from __future__ import annotations

import argparse
import json
import logging
import random
import threading
import time
from datetime import datetime, timezone
from typing import NamedTuple

import paho.mqtt.client as mqtt

from app.core.config import get_settings

logger = logging.getLogger("portsync.telemetry.publisher")

# These are illustrative generator bounds for local synthetic demonstrations,
# not equipment calibration, operating limits, or observed port readings.
DEMO_RANGES = {
    "vibration": (0.2, 4.0),
    "temperature": (18.0, 45.0),
    "current": (10.0, 80.0),
    "fuel": (20.0, 100.0),
}
CRANE_METRICS = (("vibration", "mm/s"), ("temperature", "degC"), ("current", "A"))


class PublishedSample(NamedTuple):
    topic: str
    payload: bytes


def build_synthetic_messages(seed: int, timestamp: datetime, cycle: int = 0) -> list[PublishedSample]:
    """Build a repeatable, explicitly synthetic fleet snapshot for one cycle."""
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    if cycle < 0:
        raise ValueError("cycle must be non-negative")

    rng = random.Random(seed + cycle)
    utc_timestamp = timestamp.astimezone(timezone.utc)
    timestamp_text = utc_timestamp.isoformat().replace("+00:00", "Z")
    # Include UTC epoch milliseconds so a later publisher process does not
    # restart a device sequence at 1 and have all later samples deduplicated.
    sequence_base = int(utc_timestamp.timestamp() * 1000) * 100
    samples: list[PublishedSample] = []
    for index in range(1, 5):
        resource_id = f"C{index}"
        device_id = f"synthetic-crane-{resource_id}"
        for metric_index, (metric, unit) in enumerate(CRANE_METRICS, start=1):
            low, high = DEMO_RANGES[metric]
            value = round(rng.uniform(low, high), 2)
            message = {
                "device_id": device_id,
                "resource_id": resource_id,
                "seq": sequence_base + cycle * len(CRANE_METRICS) + metric_index,
                "ts": timestamp_text,
                "metric": metric,
                "value": value,
                "unit": unit,
                "source": "synthetic",
            }
            samples.append(PublishedSample(
                f"portsync/v1/crane/{resource_id}/{metric}",
                json.dumps(message, separators=(",", ":"), sort_keys=True).encode("utf-8"),
            ))

    low, high = DEMO_RANGES["fuel"]
    for index in range(1, 17):
        resource_id = f"T{index:02d}"
        message = {
            "device_id": f"synthetic-truck-{resource_id}",
            "resource_id": resource_id,
            "seq": sequence_base + cycle + 1,
            "ts": timestamp_text,
            "metric": "fuel",
            "value": round(rng.uniform(low, high), 2),
            "unit": "percent",
            "source": "synthetic",
        }
        samples.append(PublishedSample(
            f"portsync/v1/truck/{resource_id}/fuel",
            json.dumps(message, separators=(",", ":"), sort_keys=True).encode("utf-8"),
        ))
    return samples


def _connect_client() -> tuple[mqtt.Client, threading.Event]:
    settings = get_settings()
    if settings.app_env.lower() in {"production", "prod", "live"}:
        raise RuntimeError("synthetic telemetry publisher is disabled in production mode")

    connected = threading.Event()
    failures: list[str] = []
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="portsync-synthetic-telemetry-publisher",
        protocol=mqtt.MQTTv311,
    )
    if settings.mqtt_username:
        password = settings.mqtt_password.get_secret_value() if settings.mqtt_password else None
        client.username_pw_set(settings.mqtt_username, password)
    if settings.mqtt_tls:
        client.tls_set(ca_certs=settings.mqtt_ca_file)

    def on_connect(
        _client: mqtt.Client,
        _userdata: object,
        _flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        _properties: mqtt.Properties | None,
    ) -> None:
        if reason_code.is_failure:
            failures.append(str(reason_code))
        else:
            connected.set()

    client.on_connect = on_connect
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    client.loop_start()
    if not connected.wait(settings.mqtt_connect_timeout_seconds):
        client.disconnect()
        client.loop_stop()
        detail = failures[0] if failures else "connection timed out"
        raise ConnectionError(f"MQTT connection failed: {detail}")
    return client, connected


def publish_cycle(client: mqtt.Client, *, seed: int, cycle: int, timeout: float) -> int:
    now = datetime.now(timezone.utc)
    samples = build_synthetic_messages(seed, now, cycle)
    for sample in samples:
        info = client.publish(sample.topic, sample.payload, qos=1, retain=False)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(f"MQTT publish failed for topic {sample.topic}")
        info.wait_for_publish(timeout=timeout)
        if not info.is_published():
            raise TimeoutError(f"MQTT publish acknowledgement timed out for topic {sample.topic}")
    return len(samples)


def run_publisher(*, seed: int = 42, once: bool = False, interval_seconds: float = 10.0) -> None:
    if interval_seconds <= 0:
        raise ValueError("interval-seconds must be greater than zero")
    settings = get_settings()
    client, _connected = _connect_client()
    cycle = 0
    try:
        while True:
            count = publish_cycle(
                client,
                seed=seed,
                cycle=cycle,
                timeout=settings.mqtt_connect_timeout_seconds,
            )
            logger.info("Published %s explicitly synthetic demo readings (seed=%s cycle=%s)", count, seed, cycle)
            if once:
                return
            cycle += 1
            time.sleep(interval_seconds)
    finally:
        client.disconnect()
        client.loop_stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish explicitly synthetic PortSync fleet demo telemetry")
    parser.add_argument("--seed", type=int, default=42, help="random seed for reproducible demo values")
    parser.add_argument("--once", action="store_true", help="publish one 20-resource sample cycle and exit")
    parser.add_argument("--interval-seconds", type=float, default=10.0, help="demo cycle pacing in continuous mode")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run_publisher(seed=args.seed, once=args.once, interval_seconds=args.interval_seconds)


if __name__ == "__main__":
    main()

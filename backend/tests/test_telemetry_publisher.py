import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.telemetry import ingest
from app.telemetry import publisher
from app.telemetry.publisher import build_synthetic_messages


def test_synthetic_publisher_is_seeded_and_covers_expected_fleet(monkeypatch):
    monkeypatch.setattr(ingest, "get_settings", lambda: SimpleNamespace(app_env="development"))
    timestamp = datetime(2026, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
    first = build_synthetic_messages(17, timestamp)
    repeated = build_synthetic_messages(17, timestamp)
    assert first == repeated
    assert len(first) == 28
    assert len({sample.topic.split("/")[3] for sample in first if "/crane/" in sample.topic}) == 4
    assert len({sample.topic.split("/")[3] for sample in first if "/truck/" in sample.topic}) == 16
    assert all(json.loads(sample.payload)["source"] == "synthetic" for sample in first)
    assert all(parse["source"] == "synthetic" for parse in (
        ingest.parse_message(sample.topic, sample.payload, now=timestamp) for sample in first
    ))


def test_synthetic_publisher_cycles_use_distinct_sequences_and_seeded_values():
    timestamp = datetime(2026, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
    cycle_zero = build_synthetic_messages(17, timestamp, cycle=0)
    cycle_one = build_synthetic_messages(17, timestamp, cycle=1)
    first_zero = json.loads(cycle_zero[0].payload)
    first_one = json.loads(cycle_one[0].payload)
    assert first_one["seq"] == first_zero["seq"] + 3
    assert first_zero["value"] != first_one["value"]
    assert first_zero["source"] == first_one["source"] == "synthetic"


def test_synthetic_publisher_refuses_production_mode(monkeypatch):
    monkeypatch.setattr(publisher, "get_settings", lambda: SimpleNamespace(app_env="production"))
    with pytest.raises(RuntimeError, match="disabled in production"):
        publisher._connect_client()

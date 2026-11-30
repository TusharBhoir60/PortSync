from datetime import datetime, timedelta, timezone

import anyio
import httpx
import pytest
from psycopg.types.range import Range
from sqlalchemy import func, select

from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import (
    Container,
    Dispatch,
    Event,
    Job,
    Plan,
    Reservation,
    Resource,
    User,
    Vessel,
    VesselVisit,
    YardSlot,
)


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return anyio.run(call)


@pytest.fixture
def read_headers(override_db):
    user = User(
        name="Validation Reader",
        email="validation-reader@example.test",
        password_hash=hash_password("test-passphrase"),
        role="EQUIPMENT_OPERATOR",
        active=True,
    )
    override_db.add(user)
    override_db.flush()
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def test_valid_existing_operational_references_return_valid(read_headers, override_db):
    vessel = Vessel(imo="VALIDATION-IMO-1", name="Validation Vessel")
    resource = Resource(id="VALIDATION-TRUCK-1", type="TRUCK", status="AVAILABLE")
    override_db.add_all([vessel, resource])
    override_db.flush()
    visit = VesselVisit(vessel_id=vessel.id, eta=datetime.now(timezone.utc), status="APPROACHING")
    container = Container(
        id="VALIDATION-CONT-1", visit_id=None, type="DRY", size_ft=20, weight_kg=1000,
        status="WAITING", clearance="CLEARED",
    )
    override_db.add_all([visit, container])
    override_db.flush()

    response = request(
        "POST", "/api/operations/validate", headers=read_headers,
        json={"resource_ids": [resource.id], "visit_ids": [visit.id], "container_ids": [container.id]},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "VALID"
    assert body["valid"] is True
    assert body["findings"] == []
    assert {"resource_exists", "resource_operational_status", "vessel_visit_exists_and_references_vessel"} <= set(body["assessed_rules"])


def test_missing_and_inactive_resources_and_invalid_references_report_multiple_findings(read_headers, override_db):
    override_db.add(Resource(id="VALIDATION-FAULTY-1", type="CRANE", status="FAULT"))
    override_db.flush()

    response = request(
        "POST", "/api/operations/validate", headers=read_headers,
        json={
            "resource_ids": ["VALIDATION-MISSING-1", "VALIDATION-FAULTY-1"],
            "visit_ids": [987654321],
            "container_ids": ["VALIDATION-MISSING-CONT"],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "INVALID"
    assert body["valid"] is False
    assert {finding["code"] for finding in body["findings"]} == {
        "RESOURCE_NOT_FOUND", "RESOURCE_NOT_AVAILABLE", "VESSEL_VISIT_NOT_FOUND", "CONTAINER_NOT_FOUND",
    }
    assert all({"severity", "entity_type", "entity_id", "message", "constraint", "suggested_correction"} <= set(finding) for finding in body["findings"])


def test_cancelled_visit_and_active_reservation_overlap_are_rejected(read_headers, override_db):
    resource = Resource(id="VALIDATION-RESERVED-1", type="BERTH", status="AVAILABLE")
    vessel = Vessel(imo="VALIDATION-IMO-2", name="Cancelled Visit Vessel")
    override_db.add_all([resource, vessel])
    override_db.flush()
    visit = VesselVisit(vessel_id=vessel.id, eta=datetime.now(timezone.utc), status="CANCELLED")
    plan = Plan(method="EDF", state_versions={})
    override_db.add_all([visit, plan])
    override_db.flush()
    start = datetime(2030, 1, 1, tzinfo=timezone.utc)
    end = start + timedelta(hours=2)
    override_db.add(Reservation(
        plan_id=plan.id, visit_id=visit.id, resource_id=resource.id,
        period=Range(start, end, "[)"), status="ACTIVE",
    ))
    override_db.flush()

    response = request(
        "POST", "/api/operations/validate", headers=read_headers,
        json={"reservations": [{
            "resource_id": resource.id, "visit_id": visit.id,
            "starts_at": (start + timedelta(minutes=30)).isoformat(),
            "ends_at": (end + timedelta(minutes=30)).isoformat(),
        }]},
    )

    assert response.status_code == 200, response.text
    codes = {finding["code"] for finding in response.json()["findings"]}
    assert response.json()["status"] == "INVALID"
    assert {"VISIT_NOT_SCHEDULABLE", "RESOURCE_RESERVATION_CONFLICT"} <= codes


def test_overlapping_proposed_reservations_are_reported(read_headers, override_db):
    resource = Resource(id="VALIDATION-PROPOSED-OVERLAP", type="TRUCK", status="AVAILABLE")
    vessel = Vessel(imo="VALIDATION-IMO-3", name="Overlap Vessel")
    override_db.add_all([resource, vessel])
    override_db.flush()
    visit = VesselVisit(vessel_id=vessel.id, eta=datetime.now(timezone.utc), status="WAITING")
    override_db.add(visit)
    override_db.flush()
    start = datetime(2030, 2, 1, tzinfo=timezone.utc)

    response = request(
        "POST", "/api/operations/validate", headers=read_headers,
        json={"reservations": [
            {"resource_id": resource.id, "visit_id": visit.id, "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat()},
            {"resource_id": resource.id, "visit_id": visit.id, "starts_at": (start + timedelta(hours=1)).isoformat(), "ends_at": (start + timedelta(hours=3)).isoformat()},
        ]},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "INVALID"
    assert "PROPOSED_RESERVATION_CONFLICT" in {finding["code"] for finding in response.json()["findings"]}


def test_yard_capacity_violation_and_missing_container_are_reported(read_headers, override_db):
    slot = YardSlot(id="VALIDATION-SLOT-1", block="VALIDATION-BLOCK", capacity=1, occupied=1)
    second_slot = YardSlot(id="VALIDATION-SLOT-2", block="VALIDATION-BLOCK", capacity=1, occupied=0)
    current = Container(
        id="VALIDATION-CURRENT-CONT", type="DRY", size_ft=20, weight_kg=1000,
        yard_slot_id=slot.id, status="STORED", clearance="CLEARED",
    )
    proposed = [
        Container(id=container_id, type="DRY", size_ft=20, weight_kg=1000, status="WAITING", clearance="CLEARED")
        for container_id in ("VALIDATION-NEW-CONT-1", "VALIDATION-NEW-CONT-2")
    ]
    override_db.add_all([slot, second_slot, current, *proposed])
    override_db.flush()

    response = request(
        "POST", "/api/operations/validate", headers=read_headers,
        json={"yard_assignments": [
            {"container_id": "VALIDATION-NEW-CONT-1", "yard_slot_id": slot.id},
            {"container_id": "VALIDATION-NEW-CONT-2", "yard_slot_id": slot.id},
            {"container_id": "VALIDATION-UNKNOWN-CONT", "yard_slot_id": second_slot.id},
        ]},
    )

    assert response.status_code == 200
    codes = {finding["code"] for finding in response.json()["findings"]}
    assert "YARD_SLOT_CAPACITY_EXCEEDED" in codes
    assert "CONTAINER_NOT_FOUND" in codes
    assert response.json()["status"] == "INVALID"
    assert any("compatibility" in note for note in response.json()["not_assessed"])


def test_job_dependencies_are_explicitly_unassessed(read_headers, override_db):
    container = Container(
        id="VALIDATION-JOB-CONT", type="DRY", size_ft=20, weight_kg=1000,
        status="WAITING", clearance="CLEARED",
    )
    override_db.add(container)
    override_db.flush()
    job = Job(
        container_id=container.id, origin="A", destination="B",
        release_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
        deadline_at=datetime(2030, 1, 2, tzinfo=timezone.utc), status="PENDING",
    )
    override_db.add(job)
    override_db.flush()

    response = request("POST", "/api/operations/validate", headers=read_headers, json={"job_ids": [job.id]})

    assert response.status_code == 200
    assert response.json()["valid"] is None
    assert response.json()["status"] == "INDETERMINATE"
    assert response.json()["findings"] == []
    assert any("dependencies and sequencing" in note for note in response.json()["not_assessed"])


def test_dispatch_rail_bay_rule_and_unknown_container(read_headers, override_db):
    resource = Resource(id="VALIDATION-CRANE-AS-BAY", type="CRANE", status="AVAILABLE")
    override_db.add(resource)
    override_db.flush()

    response = request(
        "POST", "/api/operations/validate", headers=read_headers,
        json={"dispatches": [{"container_id": "VALIDATION-UNKNOWN-DISPATCH", "mode": "RAIL", "bay_id": resource.id}]},
    )

    assert response.status_code == 200
    codes = {finding["code"] for finding in response.json()["findings"]}
    assert {"CONTAINER_NOT_FOUND", "INVALID_DISPATCH_BAY_TYPE"} <= codes


def test_unauthenticated_validation_is_rejected(read_headers):
    response = request("POST", "/api/operations/validate", json={"resource_ids": ["ANY"]})
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


def test_validation_does_not_mutate_operational_records(read_headers, override_db):
    resource = Resource(id="VALIDATION-READ-ONLY", type="TRUCK", status="AVAILABLE")
    override_db.add(resource)
    override_db.flush()
    before = {
        "resources": override_db.scalar(select(func.count(Resource.id))),
        "visits": override_db.scalar(select(func.count(VesselVisit.id))),
        "containers": override_db.scalar(select(func.count(Container.id))),
        "jobs": override_db.scalar(select(func.count(Job.id))),
        "reservations": override_db.scalar(select(func.count(Reservation.id))),
        "yard_slots": override_db.scalar(select(func.count(YardSlot.id))),
        "events": override_db.scalar(select(func.count(Event.id))),
        "dispatches": override_db.scalar(select(func.count(Dispatch.id))),
    }

    response = request(
        "POST", "/api/operations/validate", headers=read_headers,
        json={"resource_ids": [resource.id], "reservations": [{
            "resource_id": resource.id, "visit_id": 123456789,
            "starts_at": "2030-01-01T00:00:00Z", "ends_at": "2030-01-01T01:00:00Z",
        }]},
    )

    after = {
        "resources": override_db.scalar(select(func.count(Resource.id))),
        "visits": override_db.scalar(select(func.count(VesselVisit.id))),
        "containers": override_db.scalar(select(func.count(Container.id))),
        "jobs": override_db.scalar(select(func.count(Job.id))),
        "reservations": override_db.scalar(select(func.count(Reservation.id))),
        "yard_slots": override_db.scalar(select(func.count(YardSlot.id))),
        "events": override_db.scalar(select(func.count(Event.id))),
        "dispatches": override_db.scalar(select(func.count(Dispatch.id))),
    }
    assert response.status_code == 200
    assert before == after
    assert override_db.get(Resource, resource.id).version == 1


def test_request_is_bounded_and_requires_at_least_one_check(read_headers):
    empty = request("POST", "/api/operations/validate", headers=read_headers, json={})
    oversized = request(
        "POST", "/api/operations/validate", headers=read_headers,
        json={"resource_ids": [f"R-{index}" for index in range(101)]},
    )
    assert empty.status_code == 422
    assert oversized.status_code == 422

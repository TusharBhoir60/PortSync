from datetime import datetime, timedelta, timezone
from uuid import uuid4

import anyio
import httpx
import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token, hash_password
from app.api.dependencies import get_repeatable_read_db
from app.main import app
from app.models import (
    Capability,
    Container,
    Dispatch,
    DurationProfile,
    Event,
    Job,
    JobResourceRequirement,
    Reservation,
    Resource,
    ResourceAvailabilityWindow,
    ResourceCapability,
    User,
)


@pytest.fixture
def override_scheduling_db(override_db):
    def provide_session():
        yield override_db
    app.dependency_overrides[get_repeatable_read_db] = provide_session
    try:
        yield override_db
    finally:
        app.dependency_overrides.pop(get_repeatable_read_db, None)


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, **kwargs)
    return anyio.run(call)


def headers_for(session, role: str) -> dict[str, str]:
    user = User(name=f"Test {role}", email=f"schedule-{role.lower()}-{uuid4().hex}@example.test",
                password_hash=hash_password("test-passphrase"), role=role, active=True)
    session.add(user)
    session.flush()
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def create_job(session, *, clearance: str = "CLEARED") -> Job:
    container = Container(id=f"M43-C-{uuid4().hex[:12]}", type="TEST", size_ft=20, weight_kg=100,
                          status="WAITING", clearance=clearance)
    session.add(container)
    session.flush()
    now = datetime.now(timezone.utc)
    job = Job(container_id=container.id, origin="TEST-ORIGIN", destination="TEST-DESTINATION",
              release_at=now - timedelta(minutes=1), ready_at=now - timedelta(seconds=30),
              deadline_at=now + timedelta(hours=2), status="PENDING")
    session.add(job)
    session.flush()
    return job


def test_capability_link_and_job_requirement_authorization_and_refs(override_db):
    admin_headers = headers_for(override_db, "ADMIN")
    operator_headers = headers_for(override_db, "PORT_OPERATOR")
    equipment_headers = headers_for(override_db, "EQUIPMENT_OPERATOR")
    resource = Resource(id=f"M43-R-{uuid4().hex[:8]}", type="CRANE", status="AVAILABLE")
    job = create_job(override_db)
    override_db.add(resource)
    override_db.flush()
    original_job_status = job.status
    original_job_version = job.version
    original_container_clearance = override_db.get(Container, job.container_id).clearance
    original_resource_version = resource.version
    capability_result = request("POST", "/api/operations/scheduling/capabilities", headers=admin_headers,
                                json={"code": "TEST_MOVE", "description": "Test-only capability"})
    assert capability_result.status_code == 201, capability_result.text
    capability_id = capability_result.json()["id"]
    start = datetime.now(timezone.utc)
    end = start + timedelta(hours=2)
    link_path = f"/api/resources/{resource.id}/capabilities"
    link_payload = {"capability_id": capability_id, "starts_at": start.isoformat(),
                    "ends_at": end.isoformat(), "source": "test fixture"}
    assert request("POST", link_path, headers=equipment_headers, json=link_payload).status_code == 403
    assert request("POST", link_path, headers=admin_headers, json={**link_payload, "capability_id": 999999}).status_code == 409
    linked = request("POST", link_path, headers=admin_headers, json=link_payload)
    assert linked.status_code == 201, linked.text
    assert linked.json()["capability_code"] == "TEST_MOVE"
    requirement_path = f"/api/jobs/{job.id}/resource-requirements"
    req_payload = {"role_code": "PRIMARY", "operation_code": "MOVE", "capability_id": capability_id}
    assert request("POST", requirement_path, headers=equipment_headers, json=req_payload).status_code == 403
    created = request("POST", requirement_path, headers={**operator_headers, "If-Match": '"1"'}, json=req_payload)
    assert created.status_code == 201, created.text
    assert request("GET", requirement_path, headers=operator_headers).json()["items"][0]["capability_code"] == "TEST_MOVE"
    assert override_db.get(Job, job.id).status == original_job_status
    assert override_db.get(Job, job.id).version == original_job_version + 1
    assert override_db.get(Container, job.container_id).clearance == original_container_clearance
    assert override_db.get(Resource, resource.id).version == original_resource_version
    assert override_db.scalar(select(func.count(Reservation.id))) == 0
    assert override_db.scalar(select(func.count(Dispatch.id))) == 0


def _configure_single_role_candidate(session, job: Job, *, approved: bool = True, duration: int = 60):
    admin = headers_for(session, "ADMIN")
    operator = headers_for(session, "PORT_OPERATOR")
    resource = Resource(id=f"M43-C-{uuid4().hex[:8]}", type="CRANE", status="AVAILABLE")
    capability = Capability(code=f"CAP_{uuid4().hex[:8].upper()}", description="test-only", created_by=session.scalar(
        select(User.id).where(User.role == "ADMIN").order_by(User.id.desc())
    ))
    session.add_all([resource, capability])
    session.flush()
    start = datetime.now(timezone.utc) - timedelta(minutes=1)
    end = datetime.now(timezone.utc) + timedelta(hours=3)
    request("POST", f"/api/jobs/{job.id}/resource-requirements", headers={**operator, "If-Match": f'"{job.version}"'}, json={
        "role_code": "PRIMARY", "operation_code": "MOVE", "capability_id": capability.id,
    })
    request("POST", f"/api/resources/{resource.id}/capabilities", headers=admin, json={
        "capability_id": capability.id, "starts_at": start.isoformat(), "ends_at": end.isoformat(), "source": "test fixture",
    })
    profile = request("POST", "/api/operations/scheduling/duration-profiles", headers=admin, json={
        "operation_code": "MOVE", "role_code": "PRIMARY", "capability_id": capability.id,
        "duration_value": duration, "duration_unit": "SECOND", "starts_at": start.isoformat(), "ends_at": end.isoformat(),
        "provenance_type": "APPROVED_STUDY", "source": "test-only fixture",
    })
    assert profile.status_code == 201, profile.text
    profile_id = profile.json()["id"]
    if approved:
        approved_result = request("POST", f"/api/operations/scheduling/duration-profiles/{profile_id}/approve", headers=admin)
        assert approved_result.status_code == 200, approved_result.text
    window = request("POST", f"/api/resources/{resource.id}/availability-windows", headers=admin, json={
        "starts_at": start.isoformat(), "ends_at": end.isoformat(), "kind": "AVAILABLE", "source": "test fixture",
    })
    assert window.status_code == 201, window.text
    return resource, capability, profile_id


def test_single_role_eligible_only_with_approved_duration_and_available_resource(override_scheduling_db):
    db = override_scheduling_db
    headers = headers_for(db, "PORT_OPERATOR")
    job = create_job(db)
    resource, _, profile_id = _configure_single_role_candidate(db, job)
    starts = datetime.now(timezone.utc)
    response = request("POST", "/api/operations/scheduling/eligibility", headers=headers, json={
        "job_ids": [job.id], "starts_at": starts.isoformat(), "ends_at": (starts + timedelta(hours=1)).isoformat(),
    })
    assert response.status_code == 200, response.text
    item = response.json()["items"][0]
    assert item["status"] == "ELIGIBLE"
    assert item["requirement_role_count"] == 1
    assert item["candidate_resource_ids"] == [resource.id]
    assert item["duration_profile_id"] == profile_id
    assert item["duration_profile_version"] == 1


def test_unapproved_duration_profile_is_not_exposed_or_eligible(override_scheduling_db):
    db = override_scheduling_db
    headers = headers_for(db, "PORT_OPERATOR")
    admin = headers_for(db, "ADMIN")
    job = create_job(db)
    _resource, _capability, profile_id = _configure_single_role_candidate(db, job, approved=False)
    listed = request("GET", "/api/operations/scheduling/duration-profiles", headers=headers)
    assert listed.status_code == 200
    assert all(profile["id"] != profile_id for profile in listed.json()["items"])
    private = request("GET", "/api/operations/scheduling/duration-profiles?include_unapproved=true", headers=headers)
    assert private.status_code == 403
    visible_to_admin = request("GET", "/api/operations/scheduling/duration-profiles?include_unapproved=true", headers=admin)
    assert any(profile["id"] == profile_id and profile["approval_status"] == "DRAFT"
               for profile in visible_to_admin.json()["items"])
    starts = datetime.now(timezone.utc)
    response = request("POST", "/api/operations/scheduling/eligibility", headers=headers, json={
        "job_ids": [job.id], "starts_at": starts.isoformat(), "ends_at": (starts + timedelta(hours=1)).isoformat(),
    })
    assert response.json()["items"][0]["status"] == "INELIGIBLE"
    assert "APPROVED_DURATION_PROFILE_MISSING" in response.json()["items"][0]["reasons"]


def test_approved_duration_profile_must_cover_requested_horizon(override_scheduling_db):
    db = override_scheduling_db
    headers = headers_for(db, "PORT_OPERATOR")
    job = create_job(db)
    _configure_single_role_candidate(db, job)
    starts = datetime.now(timezone.utc)
    response = request("POST", "/api/operations/scheduling/eligibility", headers=headers, json={
        "job_ids": [job.id], "starts_at": starts.isoformat(), "ends_at": (starts + timedelta(hours=4)).isoformat(),
    })
    item = response.json()["items"][0]
    assert item["status"] == "INELIGIBLE"
    assert "APPROVED_DURATION_PROFILE_MISSING" in item["reasons"]


def test_profile_versioning_effective_periods_and_synthetic_rejection(override_db):
    admin = headers_for(override_db, "ADMIN")
    capability = Capability(code=f"VERSION_{uuid4().hex[:8].upper()}", description="test", created_by=override_db.scalar(
        select(User.id).where(User.role == "ADMIN").order_by(User.id.desc())
    ))
    override_db.add(capability)
    override_db.flush()
    now = datetime.now(timezone.utc)
    base = {"operation_code": "MOVE", "role_code": "PRIMARY", "capability_id": capability.id,
            "duration_value": 45, "duration_unit": "SECOND", "provenance_type": "APPROVED_STUDY",
            "source": "test-only", "starts_at": (now - timedelta(days=1)).isoformat(),
            "ends_at": now.isoformat()}
    first = request("POST", "/api/operations/scheduling/duration-profiles", headers=admin, json=base)
    second = request("POST", "/api/operations/scheduling/duration-profiles", headers=admin,
                     json={**base, "starts_at": now.isoformat(), "ends_at": (now + timedelta(days=1)).isoformat()})
    assert first.status_code == second.status_code == 201
    assert first.json()["version"] == 1
    assert second.json()["version"] == 2
    assert request("POST", f"/api/operations/scheduling/duration-profiles/{first.json()['id']}/approve", headers=admin).status_code == 200
    assert request("POST", f"/api/operations/scheduling/duration-profiles/{second.json()['id']}/approve", headers=admin).status_code == 200
    synthetic = request("POST", "/api/operations/scheduling/duration-profiles", headers=admin,
                        json={**base, "provenance_type": "SYNTHETIC", "starts_at": (now + timedelta(days=2)).isoformat(),
                              "ends_at": (now + timedelta(days=3)).isoformat()})
    assert synthetic.status_code == 201
    refused = request("POST", f"/api/operations/scheduling/duration-profiles/{synthetic.json()['id']}/approve", headers=admin)
    assert refused.status_code == 409
    assert refused.json()["code"] == "UNVERIFIED_PROFILE_PROVENANCE"


def test_overlapping_resource_windows_and_invalid_references_are_rejected(override_db):
    admin = headers_for(override_db, "ADMIN")
    resource = Resource(id=f"M43-W-{uuid4().hex[:8]}", type="TRUCK", status="AVAILABLE")
    override_db.add(resource)
    override_db.flush()
    start = datetime.now(timezone.utc)
    first = request("POST", f"/api/resources/{resource.id}/availability-windows", headers=admin, json={
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat(),
        "kind": "AVAILABLE", "source": "test fixture",
    })
    assert first.status_code == 201, first.text
    overlap = request("POST", f"/api/resources/{resource.id}/availability-windows", headers=admin, json={
        "starts_at": (start + timedelta(hours=1)).isoformat(), "ends_at": (start + timedelta(hours=3)).isoformat(),
        "kind": "MAINTENANCE", "source": "test fixture",
    })
    assert overlap.status_code == 409
    missing = request("POST", f"/api/resources/MISSING-{uuid4().hex[:6]}/availability-windows", headers=admin, json={
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat(),
        "kind": "AVAILABLE", "source": "test fixture",
    })
    assert missing.status_code == 404


def test_multiple_required_roles_are_retained_but_never_partially_eligible(override_scheduling_db):
    db = override_scheduling_db
    operator = headers_for(db, "PORT_OPERATOR")
    job = create_job(db)
    capability = Capability(code=f"MULTI_{uuid4().hex[:8].upper()}", description="test", created_by=operator_user_id(db))
    db.add(capability)
    db.flush()
    version = job.version
    for role in ("CRANE", "TRUCK"):
        response = request("POST", f"/api/jobs/{job.id}/resource-requirements", headers={**operator, "If-Match": f'"{version}"'}, json={
            "role_code": role, "operation_code": "MOVE", "capability_id": capability.id,
        })
        assert response.status_code == 201, response.text
        version += 1
    starts = datetime.now(timezone.utc)
    response = request("POST", "/api/operations/scheduling/eligibility", headers=operator, json={
        "job_ids": [job.id], "starts_at": starts.isoformat(), "ends_at": (starts + timedelta(hours=1)).isoformat(),
    })
    item = response.json()["items"][0]
    assert item["status"] == "INELIGIBLE"
    assert item["requirement_role_count"] == 2
    assert item["candidate_resource_ids"] == []
    assert "MULTI_RESOURCE_ROLE_UNSUPPORTED" in item["reasons"]


def operator_user_id(session) -> int:
    return session.scalar(select(User.id).where(User.role == "PORT_OPERATOR").order_by(User.id.desc()))

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import anyio
import httpx
import pytest
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import Container, Dispatch, Event, Job, Resource, User, Vessel, VesselVisit, YardSlot


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    return anyio.run(call)


def headers_for(session, role: str) -> dict[str, str]:
    user = User(
        name=f"Test {role}",
        email=f"{role.lower()}-{uuid4().hex}@example.test",
        password_hash=hash_password("test-passphrase"),
        role=role,
        active=True,
    )
    session.add(user)
    session.flush()
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def test_vessel_crud_filtering_pagination_and_events(override_db):
    headers = headers_for(override_db, "PORT_OPERATOR")
    first = request("POST", "/api/vessels", headers=headers, json={"imo": "IMO-1001", "name": "Synthetic Alpha"})
    second = request("POST", "/api/vessels", headers=headers, json={"imo": "IMO-1002", "name": "Synthetic Beta"})
    assert first.status_code == second.status_code == 201

    listing = request("GET", "/api/vessels?page=1&page_size=1&search=Alpha", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    vessel_id = first.json()["id"]
    assert request("GET", f"/api/vessels/{vessel_id}", headers=headers).json()["imo"] == "IMO-1001"

    updated = request("PATCH", f"/api/vessels/{vessel_id}", headers=headers, json={"name": "Alpha Updated"})
    assert updated.status_code == 200
    assert updated.json()["name"] == "Alpha Updated"
    assert request("POST", "/api/vessels", headers=headers, json={"imo": "IMO-1001", "name": "Duplicate"}).status_code == 409
    assert request("DELETE", f"/api/vessels/{vessel_id}", headers=headers).status_code == 204
    assert override_db.scalar(select(Event).where(Event.entity_type == "VESSEL", Event.entity_id == str(vessel_id), Event.type == "VESSEL_DELETED"))


def test_operational_list_pagination_counts_all_filtered_rows(override_db):
    headers = headers_for(override_db, "PORT_OPERATOR")
    for index, name in enumerate(("Pagination Alpha", "Pagination Beta", "Other Vessel"), start=1):
        response = request("POST", "/api/vessels", headers=headers, json={"imo": f"IMO-PAGE-{index}", "name": name})
        assert response.status_code == 201

    first_page = request("GET", "/api/vessels?page=1&page_size=2", headers=headers)
    second_page = request("GET", "/api/vessels?page=2&page_size=2", headers=headers)
    filtered = request("GET", "/api/vessels?search=Pagination&page=2&page_size=1", headers=headers)
    no_matches = request("GET", "/api/vessels?search=No%20such%20vessel", headers=headers)

    assert (first_page.json()["total"], len(first_page.json()["items"])) == (3, 2)
    assert (second_page.json()["total"], len(second_page.json()["items"])) == (3, 1)
    assert (filtered.json()["total"], len(filtered.json()["items"])) == (2, 1)
    assert (no_matches.json()["total"], no_matches.json()["items"]) == (0, [])


def test_visits_crud_foreign_key_version_and_status_transition(override_db):
    headers = headers_for(override_db, "PORT_OPERATOR")
    missing = request(
        "POST", "/api/visits", headers=headers,
        json={"vessel_id": 999999, "eta": "2026-12-01T10:00:00Z"},
    )
    assert missing.status_code == 409
    vessel = Vessel(imo="IMO-VISIT-1", name="Visit Ship")
    override_db.add(vessel)
    override_db.flush()
    payload = {"vessel_id": vessel.id, "eta": "2026-12-01T10:00:00Z"}
    created = request("POST", "/api/visits", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    visit_id = created.json()["id"]
    assert created.json()["status"] == "APPROACHING"
    listing = request("GET", f"/api/visits?vessel_id={vessel.id}&page_size=1", headers=headers)
    assert listing.json()["total"] == 1
    detail = request("GET", f"/api/visits/{visit_id}", headers=headers)
    assert detail.headers["etag"] == '"1"'

    updated = request(
        "PATCH", f"/api/visits/{visit_id}", headers={**headers, "If-Match": '"1"'},
        json={"cargo_type": "general"},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    stale = request("PATCH", f"/api/visits/{visit_id}", headers={**headers, "If-Match": "1"}, json={"cargo_type": "late"})
    assert stale.status_code == 409
    invalid_transition = request(
        "PATCH", f"/api/visits/{visit_id}", headers={**headers, "If-Match": '"2"'}, json={"status": "DOCKED"}
    )
    assert invalid_transition.status_code == 409
    assert invalid_transition.json()["code"] == "INVALID_STATE_TRANSITION"
    assert request("DELETE", f"/api/visits/{visit_id}", headers={**headers, "If-Match": '"2"'}).status_code == 204
    assert override_db.get(VesselVisit, visit_id).status == "CANCELLED"
    assert override_db.scalar(select(Event).where(Event.entity_type == "VESSEL_VISIT", Event.entity_id == str(visit_id), Event.type == "VISIT_CANCELLED"))


def test_container_crud_yard_capacity_occupancy_and_events(override_db):
    headers = headers_for(override_db, "YARD_OPERATOR")
    vessel = Vessel(imo="IMO-CONT-1", name="Container Ship")
    override_db.add(vessel)
    override_db.flush()
    visit = VesselVisit(vessel_id=vessel.id, eta=datetime.now(timezone.utc))
    override_db.add(visit)
    slot_a = YardSlot(id="Y-A-01", block="YARD-A", capacity=1, occupied=0)
    slot_b = YardSlot(id="Y-B-01", block="YARD-B", capacity=2, occupied=0)
    override_db.add_all([slot_a, slot_b])
    override_db.flush()

    bad_fk = request(
        "POST", "/api/containers", headers=headers,
        json={"id": "BAD-VISIT", "visit_id": 999999, "type": "DRY", "size_ft": 20, "weight_kg": 120},
    )
    assert bad_fk.status_code == 409
    bad_slot_fk = request(
        "POST", "/api/containers", headers=headers,
        json={"id": "BAD-SLOT", "type": "DRY", "size_ft": 20, "weight_kg": 120, "yard_slot_id": "NO-SUCH-SLOT"},
    )
    assert bad_slot_fk.status_code == 409
    payload = {
        "id": "CNT-API-1", "visit_id": visit.id, "type": "DRY", "size_ft": 20,
        "weight_kg": 120, "yard_slot_id": slot_a.id,
    }
    created = request("POST", "/api/containers", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert override_db.get(YardSlot, slot_a.id).occupied == 1
    full = request(
        "POST", "/api/containers", headers=headers,
        json={"id": "CNT-API-2", "type": "DRY", "size_ft": 20, "weight_kg": 90, "yard_slot_id": slot_a.id},
    )
    assert full.status_code == 409
    assert full.json()["code"] == "YARD_SLOT_FULL"
    listing = request("GET", f"/api/containers?visit_id={visit.id}&status=WAITING", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    detail = request("GET", "/api/containers/CNT-API-1", headers=headers)
    assert detail.headers["etag"] == '"1"'

    invalid_transition = request(
        "PATCH", "/api/containers/CNT-API-1", headers={**headers, "If-Match": '"1"'}, json={"status": "STORED"}
    )
    assert invalid_transition.status_code == 409
    moved = request(
        "PATCH", "/api/containers/CNT-API-1", headers={**headers, "If-Match": '"1"'}, json={"yard_slot_id": slot_b.id}
    )
    assert moved.status_code == 200
    assert override_db.get(YardSlot, slot_a.id).occupied == 0
    assert override_db.get(YardSlot, slot_b.id).occupied == 1
    assert override_db.scalar(
        select(Event).where(Event.entity_type == "YARD_SLOT", Event.entity_id == slot_a.id,
                            Event.type == "YARD_SLOT_OCCUPANCY_CHANGED")
    )
    stale = request("PATCH", "/api/containers/CNT-API-1", headers={**headers, "If-Match": "1"}, json={"origin": "A"})
    assert stale.status_code == 409
    customs_headers = headers_for(override_db, "CUSTOMS_DISPATCH")
    denied_clearance = request(
        "PATCH", "/api/containers/CNT-API-1", headers={**headers, "If-Match": '"2"'}, json={"clearance": "CLEARED"}
    )
    assert denied_clearance.status_code == 403
    cleared = request(
        "PATCH", "/api/containers/CNT-API-1", headers={**customs_headers, "If-Match": '"2"'}, json={"clearance": "CLEARED"}
    )
    assert cleared.status_code == 200
    assert cleared.json()["clearance"] == "CLEARED"
    assert request("DELETE", "/api/containers/CNT-API-1", headers={**headers, "If-Match": '"3"'}).status_code == 204
    assert override_db.get(YardSlot, slot_b.id).occupied == 0
    assert override_db.scalar(select(Event).where(Event.entity_type == "CONTAINER", Event.entity_id == "CNT-API-1", Event.type == "CONTAINER_CREATED"))


def test_yard_slot_crud_filters_capacity_and_protected_delete(override_db):
    headers = headers_for(override_db, "YARD_OPERATOR")
    created = request("POST", "/api/yard", headers=headers, json={"id": "Y-C-01", "block": "YARD-C", "capacity": 2})
    assert created.status_code == 201
    assert override_db.scalar(
        select(Event).where(Event.entity_type == "YARD_SLOT", Event.entity_id == "Y-C-01", Event.type == "YARD_SLOT_CREATED")
    )
    slot = override_db.get(YardSlot, "Y-C-01")
    containers = [
        Container(id=f"CNT-YARD-{number}", type="DRY", size_ft=20, weight_kg=1, yard_slot_id=slot.id, status="STORED")
        for number in (1, 2)
    ]
    slot.occupied = 2
    override_db.add_all(containers)
    override_db.flush()
    listing = request("GET", "/api/yard?block=YARD-C&page=1&page_size=1", headers=headers)
    assert listing.json()["total"] == 1
    assert request("GET", "/api/yard/Y-C-01", headers=headers).json()["occupied"] == 2
    below_occupancy = request("PATCH", "/api/yard/Y-C-01", headers=headers, json={"capacity": 1})
    assert below_occupancy.status_code == 409
    too_small = request("PATCH", "/api/yard/Y-C-01", headers=headers, json={"capacity": 0})
    assert too_small.status_code == 422
    delete_conflict = request("DELETE", "/api/yard/Y-C-01", headers=headers)
    assert delete_conflict.status_code == 409
    assert request("PATCH", "/api/yard/Y-C-01", headers=headers, json={"block": "YARD-D"}).status_code == 200
    assert override_db.scalar(select(Event).where(Event.entity_type == "YARD_SLOT", Event.entity_id == slot.id, Event.type == "YARD_SLOT_UPDATED"))


def test_job_crud_filters_foreign_key_uniqueness_and_transitions(override_db):
    headers = headers_for(override_db, "PORT_OPERATOR")
    now = datetime.now(timezone.utc)
    bad_fk = request(
        "POST", "/api/jobs", headers=headers,
        json={"container_id": "MISSING", "origin": "A", "destination": "B", "release_at": now.isoformat(), "deadline_at": (now + timedelta(hours=1)).isoformat()},
    )
    assert bad_fk.status_code == 409
    container = Container(id="CNT-JOB-1", type="DRY", size_ft=20, weight_kg=1)
    override_db.add(container)
    override_db.flush()
    payload = {"container_id": container.id, "origin": "YARD-A", "destination": "GATE-1", "release_at": now.isoformat(), "deadline_at": (now + timedelta(hours=1)).isoformat()}
    created = request("POST", "/api/jobs", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    assert request("POST", "/api/jobs", headers=headers, json=payload).status_code == 409
    listing = request("GET", f"/api/jobs?container_id={container.id}&status=PENDING&page_size=1", headers=headers)
    assert listing.json()["total"] == 1
    detail = request("GET", f"/api/jobs/{job_id}", headers=headers)
    assert detail.headers["etag"] == '"1"'
    invalid_transition = request("PATCH", f"/api/jobs/{job_id}", headers={**headers, "If-Match": '"1"'}, json={"status": "ACTIVE"})
    assert invalid_transition.status_code == 409
    updated = request("PATCH", f"/api/jobs/{job_id}", headers={**headers, "If-Match": '"1"'}, json={"destination": "RAIL-1"})
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    stale = request("PATCH", f"/api/jobs/{job_id}", headers={**headers, "If-Match": '"1"'}, json={"origin": "STALE"})
    assert stale.status_code == 409
    assert request("DELETE", f"/api/jobs/{job_id}", headers={**headers, "If-Match": '"2"'}).status_code == 204
    assert override_db.get(Job, job_id).status == "CANCELLED"
    assert override_db.scalar(select(Event).where(Event.entity_type == "JOB", Event.entity_id == str(job_id), Event.type == "JOB_CANCELLED"))


def test_dispatch_crud_filters_foreign_keys_bay_type_and_transitions(override_db):
    headers = headers_for(override_db, "CUSTOMS_DISPATCH")
    container = Container(id="CNT-DISPATCH-1", type="DRY", size_ft=20, weight_kg=1)
    rail_bay = Resource(id="RB-API-1", type="RAIL_BAY")
    crane = Resource(id="CR-API-1", type="CRANE")
    override_db.add_all([container, rail_bay, crane])
    override_db.flush()
    now = datetime.now(timezone.utc).isoformat()
    base = {"container_id": container.id, "mode": "RAIL", "destination": "Destination 1", "planned_at": now, "bay_id": rail_bay.id}
    bad_container = request("POST", "/api/dispatches", headers=headers, json={**base, "container_id": "MISSING"})
    assert bad_container.status_code == 409
    bad_bay = request("POST", "/api/dispatches", headers=headers, json={**base, "bay_id": crane.id})
    assert bad_bay.status_code == 409
    created = request("POST", "/api/dispatches", headers=headers, json=base)
    assert created.status_code == 201, created.text
    dispatch_id = created.json()["id"]
    listing = request("GET", f"/api/dispatches?mode=RAIL&container_id={container.id}&page_size=1", headers=headers)
    assert listing.json()["total"] == 1
    assert request("GET", f"/api/dispatches/{dispatch_id}", headers=headers).status_code == 200
    invalid_transition = request("PATCH", f"/api/dispatches/{dispatch_id}", headers=headers, json={"status": "DISPATCHED"})
    assert invalid_transition.status_code == 409
    updated = request("PATCH", f"/api/dispatches/{dispatch_id}", headers=headers, json={"destination": "Destination 2"})
    assert updated.status_code == 200
    assert request("DELETE", f"/api/dispatches/{dispatch_id}", headers=headers).status_code == 204
    assert override_db.get(Dispatch, dispatch_id).status == "CANCELLED"
    assert override_db.scalar(select(Event).where(Event.entity_type == "DISPATCH", Event.entity_id == str(dispatch_id), Event.type == "DISPATCH_CANCELLED"))


@pytest.mark.parametrize("path", [
    "/api/vessels", "/api/visits", "/api/containers", "/api/yard", "/api/jobs", "/api/dispatches",
])
def test_operational_module_reads_require_authentication(path):
    response = request("GET", path)
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


def test_module_write_roles_are_enforced(override_db):
    port_headers = headers_for(override_db, "PORT_OPERATOR")
    forbidden_yard = request(
        "POST", "/api/yard", headers=port_headers,
        json={"id": "Y-ROLE-1", "block": "YARD-ROLE"},
    )
    assert forbidden_yard.status_code == 403
    assert forbidden_yard.json()["code"] == "FORBIDDEN"

    yard_headers = headers_for(override_db, "YARD_OPERATOR")
    forbidden_job = request(
        "POST", "/api/jobs", headers=yard_headers,
        json={"container_id": "MISSING", "origin": "A", "destination": "B",
              "release_at": "2026-12-01T10:00:00Z", "deadline_at": "2026-12-01T11:00:00Z"},
    )
    assert forbidden_job.status_code == 403
    assert forbidden_job.json()["code"] == "FORBIDDEN"

import anyio
import httpx
import pytest
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import Event, Resource, User


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return anyio.run(call)


@pytest.fixture
def admin_headers(override_db):
    user = User(
        name="Test Administrator",
        email="milestone2-admin@example.test",
        password_hash=hash_password("test-passphrase"),
        role="ADMIN",
        active=True,
    )
    override_db.add(user)
    override_db.flush()
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def test_resources_crud_filters_pagination_and_audit(admin_headers, override_db):
    resource_types = [
        ("TEST-B1", "BERTH"),
        ("TEST-C1", "CRANE"),
        ("TEST-T01", "TRUCK"),
        ("TEST-RB1", "RAIL_BAY"),
        ("TEST-G1", "GATE"),
    ]
    created = []
    for resource_id, resource_type in resource_types:
        response = request(
            "POST",
            "/api/resources",
            headers=admin_headers,
            json={"id": resource_id, "type": resource_type},
        )
        assert response.status_code == 201, response.text
        assert response.json()["id"] == resource_id
        assert response.json()["type"] == resource_type
        created.append(response.json())

    listing = request(
        "GET", "/api/resources?page=1&page_size=2&type=TRUCK&search=TEST", headers=admin_headers
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert [item["id"] for item in listing.json()["items"]] == ["TEST-T01"]

    detail = request("GET", "/api/resources/TEST-B1", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.headers["etag"] == '"1"'

    updated = request(
        "PATCH",
        "/api/resources/TEST-B1",
        headers={**admin_headers, "If-Match": '"1"'},
        json={"status": "MAINTENANCE", "position": {"x": 1, "y": 2}},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    assert updated.json()["status"] == "MAINTENANCE"
    assert updated.headers["etag"] == '"2"'

    stale = request(
        "PATCH",
        "/api/resources/TEST-B1",
        headers={**admin_headers, "If-Match": "1"},
        json={"status": "AVAILABLE"},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "STALE_VERSION"

    duplicate = request(
        "POST", "/api/resources", headers=admin_headers,
        json={"id": "TEST-B1", "type": "BERTH"},
    )
    assert duplicate.status_code == 409

    assert override_db.scalar(
        select(Event).where(Event.entity_type == "RESOURCE", Event.entity_id == "TEST-B1", Event.type == "RESOURCE_CREATED")
    ) is not None
    assert override_db.scalar(
        select(Event).where(Event.entity_type == "RESOURCE", Event.entity_id == "TEST-B1", Event.type == "RESOURCE_UPDATED")
    ) is not None

    deleted = request(
        "DELETE", "/api/resources/TEST-G1", headers={**admin_headers, "If-Match": '"1"'}
    )
    assert deleted.status_code == 204
    assert override_db.get(Resource, "TEST-G1") is None
    assert override_db.scalar(
        select(Event).where(Event.entity_type == "RESOURCE", Event.entity_id == "TEST-G1", Event.type == "RESOURCE_DELETED")
    ) is not None


def test_resource_state_change_publishes_only_after_database_commit(
    admin_headers, override_db, monkeypatch
):
    resource = Resource(id="TEST-RT-01", type="TRUCK")
    override_db.add(resource)
    override_db.flush()

    calls = []
    events = []
    commit = override_db.commit

    def tracked_commit():
        calls.append("commit")
        commit()

    def publish(event):
        calls.append("publish")
        events.append(event)
        return True

    monkeypatch.setattr(override_db, "commit", tracked_commit)
    monkeypatch.setattr("app.api.resources.publish_resource_state_event", publish)

    response = request(
        "PATCH",
        "/api/resources/TEST-RT-01",
        headers={**admin_headers, "If-Match": '"1"'},
        json={"fuel_pct": 64.5, "status": "OPERATING"},
    )

    assert response.status_code == 200
    assert calls == ["commit", "publish"]
    assert len(events) == 1
    assert events[0].data.resource_id == "TEST-RT-01"
    assert events[0].data.version == 2
    assert events[0].data.state.fuel_pct == 64.5
    assert events[0].data.state.status == "OPERATING"


def test_resources_pagination_boundaries_and_page_stability(admin_headers, override_db):
    resource_ids = [f"PAGE-VERIFY-{index:02d}" for index in range(1, 6)]
    override_db.add_all(
        Resource(id=resource_id, type="TRUCK", status="AVAILABLE")
        for resource_id in resource_ids
    )
    override_db.flush()

    default = request("GET", "/api/resources?search=PAGE-VERIFY-", headers=admin_headers)
    assert default.status_code == 200
    assert (default.json()["page"], default.json()["page_size"], default.json()["total"]) == (1, 20, 5)
    assert [item["id"] for item in default.json()["items"]] == resource_ids

    pages = [
        request("GET", f"/api/resources?page={page}&page_size=2&search=PAGE-VERIFY-", headers=admin_headers)
        for page in (1, 2, 3, 4)
    ]
    assert all(response.status_code == 200 for response in pages)
    assert [(response.json()["page"], response.json()["page_size"], response.json()["total"])
            for response in pages] == [(1, 2, 5), (2, 2, 5), (3, 2, 5), (4, 2, 5)]
    assert [item["id"] for response in pages[:3] for item in response.json()["items"]] == resource_ids
    assert pages[3].json()["items"] == []

    minimum = request("GET", "/api/resources?page=1&page_size=1&search=PAGE-VERIFY-", headers=admin_headers)
    maximum = request("GET", "/api/resources?page=1&page_size=100&search=PAGE-VERIFY-", headers=admin_headers)
    empty = request("GET", "/api/resources?search=PAGE-VERIFY-MISSING", headers=admin_headers)
    assert (minimum.json()["page"], minimum.json()["page_size"], minimum.json()["total"]) == (1, 1, 5)
    assert len(minimum.json()["items"]) == 1
    assert (maximum.json()["page_size"], maximum.json()["total"]) == (100, 5)
    assert len(maximum.json()["items"]) == 5
    assert (empty.json()["items"], empty.json()["total"]) == ([], 0)

    for query in ("page=0", "page=-1", "page_size=0", "page_size=101"):
        invalid = request("GET", f"/api/resources?{query}", headers=admin_headers)
        assert invalid.status_code == 422
        assert invalid.json()["code"] == "VALIDATION_ERROR"


def test_resources_type_status_and_combined_filters(admin_headers, override_db):
    resource_types = ["BERTH", "CRANE", "TRUCK", "RAIL_BAY", "GATE"]
    resource_statuses = [
        "AVAILABLE", "RESERVED", "OCCUPIED", "OPERATING",
        "RELEASED", "FAULT", "MAINTENANCE", "OFFLINE",
    ]
    resources = [
        Resource(id=f"FILTER-VERIFY-{resource_type}-{resource_status}", type=resource_type, status=resource_status)
        for resource_type in resource_types
        for resource_status in resource_statuses
    ]
    override_db.add_all(resources)
    override_db.flush()

    for resource_type in resource_types:
        response = request(
            "GET", f"/api/resources?type={resource_type}&search=FILTER-VERIFY-&page_size=100", headers=admin_headers
        )
        assert response.status_code == 200
        assert response.json()["total"] == len(resource_statuses)
        assert {item["type"] for item in response.json()["items"]} == {resource_type}
        assert {item["status"] for item in response.json()["items"]} == set(resource_statuses)

    for resource_status in resource_statuses:
        response = request(
            "GET", f"/api/resources?status={resource_status}&search=FILTER-VERIFY-&page_size=100", headers=admin_headers
        )
        assert response.status_code == 200
        assert response.json()["total"] == len(resource_types)
        assert {item["status"] for item in response.json()["items"]} == {resource_status}
        assert {item["type"] for item in response.json()["items"]} == set(resource_types)

    combined = request(
        "GET", "/api/resources?type=TRUCK&status=FAULT&search=FILTER-VERIFY-", headers=admin_headers
    )
    assert combined.status_code == 200
    assert combined.json()["total"] == 1
    assert [item["id"] for item in combined.json()["items"]] == ["FILTER-VERIFY-TRUCK-FAULT"]

    filtered_page = request(
        "GET", "/api/resources?type=TRUCK&search=FILTER-VERIFY-&page=2&page_size=3", headers=admin_headers
    )
    assert filtered_page.status_code == 200
    assert (filtered_page.json()["page"], filtered_page.json()["page_size"], filtered_page.json()["total"]) == (2, 3, 8)
    assert len(filtered_page.json()["items"]) == 3
    assert all(item["type"] == "TRUCK" for item in filtered_page.json()["items"])

    no_matches = request(
        "GET", "/api/resources?type=TRUCK&status=FAULT&search=FILTER-VERIFY-MISSING", headers=admin_headers
    )
    assert no_matches.status_code == 200
    assert (no_matches.json()["items"], no_matches.json()["total"]) == ([], 0)

    for query in ("type=truck", "status=available", "type=INVALID", "status=INVALID"):
        invalid = request("GET", f"/api/resources?{query}", headers=admin_headers)
        assert invalid.status_code == 422
        assert invalid.json()["code"] == "VALIDATION_ERROR"


def test_resources_require_authentication_and_admin_role(override_db):
    unauthenticated = request("GET", "/api/resources")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["code"] == "UNAUTHENTICATED"

    operator = User(
        name="Port Operator",
        email="milestone2-operator@example.test",
        password_hash=hash_password("test-passphrase"),
        role="PORT_OPERATOR",
        active=True,
    )
    override_db.add(operator)
    override_db.flush()
    token, _ = create_access_token(operator.id)
    forbidden = request(
        "POST",
        "/api/resources",
        headers={"Authorization": f"Bearer {token}"},
        json={"id": "B2", "type": "BERTH"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "FORBIDDEN"


def test_resource_validation_and_reference_protected_delete(admin_headers, override_db):
    invalid = request(
        "POST",
        "/api/resources",
        headers=admin_headers,
        json={"id": "TEST-C9", "type": "CRANE", "health_pct": 101},
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "VALIDATION_ERROR"

    # Seed a resource reference so DELETE cannot erase an operational identity.
    resource = Resource(id="TEST-RB9", type="RAIL_BAY")
    override_db.add(resource)
    override_db.flush()
    from app.models import Container, Dispatch

    container = Container(id="TEST-CNT-9", type="TEST", size_ft=20, weight_kg=1)
    override_db.add(container)
    override_db.flush()
    from datetime import datetime, timezone

    override_db.add(
        Dispatch(
            container_id=container.id,
            mode="RAIL",
            bay_id=resource.id,
            destination="TEST",
            planned_at=datetime.now(timezone.utc),
        )
    )
    override_db.flush()
    conflict = request(
        "DELETE", "/api/resources/TEST-RB9", headers={**admin_headers, "If-Match": "1"}
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "RESOURCE_IN_USE"

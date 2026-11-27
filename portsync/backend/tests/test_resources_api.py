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

from uuid import uuid4

import anyio
import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.security import create_access_token, hash_password, verify_password
from app.main import app
from app.models import Event, User


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, **kwargs)
    return anyio.run(call)


@pytest.fixture(autouse=True)
def disable_external_rate_limiter(monkeypatch):
    monkeypatch.setattr("app.api.auth.enforce_auth_rate_limit", lambda *args, **kwargs: None)


def account(session, *, role="ADMIN", status="ACTIVE", email=None):
    row = User(
        name="Lifecycle Test",
        email=email or f"lifecycle-{uuid4().hex}@example.test",
        password_hash=hash_password("valid-test-password-123"),
        role=role,
        active=status == "ACTIVE",
        account_status=status,
    )
    session.add(row)
    session.flush()
    return row


def headers(user):
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def registration_body(email=None):
    return {
        "name": "  New User  ",
        "email": email or f"new-{uuid4().hex}@example.test",
        "password": "correct horse battery staple",
        "password_confirmation": "correct horse battery staple",
    }


def test_public_registration_creates_pending_hashed_user_without_session(override_db):
    body = registration_body("  USER@Example.TEST ")
    response = request("POST", "/api/auth/register", json=body)

    assert response.status_code == 202
    assert response.json() == {
        "message": "If this registration can be accepted, it is awaiting administrator review.",
        "account_status": "PENDING",
    }
    user = override_db.scalar(select(User).where(User.email == "user@example.test"))
    assert user is not None
    assert user.name == "New User"
    assert user.role is None
    assert user.account_status == "PENDING"
    assert user.active is False
    assert user.password_hash != body["password"]
    assert verify_password(body["password"], user.password_hash)
    assert body["password"] not in response.text
    assert "access_token" not in response.json()
    event = override_db.scalar(select(Event).where(Event.entity_id == str(user.id)))
    assert event.type == "USER_REGISTRATION_REQUESTED"
    assert body["password"] not in str(event.details)


def test_registration_rejects_role_status_mismatch_and_weak_password(override_db):
    body = registration_body()
    extra = request("POST", "/api/auth/register", json={**body, "role": "ADMIN"})
    mismatch = request("POST", "/api/auth/register", json={**body, "password_confirmation": "different-password"})
    weak = request("POST", "/api/auth/register", json={**body, "password": "short", "password_confirmation": "short"})
    assert extra.status_code == mismatch.status_code == weak.status_code == 422
    assert body["password"] not in extra.text
    assert body["password"] not in mismatch.text
    assert override_db.scalar(select(User.id).where(User.email == body["email"])) is None


def test_duplicate_normalized_registration_has_same_pending_response(override_db):
    existing = account(override_db, role="PORT_OPERATOR", email="existing@example.test")
    first = request("POST", "/api/auth/register", json=registration_body("existing@example.test"))
    duplicate = request("POST", "/api/auth/register", json=registration_body(" EXISTING@EXAMPLE.TEST "))
    assert first.status_code == duplicate.status_code == 202
    assert first.json() == duplicate.json()
    count = override_db.scalar(select(func.count(User.id)).where(User.email == "existing@example.test"))
    assert count == 1


def test_postgres_rejects_case_insensitive_email_collisions(override_db):
    account(override_db, role="PORT_OPERATOR", email="CaseSensitive@example.test")
    for email in ("casesensitive@EXAMPLE.TEST", "  CaseSensitive@example.test  "):
        with pytest.raises(IntegrityError):
            with override_db.begin_nested():
                override_db.add(User(
                    name="Collision",
                    email=email,
                    password_hash=hash_password("valid-test-password-123"),
                    role="PORT_OPERATOR",
                    active=True,
                    account_status="ACTIVE",
                ))
                override_db.flush()


def test_admin_can_approve_reject_disable_and_reactivate(override_db):
    admin = account(override_db)
    pending = account(override_db, role=None, status="PENDING")
    rejected = account(override_db, role=None, status="PENDING")
    response = request("POST", f"/api/users/{pending.id}/approve", headers=headers(admin), json={"role": "PORT_OPERATOR"})
    assert response.status_code == 200
    assert response.json()["account_status"] == "ACTIVE"
    assert response.json()["role"] == "PORT_OPERATOR"
    login = request("GET", "/api/auth/me", headers=headers(pending))
    assert login.status_code == 200

    response = request("POST", f"/api/users/{rejected.id}/reject", headers=headers(admin))
    assert response.status_code == 200
    assert response.json()["account_status"] == "REJECTED"
    assert response.json()["active"] is False
    assert request("GET", "/api/auth/me", headers=headers(rejected)).status_code == 401

    disabled = request("POST", f"/api/users/{pending.id}/deactivate", headers=headers(admin))
    assert disabled.status_code == 200
    assert disabled.json()["account_status"] == "DISABLED"
    assert request("GET", "/api/auth/me", headers=headers(pending)).status_code == 401
    reactivated = request("POST", f"/api/users/{pending.id}/reactivate", headers=headers(admin))
    assert reactivated.status_code == 200
    assert reactivated.json()["account_status"] == "ACTIVE"
    assert reactivated.json()["role"] == "PORT_OPERATOR"

    event_types = set(override_db.scalars(select(Event.type).where(Event.entity_id == str(pending.id))).all())
    assert {"USER_APPROVED", "USER_DEACTIVATED", "USER_REACTIVATED"} <= event_types
    assert override_db.scalar(select(Event.type).where(Event.entity_id == str(rejected.id))) == "USER_REJECTED"


def test_admin_actions_require_admin_and_prevent_self_approval(override_db):
    operator = account(override_db, role="PORT_OPERATOR")
    admin = account(override_db)
    pending = account(override_db, role=None, status="PENDING")
    forbidden = request("POST", f"/api/users/{pending.id}/approve", headers=headers(operator), json={"role": "ADMIN"})
    assert forbidden.status_code == 403
    assert request("POST", f"/api/users/{pending.id}/approve", json={"role": "ADMIN"}).status_code == 401
    self_approve = request("POST", f"/api/users/{admin.id}/approve", headers=headers(admin), json={"role": "ADMIN"})
    assert self_approve.status_code == 409


def test_admin_can_filter_pending_accounts_and_cannot_patch_account_status(override_db):
    admin = account(override_db)
    pending = account(override_db, role=None, status="PENDING")
    response = request("GET", "/api/users?account_status=PENDING", headers=headers(admin))
    assert response.status_code == 200
    assert all(item["account_status"] == "PENDING" for item in response.json()["items"])
    assert any(item["id"] == pending.id for item in response.json()["items"])

    patch = request(
        "PATCH", f"/api/users/{pending.id}", headers=headers(admin),
        json={"active": True, "account_status": "ACTIVE", "role": "PORT_OPERATOR"},
    )
    assert patch.status_code == 422
    override_db.refresh(pending)
    assert pending.account_status == "PENDING"
    assert pending.active is False


def test_last_active_admin_cannot_be_disabled_or_demoted(override_db):
    admin = account(override_db)
    disabled = request("POST", f"/api/users/{admin.id}/deactivate", headers=headers(admin))
    demoted = request("PATCH", f"/api/users/{admin.id}", headers=headers(admin), json={"role": "PORT_OPERATOR"})
    assert disabled.status_code == 409
    assert demoted.status_code == 409
    assert admin.account_status == "ACTIVE"
    assert admin.role == "ADMIN"


def test_non_active_accounts_cannot_login_or_use_existing_token(override_db):
    from app.core.security import create_access_token

    for state in ("PENDING", "REJECTED", "DISABLED"):
        row = account(override_db, role=None if state != "DISABLED" else "PORT_OPERATOR", status=state)
        token, _ = create_access_token(row.id)
        response = request("GET", "/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        login = request("POST", "/api/auth/login", json={"email": row.email, "password": "valid-test-password-123"})
        assert login.status_code == 401
        assert login.json() == {
            "code": "UNAUTHENTICATED",
            "message": "Invalid email or password",
            "details": {},
        }


def test_active_existing_account_can_still_login(override_db):
    row = account(override_db, role="PORT_OPERATOR")
    response = request("POST", "/api/auth/login", json={
        "email": row.email,
        "password": "valid-test-password-123",
    })
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]

import base64
import hashlib
import hmac
import json
import time
from uuid import uuid4

import anyio
import httpx

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import User


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, **kwargs)
    return anyio.run(call)


def user(session, *, role="PORT_OPERATOR", active=True):
    account = User(
        name="Verified Port Operator",
        email=f"current-user-{uuid4().hex}@example.test",
        password_hash=hash_password("test-passphrase"),
        role=role,
        active=active,
        account_status="ACTIVE" if active else "DISABLED",
    )
    session.add(account)
    session.flush()
    return account


def expired_token(user_id: int) -> str:
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": user_id, "exp": int(time.time()) - 60}, separators=(",", ":")).encode()
    ).rstrip(b"=").decode("ascii")
    key = get_settings().auth_secret.get_secret_value().encode()
    signature = hmac.new(key, payload.encode(), hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
    return f"{payload}.{encoded_signature}"


def test_current_user_returns_only_verified_identity_and_role(override_db):
    account = user(override_db, role="PORT_OPERATOR")
    token, _ = create_access_token(account.id)

    response = request("GET", "/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"id": account.id, "name": account.name, "role": "PORT_OPERATOR"}
    assert set(response.json()) == {"id", "name", "role"}
    assert "password" not in response.text.lower()
    assert "email" not in response.json()
    assert "active" not in response.json()
    assert token not in response.text


def test_current_user_does_not_accept_client_identity_or_role_overrides(override_db):
    operator = user(override_db, role="PORT_OPERATOR")
    _other_user = user(override_db, role="ADMIN")
    token, _ = create_access_token(operator.id)

    response = request(
        "GET",
        f"/api/auth/me?user_id={_other_user.id}&role=ADMIN",
        headers={"Authorization": f"Bearer {token}"},
        json={"id": _other_user.id, "role": "ADMIN"},
    )

    assert response.status_code == 200
    assert response.json() == {"id": operator.id, "name": operator.name, "role": "PORT_OPERATOR"}


def test_current_user_rejects_missing_invalid_and_expired_tokens(override_db):
    account = user(override_db)
    expired = expired_token(account.id)

    missing = request("GET", "/api/auth/me")
    invalid = request("GET", "/api/auth/me", headers={"Authorization": "Bearer invalid-token"})
    expired_response = request("GET", "/api/auth/me", headers={"Authorization": f"Bearer {expired}"})

    for response in (missing, invalid, expired_response):
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHENTICATED"


def test_current_user_rejects_inactive_accounts(override_db):
    inactive = user(override_db, active=False)
    token, _ = create_access_token(inactive.id)

    response = request("GET", "/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


def test_evaluation_blocks_operational_writes_and_preserves_admin_approval(override_db, monkeypatch):
    from app.api import dependencies, optimization

    settings = get_settings()
    evaluation = settings.model_copy(update={"app_env": "evaluation-mvp"})
    monkeypatch.setattr(dependencies, "get_settings", lambda: evaluation)
    monkeypatch.setattr(optimization, "get_settings", lambda: evaluation)

    operator = user(override_db)
    admin = user(override_db, role="ADMIN")
    pending = User(name="Pending evaluator", email="pending-evaluation@example.test",
                   password_hash="unused-test-only", active=False, account_status="PENDING")
    override_db.add(pending)
    override_db.flush()
    operator_headers = {"Authorization": f"Bearer {create_access_token(operator.id)[0]}"}
    admin_headers = {"Authorization": f"Bearer {create_access_token(admin.id)[0]}"}
    for headers in (operator_headers, admin_headers):
        blocked = request("POST", "/api/vessels", headers=headers, json={"imo": "1234567", "name": "Blocked"})
        assert blocked.status_code == 403
        assert blocked.json()["message"] == "Evaluation operational records are read-only"
    approval = f"/api/users/{pending.id}/approve"
    assert request("POST", approval, headers=operator_headers, json={"role": "PORT_OPERATOR"}).status_code == 403
    approved = request("POST", approval, headers=admin_headers, json={"role": "PORT_OPERATOR"})
    assert approved.status_code == 200
    assert approved.json()["role"] == "PORT_OPERATOR"
    proposal = request("POST", "/api/operations/scheduling/optimization", headers=operator_headers, json={
        "schema_version": "1.1",
        "job_ids": [2147483647],
        "horizon": {"starts_at": "2026-01-01T00:00:00Z", "ends_at": "2026-01-01T01:00:00Z"},
        "solver_configuration": {"max_time_seconds": 2, "num_search_workers": 1},
        "objective_configuration": {"primary": "MINIMIZE_UNASSIGNED_JOBS"},
    })
    assert proposal.status_code == 200
    assert not proposal.json()["assignments"]
    assert "X-Academic-Proposal" not in proposal.headers

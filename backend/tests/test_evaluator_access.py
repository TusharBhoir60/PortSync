import ssl
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from redis.exceptions import ConnectionError
from redis.connection import SSLConnection
from sqlalchemy import func, select, text

from app import academic_fixture
from app.api import auth, dependencies, evaluator, optimization, vessels
from app.api.dependencies import get_db
from app.api.errors import install_error_handlers
from app.core import auth_rate_limit, security
from app.core.config import Settings
from app.models import Event, User
from app.scheduling.academic_policy import ACADEMIC_SOURCE


def test_managed_evaluator_requires_pinned_private_stores_and_authenticated_mqtt():
    options = dict(app_env="academic-demo", academic_demo=True, evaluator_access=True,
                   demo_instance_id=uuid4(), auth_secret="x" * 40,
                   evaluator_render_postgres_host="dpg-eval-a", evaluator_render_redis_host="red-eval",
                   database_url="postgresql+psycopg://academic_app:test@dpg-eval-a/portsync_academic?sslmode=require",
                   redis_url="redis://default:test@red-eval:6379/0", mqtt_host="broker.example.test",
                   mqtt_port=8883, mqtt_tls=True, mqtt_username="probe", mqtt_password="test")
    assert Settings(_env_file=None, **options).evaluator_access
    for change in (
        {"app_env": "production"}, {"evaluator_access": False}, {"evaluator_render_postgres_host": None},
        {"evaluator_render_postgres_host": "dpg-other-a"}, {"evaluator_render_redis_host": "red-other"},
        {"database_url": options["database_url"].replace("academic_app", "evaluator_owner")},
        {"database_url": options["database_url"].replace("portsync_academic", "portsync")},
        {"database_url": options["database_url"].replace("require", "disable")},
        {"database_url": options["database_url"] + "&host=other"},
        {"redis_url": options["redis_url"] + "?db=1"}, {"redis_url": "redis://red-eval:6379/0"},
        {"mqtt_tls": False}, {"mqtt_password": None}, {"mqtt_host": "localhost"},
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **(options | change))


def test_neon_and_upstash_require_direct_pinned_tls_connections(settings):
    postgres_host = "ep-example-a1b2c3d4.us-east-2.aws.neon.tech"
    redis_host = "example-123.upstash.io"
    options = settings.model_dump() | dict(
        evaluator_neon_postgres_host=postgres_host, evaluator_upstash_redis_host=redis_host,
        database_url=f"postgresql+psycopg://academic_app:test@{postgres_host}/portsync_academic"
                     "?sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt",
        redis_url=f"rediss://default:test@{redis_host}:6379/0?ssl_cert_reqs=required&ssl_check_hostname=true",
        mqtt_host="broker.example.test", mqtt_port=8883, mqtt_tls=True, mqtt_username="probe", mqtt_password="test",
    )
    config = Settings(_env_file=None, **options)
    assert config.hosted_evaluator
    pool = auth_rate_limit._connection_pool(config.redis_url, 8)
    assert auth_rate_limit._connection_pool(config.redis_url, 8) is pool
    connection = pool.make_connection()
    assert isinstance(connection, SSLConnection)
    assert connection.host == redis_host
    assert connection.cert_reqs == ssl.CERT_REQUIRED
    assert connection.check_hostname is True
    for change in (
        {"evaluator_neon_postgres_host": "ep-other.us-east-2.aws.neon.tech"},
        {"evaluator_upstash_redis_host": "other.upstash.io"},
        {"evaluator_neon_postgres_host": None},
        {"evaluator_render_postgres_host": "dpg-eval-a"},
        {"evaluator_access": False}, {"app_env": "production"},
        {"database_url": options["database_url"].replace("verify-full", "require")},
        {"database_url": options["database_url"] + "&hostaddr=127.0.0.1"},
        {"database_url": options["database_url"].replace("academic_app", "evaluator_owner")},
        {"database_url": options["database_url"].replace("portsync_academic", "neondb")},
        {"redis_url": options["redis_url"].replace("rediss:", "redis:")},
        {"redis_url": options["redis_url"].replace("required", "none")},
        {"redis_url": options["redis_url"].replace("true", "false")},
        {"redis_url": options["redis_url"] + "&ssl_check_hostname=false"},
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **(options | change))
    for bad_host in (postgres_host.replace(".us-east", "-pooler.us-east"), postgres_host + ".example.org"):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **(options | {
                "evaluator_neon_postgres_host": bad_host,
                "database_url": options["database_url"].replace(postgres_host, bad_host),
            }))


def test_fresh_evaluator_fixture_needs_no_operational_accounts(db_session, settings, monkeypatch):
    monkeypatch.setattr(academic_fixture, "get_settings", lambda: settings)
    with db_session.begin_nested() as transaction:
        db_session.add(User(name="Existing", email="existing@example.test", password_hash="!", role=None,
                            active=False, account_status="DISABLED"))
        db_session.flush()
        with pytest.raises(ValueError, match="fresh academic database"):
            academic_fixture._apply(db_session, False)
        transaction.rollback()
    window = academic_fixture._apply(db_session, False)
    assert len(window["job_ids"]) == 8
    assert academic_fixture._apply(db_session, False) == window
    assert db_session.scalar(select(func.count(User.id))) == 1
    author = db_session.scalars(select(User)).one()
    assert (author.account_status, author.role, author.active) == ("DISABLED", None, False)
    settings.evaluator_neon_postgres_host = "ep-test.us-east-2.aws.neon.tech"
    assert evaluator.fixture_window(db_session).starts_at.isoformat() == window["starts_at"]
    db_session.add(User(name="Another identity", email="second@example.test", role=None,
                        password_hash="!", account_status="PENDING", active=False))
    db_session.flush()
    with pytest.raises(HTTPException, match="dedicated fixture"):
        evaluator.fixture_window(db_session)
    with pytest.raises(ValueError, match="original planning window"):
        academic_fixture._apply(db_session, True)
    sessions = dependencies.get_db()
    try:
        assert next(sessions).scalar(text("SHOW transaction_read_only")) == "on"
    finally:
        sessions.close()


@pytest.fixture
def settings(monkeypatch):
    config = Settings(
        app_env="academic-demo", academic_demo=True, evaluator_access=True,
        demo_instance_id=uuid4(), auth_secret="x" * 40,
        database_url="postgresql+psycopg://academic_app@postgres:5432/portsync_academic",
        redis_url="redis://redis:6379/0", mqtt_host="mosquitto",
    )
    for module in (security, auth, auth_rate_limit, evaluator, optimization, dependencies):
        monkeypatch.setattr(module, "get_settings", lambda: config)
    return config


@pytest.fixture
def client(db_session, settings, monkeypatch):
    application = FastAPI()
    install_error_handlers(application)
    for router in (auth.router, evaluator.router, vessels.router, optimization.router):
        application.include_router(router, prefix="/api")
    application.dependency_overrides[get_db] = lambda: db_session
    now = datetime.now(timezone.utc)
    db_session.add(Event(
        entity_type="ACADEMIC_FIXTURE", entity_id=ACADEMIC_SOURCE, type="ACADEMIC_PLANNING_WINDOW",
        details={"starts_at": now.isoformat(), "ends_at": (now + timedelta(days=7)).isoformat()},
    ))
    db_session.flush()
    # The HTTP tests cover route permissions. Compose acceptance also uses the actual identity marker.
    monkeypatch.setattr(evaluator, "check_identity", lambda _db: None)
    monkeypatch.setattr("app.api.dependencies.check_identity", lambda _db: None)

    class Redis:
        calls = 0
        def eval(self, *_):
            self.calls += 1
            return [self.calls, 60]
        def close(self):
            pass

    limiter = Redis()
    monkeypatch.setattr(auth_rate_limit, "_new_client", lambda: limiter)
    return TestClient(application)


def test_evaluator_configuration_requires_academic_mode():
    with pytest.raises(ValidationError, match="requires the isolated academic environment"):
        Settings(app_env="development", evaluator_access=True)


def test_evaluator_token_is_scoped_unique_and_expires(settings, monkeypatch):
    monkeypatch.setattr(security.time, "time", lambda: 10)
    first, ttl = security.create_evaluator_token()
    second, _ = security.create_evaluator_token()
    account, _ = security.create_access_token(123)
    assert ttl == 1800
    assert first != second
    assert security.is_evaluator_token(first)
    assert security.decode_access_token(first) is None
    assert not security.is_evaluator_token(account)
    assert security.decode_access_token(account) == 123
    settings.demo_instance_id = uuid4()
    assert not security.is_evaluator_token(first)
    settings.demo_instance_id = uuid4()
    fresh, _ = security.create_evaluator_token()
    monkeypatch.setattr(security.time, "time", lambda: 10 + ttl)
    assert not security.is_evaluator_token(fresh)


def test_demo_session_allows_browsing_and_denies_writes(client):
    login = client.post("/api/auth/demo")
    assert login.status_code == 200
    assert login.headers["Cache-Control"] == "no-store"
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    identity = client.get("/api/auth/me", headers=headers)
    assert identity.json()["role"] == "DEMO_VIEWER"
    assert client.get("/api/vessels", headers=headers).status_code == 200
    assert client.get("/api/operations/scheduling/demo-window", headers=headers).status_code == 200
    assert client.post("/api/vessels", headers=headers, json={"imo": "1234567", "name": "Blocked"}).status_code == 403
    token, _ = security.create_access_token(1)
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + token}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "invalid@example.test", "password": "invalid"}).status_code == 404
    assert client.post("/api/auth/register", json={
        "email": "test@example.test", "name": "Blocked", "password": "test-password-123",
        "password_confirmation": "test-password-123",
    }).status_code == 404


def test_demo_issuance_rate_limits_and_fails_closed(client, monkeypatch):
    for _ in range(12):
        assert client.post("/api/auth/demo").status_code == 200
    limited = client.post("/api/auth/demo")
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"

    def unavailable():
        raise ConnectionError

    monkeypatch.setattr(auth_rate_limit, "_new_client", unavailable)
    assert client.post("/api/auth/demo").status_code == 503


def test_demo_session_requires_identity_and_fixture(client, db_session, monkeypatch):
    db_session.query(Event).delete()
    assert client.post("/api/auth/demo").status_code == 503

    def reject(_db):
        raise HTTPException(403, "Academic database identity mismatch")

    monkeypatch.setattr(evaluator, "check_identity", reject)
    assert client.post("/api/auth/demo").status_code == 403

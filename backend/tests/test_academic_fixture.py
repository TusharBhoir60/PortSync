from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import academic_fixture as fixture
from app.models import DurationProfile, Event, Job, Resource, ResourceAvailabilityWindow, User, YardSlot
from app.scheduling.eligibility import assess_scheduling_eligibility
from app.schemas.scheduling_data import EligibilityRequest


def accounts(db):
    users = []
    for role in ("ADMIN", "PORT_OPERATOR"):
        user = User(name="Fixture test", email=role.lower().replace("_", "-")+"@academic.example.test",
                    password_hash="unused-test-only", role=role, active=True, account_status="ACTIVE")
        db.add(user)
        users.append(user)
    db.flush()
    return users


def test_fixture_refuses_standard_runtime():
    with pytest.raises(RuntimeError, match="academic demo mode"):
        fixture.run()


def test_standard_eligibility_excludes_fixture_and_repeat_preserves_edits(db_session):
    db = db_session
    accounts(db)
    manifest = fixture._apply(db, False)
    db.flush()
    count = db.scalar(select(func.count(Event.id)))
    job = db.get(Job, manifest["job_ids"][0])
    request = EligibilityRequest(job_ids=[job.id], starts_at=manifest["starts_at"], ends_at=manifest["ends_at"])
    assert "APPROVED_DURATION_PROFILE_MISSING" in assess_scheduling_eligibility(db, request).items[0].reasons
    job.destination = "Operator edit"
    assert fixture._apply(db, False) == manifest
    assert job.destination == "Operator edit"
    assert db.scalar(select(func.count(Event.id))) == count
    with pytest.raises(ValueError, match="expired"):
        fixture._apply(db, True)


def test_fixture_collision_rolls_back_prior_inserts(db_session):
    db = db_session
    accounts(db)
    db.add(YardSlot(id="ACA-Y7", block="EXISTING", capacity=1))
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        fixture._apply(db, False)
    assert db.scalar(select(func.count(Resource.id))) == 0
    assert db.scalar(select(func.count(Event.id))) == 0
    assert db.get(YardSlot, "ACA-Y7").block == "EXISTING"


def test_evaluation_reuses_approved_users_and_seeds_once(db_session):
    admin, operator = accounts(db_session)
    db_session.add(Event(entity_type="USER", entity_id=str(admin.id), type="ADMIN_BOOTSTRAPPED", details={}))
    db_session.flush()
    before = db_session.scalar(select(func.count(User.id)))
    manifest = fixture._apply_evaluation(db_session, admin.id, operator.id)
    db_session.flush()
    assert len(manifest["job_ids"]) == 8
    assert fixture._apply_evaluation(db_session, admin.id, operator.id) == manifest
    assert db_session.scalar(select(func.count(User.id))) == before
    assert db_session.scalar(select(func.count(Job.id))) == 8


def test_evaluation_refuses_any_existing_operational_rows_or_events(db_session):
    admin, operator = accounts(db_session)
    with db_session.begin_nested() as transaction:
        db_session.add(YardSlot(id="UNRELATED", block="EXISTING", capacity=1))
        db_session.flush()
        with pytest.raises(ValueError, match="empty operational database"):
            fixture._apply_evaluation(db_session, admin.id, operator.id)
        transaction.rollback()
    db_session.add(Event(entity_type="JOB", entity_id="1000", type="OLD_OPERATION", details={}))
    db_session.flush()
    with pytest.raises(ValueError, match="empty operational database"):
        fixture._apply_evaluation(db_session, admin.id, operator.id)
    assert db_session.scalar(select(func.count(Resource.id))) == 0


def test_refresh_appends_only_after_expiry_and_preserves_operator_changes(db_session):
    db = db_session
    admin, operator = accounts(db)
    start = datetime.now(timezone.utc) - timedelta(days=8)
    cap, jobs = fixture._dataset(db, start, admin, operator)
    old = fixture._period(db, start, cap, admin, 1, jobs)
    db.flush()
    job = db.get(Job, jobs[0])
    job.status = "CANCELLED"
    window = db.scalars(select(ResourceAvailabilityWindow)).first()
    with db.begin_nested() as txn:
        window.status = "CANCELLED"
        db.flush()
        with pytest.raises(ValueError, match="was changed"):
            fixture._apply(db, True)
        txn.rollback()
    current = fixture._apply(db, True)
    assert current["version"] == 2 and current["job_ids"] == jobs
    assert job.status == "CANCELLED" and job.release_at == start
    assert db.get(DurationProfile, old["profile_id"]).effective_period.upper == start + fixture.PERIOD
    assert db.scalar(select(func.count(ResourceAvailabilityWindow.id))) == 4


@pytest.mark.parametrize("environment", ["development", "production", "academic-demo", "evaluation-mvp"])
def test_persisted_draft_is_confined_to_academic_policy(db_session, monkeypatch, environment):
    from app.core.config import Settings
    from app.scheduling import eligibility
    from app.scheduling.optimization_snapshot import build_validated_optimization_problem
    from uuid import uuid4

    db = db_session
    accounts(db)
    m = fixture._apply(db, False)
    db.flush()
    evaluation = {"evaluation_postgres_host": "dpg-eval-a",
                  "database_url": "postgresql+psycopg://operator:test@dpg-eval-a/demo?sslmode=require"}
    settings = Settings(app_env=environment, academic_demo=environment == "academic-demo",
                        auth_secret="x" * 40, demo_instance_id=uuid4(), mqtt_host="mosquitto",
                        redis_url="redis://redis:6379/0",
                        **(evaluation if environment == "evaluation-mvp" else {
                            "database_url": "postgresql+psycopg://academic_app@postgres:5432/portsync_academic",
                        }))
    monkeypatch.setattr(eligibility, "get_settings", lambda: settings)
    monkeypatch.setattr("app.scheduling.optimization_snapshot.get_settings", lambda: settings)
    req = EligibilityRequest(job_ids=m["job_ids"][:1], starts_at=m["starts_at"], ends_at=m["ends_at"])
    problem = build_validated_optimization_problem(db, req)
    if settings.academic_inputs:
        assert problem.input_provenance == "ACADEMIC_SNAPSHOT"
        assert problem.jobs[0].duration_profile_provenance == "SYNTHETIC"
        db.get(DurationProfile, m["profile_id"]).source = "unrelated"
        db.flush()
        assert not build_validated_optimization_problem(db, req).jobs
    else:
        assert problem.input_provenance == "OPERATIONAL_SNAPSHOT"
        assert not problem.jobs

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import anyio
import httpx
import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token, hash_password
from app.api.dependencies import get_repeatable_read_db
from app.core.database import get_session_factory
from app.main import app
from app.models import Container, Dispatch, Job, Plan, Reservation, User
from app.operations.validation import validate_operational_request
from app.scheduling import service as scheduling_service
from app.scheduling.edf import EdfCandidate, order_earliest_deadline_first
from app.schemas.operational_validation import OperationalValidationRequest
from app.schemas.operational_validation import OperationalValidationResponse, ValidationFinding
from app.schemas.scheduling import EdfScheduleRequest


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(method, path, **kwargs)

    return anyio.run(call)


@pytest.fixture
def override_schedule_snapshot_db(override_db):
    def provide_session():
        yield override_db

    app.dependency_overrides[get_repeatable_read_db] = provide_session
    try:
        yield override_db
    finally:
        app.dependency_overrides.pop(get_repeatable_read_db, None)


@pytest.fixture
def operator_headers(override_db, override_schedule_snapshot_db):
    user = User(
        name="EDF Operator",
        email="edf-operator@example.test",
        password_hash=hash_password("test-passphrase"),
        role="PORT_OPERATOR",
        active=True,
    )
    override_db.add(user)
    override_db.flush()
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def create_job(override_db, *, label: str, deadline: datetime, status: str = "PENDING", ready: bool = True) -> Job:
    container = Container(
        id=f"EDF-CONT-{label}", type="DRY", size_ft=20, weight_kg=500,
        status="WAITING", clearance="CLEARED",
    )
    override_db.add(container)
    override_db.flush()
    job = Job(
        container_id=container.id,
        origin="ORIGIN",
        destination="DESTINATION",
        release_at=deadline - timedelta(hours=1),
        deadline_at=deadline,
        ready_at=datetime(2029, 1, 1, tzinfo=timezone.utc) if ready else None,
        status=status,
    )
    override_db.add(job)
    override_db.flush()
    return job


def test_jobs_are_ordered_by_earliest_deadline(operator_headers, override_db):
    base = datetime(2030, 1, 1, tzinfo=timezone.utc)
    later = create_job(override_db, label="LATER", deadline=base + timedelta(hours=3))
    earliest = create_job(override_db, label="EARLIEST", deadline=base + timedelta(hours=1))
    middle = create_job(override_db, label="MIDDLE", deadline=base + timedelta(hours=2))

    response = request(
        "POST", "/api/operations/scheduling/edf", headers=operator_headers,
        json={"job_ids": [later.id, earliest.id, middle.id]},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["algorithm"] == "EDF"
    assert body["algorithm_version"] == "1.0"
    assert body["status"] == "ORDERED"
    assert body["execution_feasibility"] == "NOT_EVALUATED"
    assert [job["job_id"] for job in body["ordered_jobs"]] == [earliest.id, middle.id, later.id]
    assert [job["rank"] for job in body["ordered_jobs"]] == [1, 2, 3]
    assert body["validation_status"] == "INDETERMINATE"
    assert any("dependency/precedence representation" in rule for rule in body["validation_not_assessed"])
    assert body["assessment"] == {
        "priority_ordering": "GENERATED",
        "operational_validation": "INCOMPLETE",
        "execution_feasibility": "NOT_EVALUATED",
    }
    first = body["ordered_jobs"][0]
    assert {item["code"] for item in first["inclusion_reasons"]} >= {
        "STATUS_PENDING", "JOB_READY", "VALIDATION_BLOCKING_CHECKS_PASSED",
    }
    assert first["ordering_reason"] == "This is the earliest deadline among eligible jobs."
    assert first["tie_break_reason"] is None
    assert {item["code"] for item in body["unresolved_constraints"]} >= {
        "JOB_DEPENDENCIES_UNMODELED", "PROCESSING_DURATIONS_UNDEFINED",
        "RESOURCE_COMPATIBILITY_UNDEFINED", "RESERVATION_WINDOWS_UNDEFINED",
        "EQUIPMENT_FRESHNESS_THRESHOLDS_UNDEFINED", "PLANNING_WINDOW_UNRESOLVED",
    }
    window = next(item for item in body["unresolved_constraints"] if item["code"] == "PLANNING_WINDOW_UNRESOLVED")
    assert window["details"] == {"source_window_assumption": 32, "endpoint_request_limit": 100}
    assert body["data_snapshot_at"] is not None


def test_equal_deadlines_use_stable_job_id_tiebreak(operator_headers, override_db):
    deadline = datetime(2030, 2, 1, tzinfo=timezone.utc)
    first_created = create_job(override_db, label="TIE-A", deadline=deadline)
    second_created = create_job(override_db, label="TIE-B", deadline=deadline)

    results = [
        request("POST", "/api/operations/scheduling/edf", headers=operator_headers,
                json={"job_ids": [second_created.id, first_created.id]})
        for _ in range(2)
    ]

    assert all(response.status_code == 200 for response in results)
    expected = sorted([first_created.id, second_created.id])
    assert [[job["job_id"] for job in response.json()["ordered_jobs"]] for response in results] == [expected, expected]
    assert all(job["tie_break_key"] == job["job_id"] for job in results[0].json()["ordered_jobs"])
    assert "job_id ascending" in results[0].json()["tie_breaker"]
    assert all(job["tie_break_reason"] for job in results[0].json()["ordered_jobs"])


def test_missing_deadline_is_excluded_explicitly():
    valid = EdfCandidate(job_id=10, deadline_at=datetime(2030, 1, 1, tzinfo=timezone.utc))
    missing = EdfCandidate(job_id=11, deadline_at=None)

    ordered, excluded = order_earliest_deadline_first([missing, valid])

    assert [entry.job_id for entry in ordered] == [10]
    assert [(entry.job_id, entry.code) for entry in excluded] == [(11, "MISSING_DEADLINE")]


def test_missing_job_is_excluded_with_validation_reason(operator_headers, override_db):
    valid = create_job(override_db, label="VALID", deadline=datetime(2030, 3, 1, tzinfo=timezone.utc))

    response = request(
        "POST", "/api/operations/scheduling/edf", headers=operator_headers,
        json={"job_ids": [valid.id, 999999999]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "PARTIAL"
    assert [job["job_id"] for job in body["ordered_jobs"]] == [valid.id]
    assert body["excluded_jobs"][0]["job_id"] == 999999999
    assert body["excluded_jobs"][0]["reasons"] == [{"code": "JOB_NOT_FOUND", "reason": "Job does not exist."}]
    assert body["excluded_jobs"][0]["validation_findings"][0]["code"] == "JOB_NOT_FOUND"
    assert body["assessment"]["priority_ordering"] == "GENERATED"
    assert body["assessment"]["operational_validation"] == "FAILED"
    assert any(finding["code"] == "JOB_NOT_FOUND" for finding in body["validation_findings"])


def test_non_pending_or_not_ready_jobs_are_excluded_without_state_changes(operator_headers, override_db):
    base = datetime(2030, 4, 1, tzinfo=timezone.utc)
    active = create_job(override_db, label="ACTIVE", deadline=base, status="ACTIVE")
    not_ready = create_job(override_db, label="NOT-READY", deadline=base + timedelta(hours=1), ready=False)

    response = request(
        "POST", "/api/operations/scheduling/edf", headers=operator_headers,
        json={"job_ids": [active.id, not_ready.id]},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "NO_ELIGIBLE_JOBS"
    reasons = {item["job_id"]: {reason["code"] for reason in item["reasons"]} for item in response.json()["excluded_jobs"]}
    assert reasons == {active.id: {"JOB_STATUS_NOT_ELIGIBLE"}, not_ready.id: {"JOB_NOT_READY"}}
    assert override_db.get(Job, active.id).status == "ACTIVE"
    assert override_db.get(Job, not_ready.id).status == "PENDING"


def test_unknown_indeterminate_validation_rule_blocks_ordering(operator_headers, override_db, monkeypatch):
    job = create_job(override_db, label="INDETERMINATE", deadline=datetime(2030, 5, 1, tzinfo=timezone.utc))
    finding = ValidationFinding(
        code="UNRESOLVED", severity="WARNING", entity_type="JOB", entity_id=str(job.id),
        message="An unresolved validation rule applies.", constraint="unknown_rule",
    )
    monkeypatch.setattr(
        "app.scheduling.service.validate_operational_request",
        lambda _db, _request: OperationalValidationResponse(
            valid=None, status="INDETERMINATE", findings=[finding],
            not_assessed=["unrecognized safety constraint"], assessed_rules=[],
        ),
    )

    response = request(
        "POST", "/api/operations/scheduling/edf", headers=operator_headers,
        json={"job_ids": [job.id]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "NO_ELIGIBLE_JOBS"
    assert body["ordered_jobs"] == []
    assert body["excluded_jobs"][0]["reasons"] == [{
        "code": "UNRESOLVED_VALIDATION_RULE", "reason": "unrecognized safety constraint",
    }]
    assert body["validation_findings"][0]["code"] == "UNRESOLVED"
    assert body["assessment"] == {
        "priority_ordering": "NOT_GENERATED",
        "operational_validation": "INCOMPLETE",
        "execution_feasibility": "NOT_EVALUATED",
    }


def test_validation_pass_state_is_distinct_from_execution_feasibility(operator_headers, override_db, monkeypatch):
    job = create_job(override_db, label="VALIDATION-PASSED", deadline=datetime(2030, 5, 15, tzinfo=timezone.utc))
    monkeypatch.setattr(
        "app.scheduling.service.validate_operational_request",
        lambda _db, _request: OperationalValidationResponse(
            valid=True, status="VALID", findings=[], not_assessed=[], assessed_rules=["job_exists"]
        ),
    )

    response = request(
        "POST", "/api/operations/scheduling/edf", headers=operator_headers,
        json={"job_ids": [job.id]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["assessment"] == {
        "priority_ordering": "GENERATED",
        "operational_validation": "PASSED",
        "execution_feasibility": "NOT_EVALUATED",
    }
    assert body["execution_feasibility"] == "NOT_EVALUATED"


def test_multiple_validation_findings_are_returned_and_exclude_job(operator_headers, override_db, monkeypatch):
    job = create_job(override_db, label="MULTI-FINDING", deadline=datetime(2030, 6, 1, tzinfo=timezone.utc))
    findings = [
        ValidationFinding(
            code=code, severity="ERROR", entity_type=entity_type, entity_id=entity_id,
            message=message, constraint=code.lower(),
        )
        for code, message, entity_type, entity_id in (
            ("RULE_A", "First rule failed.", "JOB", str(job.id)),
            ("RULE_B", "Second rule failed.", "CONTAINER", job.container_id),
        )
    ]
    monkeypatch.setattr(
        "app.scheduling.service.validate_operational_request",
        lambda _db, _request: OperationalValidationResponse(
            valid=False, status="INVALID", findings=findings, not_assessed=[], assessed_rules=[],
        ),
    )

    response = request(
        "POST", "/api/operations/scheduling/edf", headers=operator_headers,
        json={"job_ids": [job.id]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ordered_jobs"] == []
    assert {finding["code"] for finding in body["validation_findings"]} == {"RULE_A", "RULE_B"}
    assert {reason["code"] for reason in body["excluded_jobs"][0]["reasons"]} == {"RULE_A", "RULE_B"}


def test_empty_and_oversized_requests(operator_headers):
    empty = request("POST", "/api/operations/scheduling/edf", headers=operator_headers, json={"job_ids": []})
    oversized = request(
        "POST", "/api/operations/scheduling/edf", headers=operator_headers,
        json={"job_ids": list(range(1, 102))},
    )
    assert empty.status_code == 200
    assert empty.json()["status"] == "NO_ELIGIBLE_JOBS"
    assert empty.json()["validation_status"] == "NOT_RUN"
    assert oversized.status_code == 422


def test_edf_endpoint_does_not_mutate_operational_state(operator_headers, override_db):
    job = create_job(override_db, label="READ-ONLY", deadline=datetime(2030, 7, 1, tzinfo=timezone.utc))
    before = {
        "job_status": override_db.get(Job, job.id).status,
        "plans": override_db.scalar(select(func.count(Plan.id))),
        "reservations": override_db.scalar(select(func.count(Reservation.id))),
        "dispatches": override_db.scalar(select(func.count(Dispatch.id))),
    }

    response = request(
        "POST", "/api/operations/scheduling/edf", headers=operator_headers,
        json={"job_ids": [job.id]},
    )
    after = {
        "job_status": override_db.get(Job, job.id).status,
        "plans": override_db.scalar(select(func.count(Plan.id))),
        "reservations": override_db.scalar(select(func.count(Reservation.id))),
        "dispatches": override_db.scalar(select(func.count(Dispatch.id))),
    }

    assert response.status_code == 200
    assert before == after


def test_edf_endpoint_requires_authentication(operator_headers):
    response = request("POST", "/api/operations/scheduling/edf", json={"job_ids": []})
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


def test_schedule_snapshot_remains_consistent_during_concurrent_job_change(monkeypatch):
    suffix = uuid4().hex
    container_id = f"EDF-SNAPSHOT-CONT-{suffix}"
    snapshot_dependency = get_repeatable_read_db()
    writer = get_session_factory()()
    snapshot = None
    try:
        container = Container(
            id=container_id, type="DRY", size_ft=20, weight_kg=100,
            status="WAITING", clearance="CLEARED",
        )
        writer.add(container)
        writer.flush()
        job = Job(
            container_id=container_id, origin="A", destination="B",
            release_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
            deadline_at=datetime(2030, 1, 2, tzinfo=timezone.utc),
            ready_at=datetime(2029, 12, 31, tzinfo=timezone.utc), status="PENDING",
        )
        writer.add(job)
        writer.commit()

        job_id = job.id
        snapshot = next(snapshot_dependency)
        assert snapshot.execute(select(func.current_setting("transaction_isolation"))).scalar_one() == "repeatable read"
        assert snapshot.execute(select(func.current_setting("transaction_read_only"))).scalar_one() == "on"

        def validate_then_change_job(db, payload):
            result = validate_operational_request(db, payload)
            # Ensure the subsequent scheduling query must read the row again,
            # rather than reuse an ORM object already loaded by validation.
            db.expunge_all()
            writer.query(Job).filter(Job.id == job_id).update(
                {Job.status: "CANCELLED"}, synchronize_session=False
            )
            writer.commit()
            return result

        monkeypatch.setattr(scheduling_service, "validate_operational_request", validate_then_change_job)
        result = scheduling_service.create_edf_order(snapshot, EdfScheduleRequest(job_ids=[job_id]))

        assert result.status == "ORDERED"
        assert [item.job_id for item in result.ordered_jobs] == [job_id]
        assert result.data_snapshot_at is not None
        assert writer.scalar(select(Job.status).where(Job.id == job_id)) == "CANCELLED"
    finally:
        if snapshot is not None:
            snapshot_dependency.close()
        writer.rollback()
        writer.query(Job).filter(Job.container_id == container_id).delete(synchronize_session=False)
        writer.query(Container).filter(Container.id == container_id).delete(synchronize_session=False)
        writer.commit()
        writer.close()

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Event as ThreadEvent, Thread
from types import SimpleNamespace
from uuid import uuid4

import anyio
import asyncio
from dataclasses import replace
from multiprocessing import get_context
import httpx
from fastapi import Response
import pytest
from psycopg.types.range import Range
from sqlalchemy import create_engine, delete, func, select, text, update
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session
from ortools.sat.python import cp_model

from app.api import optimization as optimization_route
from app.api import dependencies as api_dependencies
from app.api.dependencies import read_only_repeatable_read_session
from app.core.database import get_engine
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import (
    Capability,
    Container,
    Dispatch,
    DurationProfile,
    Event,
    Job,
    JobResourceRequirement,
    Plan,
    Reservation,
    Resource,
    ResourceAvailabilityWindow,
    ResourceCapability,
    User,
)
from app.scheduling import optimization_api as optimization_service
from app.scheduling import optimization_snapshot as optimization_snapshot_module
from app.scheduling.cp_sat import (
    ActiveReservation,
    OptimizationProblem,
    ResourceOption,
    SchedulableJob,
    SolveConfig,
    TimeInterval,
    solve_cp_sat,
)
from app.schemas.optimization_api import OptimizationApiRequest

UTC = timezone.utc
API_PATH = "/api/operations/scheduling/optimization"


def _child_process_acquire_local_lock(barrier, queue):
    from app.api.optimization import _optimization_admission_lock

    acquired = _optimization_admission_lock.acquire(blocking=False)
    queue.put(acquired)
    if acquired:
        barrier.wait(timeout=5)
        _optimization_admission_lock.release()


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, **kwargs)
    return anyio.run(call)


def headers_for(session, role: str) -> dict[str, str]:
    user = User(
        name=f"Optimization {role}",
        email=f"optimization-{role.lower()}-{uuid4().hex}@example.test",
        password_hash=hash_password("test-passphrase"),
        role=role,
        active=True,
    )
    session.add(user)
    session.flush()
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def optimization_snapshot(override_db, monkeypatch):
    @contextmanager
    def use_test_transaction():
        yield override_db

    monkeypatch.setattr(optimization_service, "read_only_repeatable_read_session", use_test_transaction)
    return override_db


def payload(job_ids, *, starts_at=None, ends_at=None, **overrides):
    now = datetime.now(UTC)
    body = {
        "schema_version": "1.0",
        "job_ids": job_ids,
        "horizon": {
            "starts_at": (starts_at or now - timedelta(minutes=1)).isoformat(),
            "ends_at": (ends_at or now + timedelta(hours=1)).isoformat(),
        },
        "solver_configuration": {"max_time_seconds": 1.0},
        "objective_configuration": {"primary": "MINIMIZE_UNASSIGNED_JOBS"},
    }
    body.update(overrides)
    return body


def add_candidate(session, actor_id: int):
    now = datetime.now(UTC)
    horizon_start = now - timedelta(minutes=1)
    horizon_end = now + timedelta(hours=1)
    container = Container(
        id=f"OPT-C-{uuid4().hex[:10]}", type="TEST", size_ft=20, weight_kg=Decimal("100"),
        status="WAITING", clearance="CLEARED",
    )
    session.add(container)
    session.flush()
    job = Job(
        container_id=container.id,
        origin="TEST-ORIGIN",
        destination="TEST-DESTINATION",
        release_at=now - timedelta(minutes=2),
        ready_at=now - timedelta(seconds=30),
        deadline_at=now + timedelta(minutes=30),
        status="PENDING",
    )
    resource = Resource(id=f"OPT-R-{uuid4().hex[:8]}", type="CRANE", status="AVAILABLE")
    capability = Capability(code=f"OPT_{uuid4().hex[:8].upper()}", description="test-only", created_by=actor_id)
    session.add_all([job, resource, capability])
    session.flush()
    period = Range(now - timedelta(days=1), now + timedelta(days=2), bounds="[)")
    session.add_all([
        JobResourceRequirement(
            job_id=job.id, role_code="PRIMARY", operation_code="MOVE",
            capability_id=capability.id, created_by=actor_id,
        ),
        ResourceCapability(
            resource_id=resource.id, capability_id=capability.id, effective_period=period,
            source="test-only", status="ACTIVE", created_by=actor_id,
        ),
        DurationProfile(
            operation_code="MOVE", role_code="PRIMARY", capability_id=capability.id, version=1,
            duration_value=Decimal("30"), duration_unit="SECOND", effective_period=period,
            provenance_type="APPROVED_STUDY", source="test-only", approval_status="APPROVED",
            created_by=actor_id, approved_by=actor_id, approved_at=now,
        ),
        ResourceAvailabilityWindow(
            resource_id=resource.id, period=period, kind="AVAILABLE", source="test-only",
            status="ACTIVE", created_by=actor_id,
        ),
    ])
    session.flush()
    return job, resource


@pytest.fixture
def committed_optimization_candidate():
    """Persist isolated records so independent PostgreSQL snapshots can see them."""
    suffix = uuid4().hex
    session = Session(get_engine(), expire_on_commit=False)
    user = User(
        name="Optimization integration operator",
        email=f"optimization-integration-{suffix}@example.test",
        password_hash=hash_password("test-passphrase"),
        role="PORT_OPERATOR",
        active=True,
    )
    session.add(user)
    session.flush()
    token, _ = create_access_token(user.id)
    job, resource = add_candidate(session, user.id)
    candidate = {
        "actor_id": user.id,
        "job_id": job.id,
        "resource_id": resource.id,
        "capability_id": session.scalar(select(Capability.id).where(Capability.created_by == user.id)),
        "container_id": job.container_id,
        "headers": {"Authorization": f"Bearer {token}"},
        "ready_at": job.ready_at,
    }
    session.commit()
    session.close()
    try:
        yield candidate
    finally:
        with Session(get_engine()) as cleanup:
            cleanup.execute(delete(Reservation).where(Reservation.resource_id == candidate["resource_id"]))
            cleanup.execute(delete(ResourceAvailabilityWindow).where(
                ResourceAvailabilityWindow.resource_id == candidate["resource_id"]
            ))
            cleanup.execute(delete(ResourceCapability).where(
                ResourceCapability.resource_id == candidate["resource_id"]
            ))
            cleanup.execute(delete(JobResourceRequirement).where(
                JobResourceRequirement.job_id == candidate["job_id"]
            ))
            cleanup.execute(delete(DurationProfile).where(
                DurationProfile.capability_id == candidate["capability_id"]
            ))
            cleanup.execute(delete(Job).where(Job.id == candidate["job_id"]))
            cleanup.execute(delete(Resource).where(Resource.id == candidate["resource_id"]))
            cleanup.execute(delete(Capability).where(Capability.id == candidate["capability_id"]))
            cleanup.execute(delete(Container).where(Container.id == candidate["container_id"]))
            cleanup.execute(delete(User).where(User.id == candidate["actor_id"]))
            cleanup.commit()


def test_endpoint_requires_authentication_and_exact_port_operator_role(optimization_snapshot):
    job = Job  # Keep the request IDs syntactically valid without requiring a stored row for denials.
    del job
    body = payload([987654321])
    unauthenticated = request("POST", API_PATH, json=body)
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["code"] == "UNAUTHENTICATED"

    for role in ("ADMIN", "EQUIPMENT_OPERATOR", "YARD_OPERATOR", "CUSTOMS_DISPATCH"):
        denied = request("POST", API_PATH, headers=headers_for(optimization_snapshot, role), json=body)
        assert denied.status_code == 403
        assert denied.json()["code"] == "FORBIDDEN"


@pytest.mark.parametrize("mutate", [
    lambda body: body.update(job_ids=list(range(1, 34))),
    lambda body: body.update(job_ids=[1, 1]),
    lambda body: body.update(job_ids=[0]),
    lambda body: body["horizon"].update(ends_at=(datetime.now(UTC) + timedelta(days=8)).isoformat()),
    lambda body: body["solver_configuration"].update(max_time_seconds=5.01),
    lambda body: body["solver_configuration"].update(max_time_seconds="2"),
    lambda body: body["solver_configuration"].update(random_seed=2**31),
    lambda body: body["solver_configuration"].update(num_search_workers=9),
    lambda body: body["solver_configuration"].update(max_jobs=1),
    lambda body: body["objective_configuration"].update(soft_deadline_policy={"policy_id": "x", "approval_reference": "y"}),
    lambda body: body.update(snapshot={"jobs": []}),
])
def test_request_validation_rejects_invalid_values_and_client_state(optimization_snapshot, mutate):
    headers = headers_for(optimization_snapshot, "PORT_OPERATOR")
    body = payload([1, 2])
    mutate(body)
    response = request("POST", API_PATH, headers=headers, json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_request_defaults_and_unsupported_soft_deadline_reference_are_explicit():
    body = payload([1])
    body["solver_configuration"] = {}
    config = OptimizationApiRequest.model_validate(body)
    assert config.solver_configuration.max_time_seconds == 2.0
    assert config.solver_configuration.max_jobs == 32
    assert config.solver_configuration.num_search_workers == 1
    assert config.objective_configuration.minimize_resource_idle_time is False
    body["objective_configuration"]["soft_deadline_policy"] = {"policy_id": "policy", "approval_reference": "untrusted"}
    with pytest.raises(ValueError):
        OptimizationApiRequest.model_validate(body)


@pytest.mark.parametrize("schema_version", ["1.0", "1.1"])
def test_successful_request_returns_validated_proposal_without_operational_writes(optimization_snapshot, schema_version):
    db = optimization_snapshot
    headers = headers_for(db, "PORT_OPERATOR")
    actor_id = db.scalar(select(User.id).where(User.role == "PORT_OPERATOR").order_by(User.id.desc()))
    job, resource = add_candidate(db, actor_id)
    counts_before = {
        "jobs": db.scalar(select(func.count(Job.id))),
        "resources": db.scalar(select(func.count(Resource.id))),
        "reservations": db.scalar(select(func.count(Reservation.id))),
        "plans": db.scalar(select(func.count(Plan.id))),
        "dispatches": db.scalar(select(func.count(Dispatch.id))),
        "events": db.scalar(select(func.count(Event.id))),
    }
    now = datetime.now(UTC)
    response = request("POST", API_PATH, headers=headers, json=payload(
        [job.id], starts_at=now - timedelta(minutes=1), ends_at=now + timedelta(minutes=30),
        schema_version=schema_version,
    ))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["schema_version"] == schema_version
    assert body["outcome"] == "SOLVER_RESULT"
    assert body["result_status"] == "PROPOSAL"
    assert body["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert body["execution_feasibility"] == "NOT_EVALUATED"
    assert body["validation"]["status"] == "VALID"
    assert body["solver_configuration"]["num_search_workers"] == 1
    assert body["solver_metadata"]["input_provenance"] == "OPERATIONAL_SNAPSHOT"
    assert body["data_snapshot_at"]
    assert len(body["assignments"]) == 1
    if schema_version == "1.1":
        assert body["assignments"][0]["duration_provenance"] == "APPROVED_STUDY"
    else:
        assert "duration_provenance" not in body["assignments"][0]
    assert body["assignments"][0]["resource_id"] == resource.id
    assert body["objective_configuration"]["soft_deadline_policy"] is None
    counts_after = {
        "jobs": db.scalar(select(func.count(Job.id))),
        "resources": db.scalar(select(func.count(Resource.id))),
        "reservations": db.scalar(select(func.count(Reservation.id))),
        "plans": db.scalar(select(func.count(Plan.id))),
        "dispatches": db.scalar(select(func.count(Dispatch.id))),
        "events": db.scalar(select(func.count(Event.id))),
    }
    assert counts_after == counts_before


def test_no_eligible_jobs_short_circuits_solver_and_returns_exclusions(optimization_snapshot, monkeypatch):
    headers = headers_for(optimization_snapshot, "PORT_OPERATOR")
    monkeypatch.setattr(optimization_service, "solve_cp_sat", lambda *_args, **_kwargs: pytest.fail("solver must not run"))
    response = request("POST", API_PATH, headers=headers, json=payload([987654321]))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["outcome"] == "NO_ELIGIBLE_JOBS"
    assert body["result_status"] == "NO_ELIGIBLE_JOBS"
    assert body["solver_status"] == "NOT_RUN"
    assert body["objective_stages"] == []
    assert body["assignments"] == []
    assert body["excluded_jobs"][0]["job_id"] == 987654321
    assert body["execution_feasibility"] == "NOT_EVALUATED"


def _normalized_problem(*, with_reservations=()):
    start = datetime(2035, 1, 1, tzinfo=UTC)
    end = start + timedelta(minutes=5)
    job = SchedulableJob(
        job_id=7, earliest_start=start, deadline_at=end,
        duration_seconds=30, duration_profile_id=17, duration_profile_version=1,
        duration_profile_approval_status="APPROVED", duration_profile_provenance="APPROVED_STUDY",
        required_capability_id=23, required_role_count=1,
        resource_options=(ResourceOption("API-CRANE", 23, (TimeInterval(start, end),)),),
    )
    return OptimizationProblem(
        data_snapshot_at=start,
        horizon=TimeInterval(start, end),
        jobs=(job,),
        active_reservations=tuple(with_reservations),
    )


def _service_request():
    return OptimizationApiRequest.model_validate(payload([7]))


def test_infeasible_and_timeout_solver_statuses_are_preserved(monkeypatch):
    req = _service_request()
    problem = _normalized_problem(with_reservations=(
        ActiveReservation("API-CRANE", TimeInterval(datetime(2035, 1, 1, tzinfo=UTC), datetime(2035, 1, 1, 0, 2, tzinfo=UTC)), 1),
        ActiveReservation("API-CRANE", TimeInterval(datetime(2035, 1, 1, 0, 1, tzinfo=UTC), datetime(2035, 1, 1, 0, 3, tzinfo=UTC)), 2),
    ))

    @contextmanager
    def snapshot():
        yield object()

    monkeypatch.setattr(optimization_service, "read_only_repeatable_read_session", snapshot)
    monkeypatch.setattr(optimization_service, "build_validated_optimization_problem", lambda *_: problem)
    infeasible = optimization_service.create_optimization_response(req)
    assert infeasible.result_status == "NO_SOLUTION"
    assert infeasible.solver_status == "INFEASIBLE"
    assert infeasible.assignments == []

    class UnknownSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()

        def Solve(self, _model):
            return cp_model.UNKNOWN

        def BestObjectiveBound(self):
            return 0

    monkeypatch.setattr(
        optimization_service,
        "solve_cp_sat",
        lambda p, c: solve_cp_sat(p, c, solver_factory=UnknownSolver),
    )
    unknown = optimization_service.create_optimization_response(req)
    assert unknown.result_status == "NO_SOLUTION"
    assert unknown.solver_status == "UNKNOWN"
    assert unknown.assignments == []


def test_timeout_with_incumbent_remains_feasible(monkeypatch):
    req = _service_request()
    problem = _normalized_problem()

    @contextmanager
    def snapshot():
        yield object()

    monkeypatch.setattr(optimization_service, "read_only_repeatable_read_session", snapshot)
    monkeypatch.setattr(optimization_service, "build_validated_optimization_problem", lambda *_: problem)

    class IncumbentSolver:
        def __init__(self):
            self.solver = cp_model.CpSolver()

        @property
        def parameters(self):
            return self.solver.parameters

        def Solve(self, model):
            status = self.solver.Solve(model)
            return cp_model.FEASIBLE if status == cp_model.OPTIMAL else status

        def __getattr__(self, name):
            return getattr(self.solver, name)

    monkeypatch.setattr(
        optimization_service,
        "solve_cp_sat",
        lambda p, c: solve_cp_sat(p, c, solver_factory=IncumbentSolver),
    )
    response = optimization_service.create_optimization_response(req)
    assert response.result_status == "PROPOSAL"
    assert response.solver_status == "FEASIBLE"
    assert not response.lexicographic_optimality_established
    assert response.validation.status == "VALID"


def test_invalid_solver_output_is_rejected(monkeypatch):
    req = _service_request()
    problem = _normalized_problem()

    @contextmanager
    def snapshot():
        yield object()

    monkeypatch.setattr(optimization_service, "read_only_repeatable_read_session", snapshot)
    monkeypatch.setattr(optimization_service, "build_validated_optimization_problem", lambda *_: problem)
    good = solve_cp_sat(problem, SolveConfig(max_time_seconds=1))
    invalid = good.__class__(**{**good.__dict__, "result_status": "MODEL_UNSUPPORTED"})
    monkeypatch.setattr(optimization_service, "solve_cp_sat", lambda *_: invalid)
    with pytest.raises(optimization_service.InvalidOptimizationResult):
        optimization_service.create_optimization_response(req)


def test_database_snapshot_failure_maps_to_503_and_releases_admission(optimization_snapshot, monkeypatch):
    headers = headers_for(optimization_snapshot, "PORT_OPERATOR")
    monkeypatch.setattr(optimization_route, "create_optimization_response", lambda *_: (_ for _ in ()).throw(SQLAlchemyError("private db detail")))
    response = request("POST", API_PATH, headers=headers, json=payload([1]))
    assert response.status_code == 503
    assert response.json()["code"] == "OPTIMIZATION_SNAPSHOT_UNAVAILABLE"
    assert "private db detail" not in response.text
    assert not optimization_route._optimization_admission_lock.locked()


def test_snapshot_session_is_read_only_repeatable_read_and_closes(override_db):
    # The API fixture uses a transactional override; this checks the production
    # snapshot-session factory against PostgreSQL itself.
    with read_only_repeatable_read_session() as session:
        connection = session.connection()
        isolation = session.scalar(text("SHOW transaction_isolation"))
        read_only = session.scalar(text("SHOW transaction_read_only"))
        first_xid = session.scalar(text("SELECT txid_current()"))
        second_xid = session.scalar(text("SELECT txid_current()"))
        assert isolation == "repeatable read"
        assert read_only == "on"
        assert first_xid == second_xid
    assert connection.closed


def test_snapshot_transaction_closes_before_solver_and_one_session_feeds_adapter(monkeypatch):
    problem = _normalized_problem()
    lifecycle = {"closed": False, "adapter_session": None, "reads": []}
    fake_session = object()

    @contextmanager
    def snapshot():
        try:
            yield fake_session
        finally:
            lifecycle["closed"] = True

    def build(db, _request):
        lifecycle["adapter_session"] = db
        lifecycle["reads"].extend([id(db), id(db), id(db)])
        assert not lifecycle["closed"]
        return problem

    def solve(snapshot_problem, config):
        assert lifecycle["closed"]
        assert lifecycle["adapter_session"] is fake_session
        assert len(set(lifecycle["reads"])) == 1
        return solve_cp_sat(snapshot_problem, config)

    monkeypatch.setattr(optimization_service, "read_only_repeatable_read_session", snapshot)
    monkeypatch.setattr(optimization_service, "build_validated_optimization_problem", build)
    monkeypatch.setattr(optimization_service, "solve_cp_sat", solve)
    result = optimization_service.create_optimization_response(_service_request())
    assert result.validation.status == "VALID"


def test_concurrent_admission_is_rejected_and_lock_releases_after_errors(monkeypatch):
    actor = User(id=1, name="Operator", email="operator@example.test", password_hash="x", role="PORT_OPERATOR", active=True)
    req = _service_request()
    entered = ThreadEvent()
    release = ThreadEvent()
    outcome = []
    monkeypatch.setattr(optimization_route, "_optimization_admission_lock", __import__("threading").Lock())

    def blocked(_payload):
        entered.set()
        assert release.wait(timeout=2)
        raise RuntimeError("test failure")

    monkeypatch.setattr(optimization_route, "create_optimization_response", blocked)

    def first_request():
        try:
            optimization_route.request_optimization_proposal(req, Response(), actor)
        except Exception as exc:
            outcome.append(exc)

    thread = Thread(target=first_request)
    thread.start()
    assert entered.wait(timeout=2)
    with pytest.raises(Exception) as busy:
        optimization_route.request_optimization_proposal(req, Response(), actor)
    assert getattr(busy.value, "status_code", None) == 429
    assert busy.value.headers["Retry-After"] == "1"
    release.set()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert outcome and getattr(outcome[0], "status_code", None) == 500
    assert not optimization_route._optimization_admission_lock.locked()


def test_solver_exception_is_not_returned_as_a_successful_api_result(optimization_snapshot, monkeypatch):
    headers = headers_for(optimization_snapshot, "PORT_OPERATOR")
    monkeypatch.setattr(optimization_route, "create_optimization_response", lambda *_: (_ for _ in ()).throw(RuntimeError("private solver detail")))
    response = request("POST", API_PATH, headers=headers, json=payload([1]))
    assert response.status_code == 500
    assert response.json()["code"] == "OPTIMIZATION_FAILED"
    assert "private solver detail" not in response.text


def test_real_postgres_snapshot_is_repeatable_across_concurrent_job_change(
    committed_optimization_candidate, monkeypatch
):
    candidate = committed_optimization_candidate
    original_assess = optimization_snapshot_module.assess_scheduling_eligibility
    original_build = optimization_service.build_validated_optimization_problem
    observed = {}

    def assess_then_commit_change(db, eligibility_request):
        result = original_assess(db, eligibility_request)
        observed["connection"] = db.connection()
        observed["txid"] = db.scalar(select(func.txid_current()))
        with Session(get_engine()) as concurrent_writer:
            concurrent_writer.execute(
                update(Job)
                .where(Job.id == candidate["job_id"])
                .values(ready_at=eligibility_request.ends_at + timedelta(minutes=5))
            )
            concurrent_writer.commit()
        observed["new_ready_at"] = eligibility_request.ends_at + timedelta(minutes=5)
        assert db.scalar(select(func.txid_current())) == observed["txid"]
        return result

    def build_and_check_same_transaction(db, eligibility_request):
        result = original_build(db, eligibility_request)
        observed["extracted_ready_at"] = result.jobs[0].earliest_start
        assert db.scalar(select(func.txid_current())) == observed["txid"]
        return result

    original_solver = optimization_service.solve_cp_sat

    def solve_after_snapshot_closed(problem, config):
        assert observed["connection"].closed
        assert problem.jobs[0].earliest_start == candidate["ready_at"]
        return original_solver(problem, config)

    monkeypatch.setattr(optimization_snapshot_module, "assess_scheduling_eligibility", assess_then_commit_change)
    monkeypatch.setattr(optimization_service, "build_validated_optimization_problem", build_and_check_same_transaction)
    monkeypatch.setattr(optimization_service, "solve_cp_sat", solve_after_snapshot_closed)

    request_model = OptimizationApiRequest.model_validate(payload([candidate["job_id"]]))
    response = optimization_service.create_optimization_response(request_model)

    assert observed["extracted_ready_at"] == candidate["ready_at"]
    assert observed["new_ready_at"] > request_model.horizon.ends_at
    assert response.assignments
    with Session(get_engine()) as verify:
        committed_ready_at = verify.scalar(select(Job.ready_at).where(Job.id == candidate["job_id"]))
    assert committed_ready_at == observed["new_ready_at"]


def test_real_postgres_snapshot_is_read_only_and_connection_closes_after_write_failure(
    committed_optimization_candidate,
):
    candidate = committed_optimization_candidate
    connection = None
    with pytest.raises(DBAPIError):
        with read_only_repeatable_read_session() as session:
            connection = session.connection()
            assert session.scalar(text("SHOW transaction_isolation")) == "repeatable read"
            assert session.scalar(text("SHOW transaction_read_only")) == "on"
            session.execute(
                update(Resource).where(Resource.id == candidate["resource_id"]).values(status="FAULT")
            )
    assert connection is not None and connection.closed
    with Session(get_engine()) as verify:
        status = verify.scalar(select(Resource.status).where(Resource.id == candidate["resource_id"]))
    assert status == "AVAILABLE"


@pytest.mark.parametrize("failure", [RuntimeError("snapshot failure"), asyncio.CancelledError()])
def test_real_postgres_snapshot_connection_closes_after_exception_or_cancellation(failure):
    connection = None
    with pytest.raises(type(failure)):
        with read_only_repeatable_read_session() as session:
            connection = session.connection()
            assert session.scalar(text("SELECT 1")) == 1
            raise failure
    assert connection is not None and connection.closed


def test_real_postgres_failure_maps_to_503_and_releases_admission(
    committed_optimization_candidate, monkeypatch
):
    candidate = committed_optimization_candidate

    def fail_with_database_error(db, _request):
        db.execute(text("SELECT * FROM portsync_table_that_does_not_exist"))

    monkeypatch.setattr(optimization_snapshot_module, "assess_scheduling_eligibility", fail_with_database_error)
    response = request(
        "POST", API_PATH, headers=candidate["headers"],
        json=payload([candidate["job_id"]]),
    )
    assert response.status_code == 503
    assert response.json() == {
        "code": "OPTIMIZATION_SNAPSHOT_UNAVAILABLE",
        "message": "The authoritative scheduling snapshot is unavailable",
        "details": {},
    }
    assert not optimization_route._optimization_admission_lock.locked()


def test_unavailable_postgres_maps_to_503_without_leaking_connection_details(
    committed_optimization_candidate, monkeypatch
):
    candidate = committed_optimization_candidate
    unavailable_engine = create_engine(
        "postgresql+psycopg://portsync:dummy@127.0.0.1:1/portsync_unavailable",
        connect_args={"connect_timeout": 1},
    )
    monkeypatch.setattr(api_dependencies, "get_engine", lambda: unavailable_engine)
    try:
        response = request(
            "POST", API_PATH, headers=candidate["headers"],
            json=payload([candidate["job_id"]]),
        )
    finally:
        unavailable_engine.dispose()
    assert response.status_code == 503
    assert response.json() == {
        "code": "OPTIMIZATION_SNAPSHOT_UNAVAILABLE",
        "message": "The authoritative scheduling snapshot is unavailable",
        "details": {},
    }
    assert "127.0.0.1" not in response.text
    assert not optimization_route._optimization_admission_lock.locked()


def test_real_postgres_request_admission_and_total_vs_solver_timing(
    committed_optimization_candidate, monkeypatch
):
    candidate = committed_optimization_candidate
    entered = ThreadEvent()
    release = ThreadEvent()
    responses = []
    original_solver = optimization_service.solve_cp_sat

    def wait_inside_solver(problem, config):
        entered.set()
        assert release.wait(timeout=5)
        return original_solver(problem, config)

    monkeypatch.setattr(optimization_service, "solve_cp_sat", wait_inside_solver)

    def first_request():
        responses.append(request(
            "POST", API_PATH, headers=candidate["headers"],
            json=payload([candidate["job_id"]]),
        ))

    thread = Thread(target=first_request)
    thread.start()
    assert entered.wait(timeout=5)
    rejected = request(
        "POST", API_PATH, headers=candidate["headers"],
        json=payload([candidate["job_id"]]),
    )
    assert rejected.status_code == 429
    assert rejected.headers["retry-after"] == "1"
    assert rejected.json() == {
        "code": "OPTIMIZATION_BUSY",
        "message": "An optimization request is already running in this API process",
        "details": {},
    }
    with Session(get_engine()) as snapshot:
        job_state_before = snapshot.scalar(select(Job.status).where(Job.id == candidate["job_id"]))
        resource_state_before = snapshot.scalar(select(Resource.status).where(Resource.id == candidate["resource_id"]))
        reservation_count_before = snapshot.scalar(select(func.count(Reservation.id)))
    release.set()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert len(responses) == 1 and responses[0].status_code == 200
    body = responses[0].json()
    assert body["solver_status"] == "OPTIMAL"
    assert body["solver_metadata"]["configured_limit_ms"] <= 5000
    assert body["solver_metadata"]["request_elapsed_ms"] >= body["solver_metadata"]["solver_elapsed_ms"]
    with Session(get_engine()) as snapshot:
        assert snapshot.scalar(select(Job.status).where(Job.id == candidate["job_id"])) == job_state_before
        assert snapshot.scalar(select(Resource.status).where(Resource.id == candidate["resource_id"])) == resource_state_before
        assert snapshot.scalar(select(func.count(Reservation.id))) == reservation_count_before
    assert not optimization_route._optimization_admission_lock.locked()


def test_admission_slot_releases_after_solver_exception_and_cancellation(
    committed_optimization_candidate, monkeypatch
):
    candidate = committed_optimization_candidate
    monkeypatch.setattr(
        optimization_service, "solve_cp_sat",
        lambda *_args: (_ for _ in ()).throw(RuntimeError("solver failed")),
    )
    failed = request(
        "POST", API_PATH, headers=candidate["headers"],
        json=payload([candidate["job_id"]]),
    )
    assert failed.status_code == 500
    assert failed.json()["code"] == "OPTIMIZATION_FAILED"
    assert not optimization_route._optimization_admission_lock.locked()

    monkeypatch.setattr(
        optimization_route, "create_optimization_response",
        lambda *_args: (_ for _ in ()).throw(asyncio.CancelledError()),
    )
    request_model = OptimizationApiRequest.model_validate(payload([candidate["job_id"]]))
    with pytest.raises(asyncio.CancelledError):
        optimization_route.request_optimization_proposal(
            request_model, Response(),
            User(id=candidate["actor_id"], name="Operator", email="operator@example.test",
                 password_hash="unused", role="PORT_OPERATOR", active=True),
        )
    assert not optimization_route._optimization_admission_lock.locked()


def test_real_endpoint_no_eligible_jobs_is_a_documented_short_circuit(
    committed_optimization_candidate, monkeypatch
):
    candidate = committed_optimization_candidate
    monkeypatch.setattr(
        optimization_service, "solve_cp_sat",
        lambda *_args: pytest.fail("CP-SAT must not run when there are no eligible jobs"),
    )
    response = request(
        "POST", API_PATH, headers=candidate["headers"], json=payload([2_147_483_000])
    )
    assert response.status_code == 200
    body = response.json()
    assert body["outcome"] == "NO_ELIGIBLE_JOBS"
    assert body["solver_status"] == "NOT_RUN"
    assert body["execution_feasibility"] == "NOT_EVALUATED"


@pytest.mark.parametrize("solver_outcome", ["FEASIBLE", "UNKNOWN"])
def test_real_endpoint_preserves_feasible_and_unknown_solver_statuses(
    committed_optimization_candidate, monkeypatch, solver_outcome
):
    candidate = committed_optimization_candidate

    if solver_outcome == "FEASIBLE":
        class IncumbentSolver:
            def __init__(self):
                self.solver = cp_model.CpSolver()

            @property
            def parameters(self):
                return self.solver.parameters

            def Solve(self, model):
                status = self.solver.Solve(model)
                return cp_model.FEASIBLE if status == cp_model.OPTIMAL else status

            def __getattr__(self, name):
                return getattr(self.solver, name)

        solver = lambda problem, config: solve_cp_sat(problem, config, solver_factory=IncumbentSolver)
    else:
        class UnknownSolver:
            def __init__(self):
                self.parameters = SimpleNamespace()

            def Solve(self, _model):
                return cp_model.UNKNOWN

            def BestObjectiveBound(self):
                return 0

        solver = lambda problem, config: solve_cp_sat(problem, config, solver_factory=UnknownSolver)

    monkeypatch.setattr(optimization_service, "solve_cp_sat", solver)
    response = request(
        "POST", API_PATH, headers=candidate["headers"],
        json=payload([candidate["job_id"]]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["solver_status"] == solver_outcome
    if solver_outcome == "FEASIBLE":
        assert body["result_status"] == "PROPOSAL"
        assert body["assignments"]
    else:
        assert body["result_status"] == "NO_SOLUTION"
        assert body["assignments"] == []


def test_real_endpoint_rejects_invalid_solver_proposal_with_500(
    committed_optimization_candidate, monkeypatch
):
    candidate = committed_optimization_candidate

    def invalid_solver_result(problem, config):
        result = solve_cp_sat(problem, config)
        return replace(result, result_status="MODEL_UNSUPPORTED")

    monkeypatch.setattr(optimization_service, "solve_cp_sat", invalid_solver_result)
    response = request(
        "POST", API_PATH, headers=candidate["headers"],
        json=payload([candidate["job_id"]]),
    )
    assert response.status_code == 500
    assert response.json()["code"] == "SOLVER_OUTPUT_INVALID"
    assert not optimization_route._optimization_admission_lock.locked()


def test_separate_backend_processes_have_independent_admission_locks():
    context = get_context("fork")
    barrier = context.Barrier(3)
    queue = context.Queue()
    processes = [
        context.Process(target=_child_process_acquire_local_lock, args=(barrier, queue))
        for _ in range(2)
    ]
    for process in processes:
        process.start()
    acquired = [queue.get(timeout=5), queue.get(timeout=5)]
    assert acquired == [True, True]
    barrier.wait(timeout=5)
    for process in processes:
        process.join(timeout=5)
        assert process.exitcode == 0

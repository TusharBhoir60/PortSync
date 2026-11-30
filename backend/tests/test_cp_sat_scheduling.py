from datetime import datetime, timedelta, timezone
from decimal import Decimal
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from ortools.sat.python import cp_model
from psycopg.types.range import Range
from sqlalchemy import func, select

from app.models import (
    Capability,
    Container,
    DurationProfile,
    Job,
    JobResourceRequirement,
    Reservation,
    Resource,
    ResourceAvailabilityWindow,
    ResourceCapability,
    User,
)
from app.scheduling.cp_sat import (
    ActiveReservation,
    ApprovedSoftDeadlinePolicy,
    ExcludedJob,
    JobAssignment,
    ObjectiveConfiguration,
    OptimizationProblem,
    ResourceOption,
    SchedulableJob,
    SolveConfig,
    TimeInterval,
    UnassignedJob,
    datetime_to_tick_ceil,
    datetime_to_tick_floor,
    solve_cp_sat,
    validate_solution,
)
from app.scheduling.optimization_snapshot import build_validated_optimization_problem, duration_profile_to_seconds
from app.schemas.scheduling_data import EligibilityRequest

UTC = timezone.utc
START = datetime(2035, 1, 1, tzinfo=UTC)
HORIZON = TimeInterval(START, START + timedelta(minutes=10))
CONFIG = SolveConfig(max_time_seconds=2.0)


def job(
    job_id: int,
    *,
    resource_ids=("C1",),
    starts_at=START,
    duration_seconds=30,
    deadline_at=None,
    role_count=1,
    window=None,
):
    interval = window or HORIZON
    return SchedulableJob(
        job_id=job_id,
        earliest_start=starts_at,
        deadline_at=deadline_at or START + timedelta(minutes=5),
        duration_seconds=duration_seconds,
        duration_profile_id=100 + job_id,
        duration_profile_version=1,
        duration_profile_approval_status="APPROVED",
        duration_profile_provenance="APPROVED_STUDY",
        required_capability_id=500 + job_id,
        required_role_count=role_count,
        resource_options=tuple(
            ResourceOption(resource_id, 500 + job_id, (interval,)) for resource_id in resource_ids
        ),
    )


def problem(*jobs, reservations=(), excluded=(), policy=None, idle_objective=False):
    return OptimizationProblem(
        data_snapshot_at=START,
        horizon=HORIZON,
        jobs=tuple(jobs),
        active_reservations=tuple(reservations),
        excluded_jobs=tuple(excluded),
        objective_config=ObjectiveConfiguration(
            soft_deadline_policy=policy,
            minimize_resource_idle_time=idle_objective,
        ),
    )


def test_one_job_uses_one_capability_eligible_resource_and_profile():
    result = solve_cp_sat(problem(job(1, resource_ids=("C2",))), CONFIG)

    assert result.solver_status == "OPTIMAL"
    assert result.execution_feasibility == "NOT_EVALUATED"
    assert len(result.assignments) == 1
    assignment = result.assignments[0]
    assert (assignment.job_id, assignment.resource_id) == (1, "C2")
    assert assignment.ends_at - assignment.starts_at == timedelta(seconds=30)
    assert assignment.duration_profile_id == 101
    assert result.validation.valid
    assert result.validation.status == "VALID"
    assert result.objective_value == result.objective_metrics["objective_bound"]
    assert result.metadata.elapsed_ms >= 0
    assert result.metadata.configured_limit_ms == 2000


def test_multiple_jobs_on_one_resource_do_not_overlap():
    result = solve_cp_sat(problem(job(1), job(2)), CONFIG)

    assert result.solver_status == "OPTIMAL"
    assert len(result.assignments) == 2
    first, second = sorted(result.assignments, key=lambda item: item.starts_at)
    assert first.ends_at <= second.starts_at


def test_only_resources_passed_by_m43_validation_can_be_selected():
    result = solve_cp_sat(problem(job(1, resource_ids=("TRUCK-04",))), CONFIG)

    assert [item.resource_id for item in result.assignments] == ["TRUCK-04"]


def test_active_reservation_is_a_fixed_no_overlap_interval():
    reservation = ActiveReservation(
        resource_id="C1",
        interval=TimeInterval(START, START + timedelta(seconds=45)),
        reservation_id=7,
    )
    result = solve_cp_sat(problem(job(1, duration_seconds=30), reservations=(reservation,)), CONFIG)

    assert result.solver_status == "OPTIMAL"
    assert result.assignments[0].starts_at >= reservation.interval.ends_at


def test_missing_approved_duration_is_preserved_as_m43_exclusion():
    excluded = ExcludedJob(1, ("APPROVED_DURATION_PROFILE_MISSING",), "INELIGIBLE")
    result = solve_cp_sat(problem(excluded=(excluded,)), CONFIG)

    assert result.solver_status == "OPTIMAL"
    assert result.assignments == ()
    assert result.excluded_jobs == (excluded,)


def test_job_starting_outside_horizon_is_excluded():
    result = solve_cp_sat(
        problem(job(1, starts_at=HORIZON.ends_at + timedelta(seconds=1))), CONFIG
    )

    assert result.assignments == ()
    assert result.excluded_jobs[0].reasons == ("JOB_START_OUTSIDE_HORIZON",)


def test_multi_role_job_is_excluded_without_partial_assignment():
    result = solve_cp_sat(problem(job(1, role_count=2)), CONFIG)

    assert result.assignments == ()
    assert result.excluded_jobs[0].reasons == ("MULTI_RESOURCE_ROLE_UNSUPPORTED",)


def test_capacity_conflict_returns_explicit_unassigned_job():
    short_window = TimeInterval(START, START + timedelta(seconds=30))
    result = solve_cp_sat(
        problem(job(1, duration_seconds=30, window=short_window),
                job(2, duration_seconds=30, window=short_window)),
        CONFIG,
    )

    assert result.solver_status == "OPTIMAL"
    assert len(result.assignments) == 1
    assert len(result.unassigned_jobs) == 1
    assert result.unassigned_jobs[0].reason == "RESOURCE_TIME_CONFLICT_OR_CAPACITY"


def test_soft_deadline_tardiness_is_opt_in_and_secondary_to_assignment_count():
    late_deadline = START - timedelta(minutes=1)
    future_deadline = START + timedelta(minutes=2)
    jobs = (
        job(1, duration_seconds=30, deadline_at=late_deadline,
            window=TimeInterval(START, START + timedelta(seconds=30))),
        job(2, duration_seconds=30, deadline_at=future_deadline,
            window=TimeInterval(START, START + timedelta(seconds=30))),
    )
    without_policy = solve_cp_sat(problem(*jobs), CONFIG)
    with_policy = solve_cp_sat(
        problem(*jobs, policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS_SECONDS", "TEST-APPROVAL")),
        CONFIG,
    )

    assert len(without_policy.assignments) == len(with_policy.assignments) == 1
    assert with_policy.assignments[0].job_id == 2
    assert with_policy.objective_metrics["deadline_objective_policy"] == "SOFT_TARDINESS_SECONDS"
    assert with_policy.objective_metrics["unassigned_count"] == 1
    assert with_policy.objective_stages[0].solver_status == "OPTIMAL"
    assert with_policy.objective_stages[1].solver_status == "OPTIMAL"
    assert with_policy.objective_stages[1].objective_value == with_policy.objective_metrics[
        "total_tardiness_seconds"
    ]
    assert with_policy.lexicographic_optimality_established


def test_deadline_is_not_a_hard_constraint_without_opt_in_policy():
    overdue = job(1, deadline_at=START - timedelta(minutes=1))
    result = solve_cp_sat(problem(overdue), CONFIG)

    assert result.solver_status == "OPTIMAL"
    assert [item.job_id for item in result.assignments] == [1]
    assert result.objective_metrics["deadline_objective_policy"] is None
    assert result.objective_stages[1].skipped_reason == "OBJECTIVE_DISABLED"
    assert result.lexicographic_optimality_established


def test_deterministic_repeated_runs_use_same_assignment_and_times():
    source = problem(job(1, resource_ids=("C1", "C2")), job(2, resource_ids=("C1", "C2")))

    first = solve_cp_sat(source, CONFIG)
    second = solve_cp_sat(source, CONFIG)

    assert [(x.job_id, x.resource_id, x.starts_at, x.ends_at) for x in first.assignments] == [
        (x.job_id, x.resource_id, x.starts_at, x.ends_at) for x in second.assignments
    ]
    assert first.metadata.num_search_workers == 1
    assert first.metadata.random_seed == 0
    assert second.metadata.num_search_workers == 1
    assert first.metadata.input_provenance == "OPERATIONAL_SNAPSHOT"
    assert first.metadata.snapshot_preparation_ms is None
    assert first.metadata.solver_elapsed_ms >= 0
    assert first.metadata.model_build_elapsed_ms >= 0
    assert first.metadata.validation_elapsed_ms >= 0


def test_empty_input_is_a_valid_optimal_empty_proposal():
    result = solve_cp_sat(problem(), CONFIG)

    assert result.solver_status == "OPTIMAL"
    assert result.assignments == ()
    assert result.unassigned_jobs == ()


def test_invalid_duplicate_job_input_returns_model_invalid():
    duplicate = job(1)
    result = solve_cp_sat(problem(duplicate, duplicate), CONFIG)

    assert result.solver_status == "MODEL_INVALID"
    assert result.result_status == "MODEL_UNSUPPORTED"
    assert result.assignments == ()


def test_invalid_objective_configuration_fails_safely():
    invalid = replace(problem(job(1)), objective_config=None)

    result = solve_cp_sat(invalid, CONFIG)

    assert result.solver_status == "MODEL_INVALID"
    assert result.result_status == "MODEL_UNSUPPORTED"
    assert result.objective_stages == ()


@pytest.mark.parametrize(
    "config",
    [
        SolveConfig(max_time_seconds=0),
        SolveConfig(max_time_seconds=301),
        SolveConfig(max_time_seconds=1, max_jobs=101),
        SolveConfig(max_time_seconds=1, random_seed=-1),
        SolveConfig(max_time_seconds=1, random_seed=2**31),
        SolveConfig(max_time_seconds=1, num_search_workers=0),
        SolveConfig(max_time_seconds=1, num_search_workers=9),
        SolveConfig(max_time_seconds=1, num_search_workers=True),
    ],
)
def test_unreasonable_solver_configuration_is_rejected(config):
    result = solve_cp_sat(problem(job(1)), config)

    assert result.solver_status == "MODEL_INVALID"
    assert result.result_status == "MODEL_UNSUPPORTED"
    assert result.assignments == ()


def test_model_complexity_safety_bounds_reject_oversized_normalized_inputs():
    source = problem(job(1))
    many_resources = replace(
        source.jobs[0],
        resource_options=tuple(
            ResourceOption(f"R-{index}", source.jobs[0].required_capability_id, (HORIZON,))
            for index in range(33)
        ),
    )
    many_windows = replace(
        source.jobs[0],
        resource_options=(ResourceOption(
            "C1", source.jobs[0].required_capability_id, (HORIZON,) * 4097
        ),),
    )

    resource_result = solve_cp_sat(replace(source, jobs=(many_resources,)), CONFIG)
    window_result = solve_cp_sat(replace(source, jobs=(many_windows,)), CONFIG)

    assert resource_result.solver_status == "MODEL_INVALID"
    assert window_result.solver_status == "MODEL_INVALID"


def test_non_integer_duration_is_rejected_before_cp_model_construction():
    invalid_job = job(1, duration_seconds=1.5)
    result = solve_cp_sat(problem(invalid_job), CONFIG)

    assert result.solver_status == "MODEL_INVALID"
    assert "positive integer number of seconds" in result.unresolved_constraints[0]


def test_unapproved_or_synthetic_duration_input_is_rejected():
    draft = replace(job(1), duration_profile_approval_status="DRAFT")
    synthetic = replace(job(2), duration_profile_provenance="SYNTHETIC")

    draft_result = solve_cp_sat(problem(draft), CONFIG)
    synthetic_result = solve_cp_sat(problem(synthetic), CONFIG)

    assert draft_result.solver_status == "MODEL_INVALID"
    assert synthetic_result.solver_status == "MODEL_INVALID"


def test_solver_timeout_is_reported_without_claiming_a_solution():
    class TimeoutSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()

        def Solve(self, _model):
            assert 0 < self.parameters.max_time_in_seconds <= 0.001
            assert self.parameters.num_search_workers == 1
            assert self.parameters.random_seed == 0
            return cp_model.UNKNOWN

    result = solve_cp_sat(problem(job(1)), SolveConfig(max_time_seconds=0.001),
                          solver_factory=TimeoutSolver)

    assert result.solver_status == "UNKNOWN"
    assert result.result_status == "NO_SOLUTION"
    assert result.assignments == ()


def test_infeasible_solver_status_is_preserved():
    class InfeasibleSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()

        def Solve(self, _model):
            return cp_model.INFEASIBLE

    result = solve_cp_sat(problem(job(1)), CONFIG, solver_factory=InfeasibleSolver)

    assert result.solver_status == "INFEASIBLE"
    assert result.result_status == "NO_SOLUTION"
    assert result.assignments == ()


def test_feasible_nonoptimal_incumbent_is_returned_as_proposal():
    class FeasibleSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()
            self.delegate = cp_model.CpSolver()

        def Solve(self, model):
            self.delegate.parameters.max_time_in_seconds = 2.0
            self.delegate.parameters.num_search_workers = 1
            self.delegate.parameters.random_seed = 0
            self.delegate.Solve(model)
            return cp_model.FEASIBLE

        def BooleanValue(self, variable):
            return self.delegate.BooleanValue(variable)

        def Value(self, variable):
            return self.delegate.Value(variable)

        def ObjectiveValue(self):
            return self.delegate.ObjectiveValue()

        def BestObjectiveBound(self):
            return self.delegate.BestObjectiveBound()

    result = solve_cp_sat(problem(job(1)), CONFIG, solver_factory=FeasibleSolver)

    assert result.solver_status == "FEASIBLE"
    assert result.result_status == "PROPOSAL"
    assert len(result.assignments) == 1
    assert result.execution_feasibility == "NOT_EVALUATED"
    assert result.objective_value == result.objective_metrics["objective_bound"]
    assert result.objective_stages[0].solver_status == "FEASIBLE"
    assert result.objective_stages[0].best_bound <= result.objective_stages[0].objective_value
    assert result.objective_metrics["objective_bound"] == result.objective_stages[0].best_bound
    assert result.objective_stages[1].skipped_reason == "OBJECTIVE_DISABLED"
    assert not result.lexicographic_optimality_established


def test_snapshot_adapter_runs_m43_eligibility_before_building_solver_input(db_session):
    actor = User(
        name="CP-SAT test operator",
        email=f"cp-sat-{uuid4().hex}@example.test",
        password_hash="test-only-hash",
        role="ADMIN",
        active=True,
    )
    resource = Resource(id=f"CP-{uuid4().hex[:10]}", type="CRANE", status="AVAILABLE")
    unlinked_resource = Resource(id=f"CP-{uuid4().hex[:10]}", type="TRUCK", status="AVAILABLE")
    capability = Capability(code=f"CP_{uuid4().hex[:8].upper()}", description="test only", created_by=1)
    db_session.add_all([actor, resource, unlinked_resource])
    db_session.flush()
    capability.created_by = actor.id
    db_session.add(capability)
    db_session.flush()
    now = datetime.now(UTC)
    horizon_start = now + timedelta(seconds=5)
    horizon_end = horizon_start + timedelta(minutes=5)
    period = Range(now - timedelta(minutes=1), horizon_end + timedelta(minutes=1), bounds="[)")
    container = Container(
        id=f"CP-C-{uuid4().hex[:8]}", type="TEST", size_ft=20, weight_kg=1,
        status="WAITING", clearance="CLEARED",
    )
    missing_data_container = Container(
        id=f"CP-C-{uuid4().hex[:8]}", type="TEST", size_ft=20, weight_kg=1,
        status="WAITING", clearance="CLEARED",
    )
    db_session.add_all([container, missing_data_container])
    db_session.flush()
    valid_job = Job(
        container_id=container.id, origin="TEST", destination="TEST",
        release_at=now, ready_at=now, deadline_at=horizon_end + timedelta(minutes=1), status="PENDING",
    )
    missing_data_job = Job(
        container_id=missing_data_container.id, origin="TEST", destination="TEST",
        release_at=now, ready_at=now, deadline_at=horizon_end + timedelta(minutes=1), status="PENDING",
    )
    db_session.add_all([valid_job, missing_data_job])
    db_session.flush()
    db_session.add_all([
        JobResourceRequirement(
            job_id=valid_job.id, role_code="PRIMARY", operation_code="MOVE",
            capability_id=capability.id, created_by=actor.id,
        ),
        ResourceCapability(
            resource_id=resource.id, capability_id=capability.id, effective_period=period,
            source="test fixture", status="ACTIVE", created_by=actor.id,
        ),
        ResourceAvailabilityWindow(
            resource_id=resource.id, period=period, kind="AVAILABLE", source="test fixture",
            status="ACTIVE", created_by=actor.id,
        ),
        DurationProfile(
            operation_code="MOVE", role_code="PRIMARY", capability_id=capability.id,
            version=1, duration_value=30, duration_unit="SECOND", effective_period=period,
            provenance_type="APPROVED_STUDY", source="test fixture", approval_status="APPROVED",
            created_by=actor.id, approved_by=actor.id, approved_at=now,
        ),
    ])
    db_session.flush()

    normalized = build_validated_optimization_problem(
        db_session,
        EligibilityRequest(job_ids=[valid_job.id, missing_data_job.id], starts_at=horizon_start, ends_at=horizon_end),
    )
    result = solve_cp_sat(normalized, CONFIG)

    assert normalized.snapshot_preparation_ms is not None
    assert normalized.snapshot_preparation_ms >= 0
    assert result.metadata.snapshot_preparation_ms == normalized.snapshot_preparation_ms
    assert [item.job_id for item in normalized.jobs] == [valid_job.id]
    assert normalized.jobs[0].resource_options[0].resource_id == resource.id
    assert all(option.resource_id != unlinked_resource.id for option in normalized.jobs[0].resource_options)
    assert normalized.excluded_jobs[0].job_id == missing_data_job.id
    assert "RESOURCE_REQUIREMENT_MISSING" in normalized.excluded_jobs[0].reasons
    assert [item.job_id for item in result.assignments] == [valid_job.id]
    assert db_session.get(Job, valid_job.id).status == "PENDING"
    assert db_session.get(Resource, resource.id).status == "AVAILABLE"
    assert db_session.scalar(select(func.count(Reservation.id)).where(
        Reservation.job_id.in_([valid_job.id, missing_data_job.id])
    )) == 0


def test_validator_detects_missing_duplicate_and_assigned_plus_unassigned_jobs():
    source = problem(job(1))
    valid = solve_cp_sat(source, CONFIG)
    assignment = valid.assignments[0]

    missing = replace(valid, assignments=())
    duplicate = replace(valid, assignments=(assignment, assignment))
    both = replace(valid, unassigned_jobs=(UnassignedJob(1, "bad test result"),))

    assert "ELIGIBLE_JOB_COVERAGE" in {finding.code for finding in validate_solution(source, missing).findings}
    assert "JOB_ASSIGNMENT_COUNT" in {finding.code for finding in validate_solution(source, duplicate).findings}
    assert "JOB_ASSIGNED_AND_UNASSIGNED" in {finding.code for finding in validate_solution(source, both).findings}


def test_validator_rejects_capability_mismatch_duration_and_out_of_horizon_intervals():
    source = problem(job(1))
    valid = solve_cp_sat(source, CONFIG)
    assignment = valid.assignments[0]
    wrong_duration = replace(assignment, ends_at=assignment.ends_at + timedelta(seconds=1))
    outside_horizon = replace(
        assignment,
        starts_at=HORIZON.ends_at,
        ends_at=HORIZON.ends_at + timedelta(seconds=30),
    )
    wrong_resource = replace(assignment, resource_id="UNLINKED")
    mismatch_codes = {
        finding.code for finding in validate_solution(
            source, replace(valid, assignments=(wrong_duration,))
        ).findings
    }
    horizon_codes = {
        finding.code for finding in validate_solution(
            source, replace(valid, assignments=(outside_horizon,))
        ).findings
    }
    capability_codes = {
        finding.code for finding in validate_solution(
            source, replace(valid, assignments=(wrong_resource,))
        ).findings
    }

    assert "ASSIGNMENT_DURATION_MISMATCH" in mismatch_codes
    assert "ASSIGNMENT_OUTSIDE_HORIZON" in horizon_codes
    assert "RESOURCE_NOT_CAPABILITY_ELIGIBLE" in capability_codes

    mismatched_job = replace(
        source.jobs[0],
        resource_options=(replace(source.jobs[0].resource_options[0], capability_id=999),),
    )
    mismatch_problem = replace(source, jobs=(mismatched_job,))
    cap_report = validate_solution(mismatch_problem, valid)
    assert "RESOURCE_CAPABILITY_MISMATCH" in {finding.code for finding in cap_report.findings}


def test_validator_rejects_multi_role_partial_assignment():
    source = problem(job(1, role_count=2))
    baseline = solve_cp_sat(source, CONFIG)
    forged = replace(
        baseline,
        result_status="PROPOSAL",
        solver_status="FEASIBLE",
        assignments=(
            JobAssignment(1, "C1", START, START + timedelta(seconds=30), 101, 1),
        ),
    )

    codes = {finding.code for finding in validate_solution(source, forged).findings}
    assert "MULTI_ROLE_PARTIAL_ASSIGNMENT" in codes
    assert "INELIGIBLE_JOB_SCHEDULED" in codes


def test_validator_rejects_job_job_and_active_reservation_overlaps():
    source = problem(job(1), job(2))
    valid = solve_cp_sat(source, CONFIG)
    first = valid.assignments[0]
    same_interval_second = replace(valid.assignments[1], starts_at=first.starts_at, ends_at=first.ends_at)
    overlapping = replace(valid, assignments=(first, same_interval_second))
    assert "RESOURCE_JOB_OVERLAP" in {
        finding.code for finding in validate_solution(source, overlapping).findings
    }

    reservation_problem = problem(
        job(1),
        reservations=(ActiveReservation(
            "C1", TimeInterval(START, START + timedelta(seconds=30)), 99
        ),),
    )
    scheduled = solve_cp_sat(reservation_problem, CONFIG)
    forged_assignment = replace(
        scheduled.assignments[0], starts_at=START, ends_at=START + timedelta(seconds=30)
    )
    assert "ACTIVE_RESERVATION_OVERLAP" in {
        finding.code for finding in validate_solution(
            reservation_problem, replace(scheduled, assignments=(forged_assignment,))
        ).findings
    }


def test_validator_allows_half_open_adjacency_with_reservation_and_horizon():
    reservation_end = START + timedelta(seconds=30)
    reservation_problem = problem(
        job(1, starts_at=reservation_end),
        reservations=(ActiveReservation(
            "C1", TimeInterval(START, reservation_end), 5
        ),),
    )
    after_reservation = solve_cp_sat(reservation_problem, CONFIG)
    assert after_reservation.assignments[0].starts_at == reservation_end
    assert after_reservation.validation.valid

    horizon_edge_job = job(
        2,
        starts_at=HORIZON.ends_at - timedelta(seconds=30),
    )
    edge_result = solve_cp_sat(problem(horizon_edge_job), CONFIG)
    assert edge_result.assignments[0].ends_at == HORIZON.ends_at
    assert edge_result.validation.valid


def test_whole_second_conversion_and_conservative_duration_rounding():
    fractional = START + timedelta(seconds=10, microseconds=1)
    assert datetime_to_tick_floor(fractional, START) == 10
    assert datetime_to_tick_ceil(fractional, START) == 11
    assert duration_profile_to_seconds(Decimal("10.001"), "SECOND") == 11
    assert duration_profile_to_seconds(Decimal("1.001"), "MINUTE") == 61
    with pytest.raises(ValueError):
        duration_profile_to_seconds(Decimal("0"), "SECOND")


def test_reservation_rounds_outward_to_avoid_understating_occupancy():
    reservation = ActiveReservation(
        "C1",
        TimeInterval(START + timedelta(microseconds=100_000),
                     START + timedelta(seconds=30, microseconds=100_000)),
        101,
    )
    result = solve_cp_sat(problem(job(1), reservations=(reservation,)), CONFIG)

    assert result.assignments[0].starts_at >= START + timedelta(seconds=31)
    assert result.validation.valid


def test_timezone_normalization_and_dst_fold_preserve_distinct_instants():
    india_start = datetime(2035, 1, 1, 5, 30, tzinfo=ZoneInfo("Asia/Kolkata"))
    india_end = india_start + timedelta(seconds=30)
    normalized = TimeInterval(india_start, india_end)
    assert normalized.starts_at == START
    assert normalized.starts_at.tzinfo == UTC

    eastern = ZoneInfo("America/New_York")
    first_0130 = datetime(2024, 11, 3, 1, 30, tzinfo=eastern, fold=0)
    second_0130 = datetime(2024, 11, 3, 1, 30, tzinfo=eastern, fold=1)
    folded = TimeInterval(first_0130, second_0130 + timedelta(minutes=30))
    assert folded.ends_at > folded.starts_at
    assert folded.starts_at.utcoffset() == timedelta(0)


def test_soft_policy_reference_is_reported_but_never_claimed_authenticated():
    result = solve_cp_sat(
        problem(job(1), policy=ApprovedSoftDeadlinePolicy("POLICY-X", "approval-ref-X")),
        CONFIG,
    )

    assert result.objective_metrics["deadline_policy_approval_reference"] == "approval-ref-X"
    assert result.objective_metrics["deadline_policy_approval_verified"] is False
    assert result.validation.valid


def test_no_compatible_resources_and_all_unassignable_jobs_are_explained():
    no_resource = solve_cp_sat(problem(job(1, resource_ids=())), CONFIG)
    assert no_resource.assignments == ()
    assert no_resource.excluded_jobs[0].reasons == ("NO_FEASIBLE_INTEGER_TICK_WINDOW",)
    assert no_resource.validation.valid

    too_short = TimeInterval(START, START + timedelta(seconds=30))
    result = solve_cp_sat(
        problem(job(1, duration_seconds=31, window=too_short),
                job(2, duration_seconds=31, window=too_short)),
        CONFIG,
    )
    assert result.assignments == ()
    assert {item.job_id for item in result.excluded_jobs} == {1, 2}
    assert result.validation.valid


def test_overlapping_fixed_reservations_report_infeasible():
    reservations = (
        ActiveReservation("C1", TimeInterval(START, START + timedelta(seconds=40)), 1),
        ActiveReservation("C1", TimeInterval(START + timedelta(seconds=20), START + timedelta(seconds=50)), 2),
    )
    result = solve_cp_sat(problem(job(1), reservations=reservations), CONFIG)

    assert result.solver_status == "INFEASIBLE"
    assert result.assignments == ()
    assert result.unassigned_jobs == ()


def test_unassigned_primary_objective_beats_any_tardiness_improvement():
    window = TimeInterval(START, START + timedelta(seconds=60))
    zero_tardiness_single = job(
        1, duration_seconds=60, deadline_at=window.ends_at, window=window
    )
    overdue_pair = (
        job(2, duration_seconds=30, deadline_at=START, window=window),
        job(3, duration_seconds=30, deadline_at=START, window=window),
    )
    result = solve_cp_sat(
        problem(
            zero_tardiness_single,
            *overdue_pair,
            policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS", "test-reference"),
        ),
        CONFIG,
    )

    # Assigning job 1 alone has zero tardiness, but leaves two jobs unassigned.
    # The primary objective must prefer jobs 2 and 3 despite their tardiness.
    assert {item.job_id for item in result.assignments} == {2, 3}
    assert [item.job_id for item in result.unassigned_jobs] == [1]
    assert result.objective_metrics["total_tardiness_seconds"] == 90
    assert result.objective_value == result.objective_metrics["objective_bound"]
    assert result.validation.valid


def test_independent_validator_rejects_mismatched_objective_metrics_and_naive_times():
    source = problem(job(1))
    valid = solve_cp_sat(source, CONFIG)
    wrong_metrics = dict(valid.objective_metrics)
    wrong_metrics["assigned_count"] = 0
    metric_result = replace(valid, objective_metrics=wrong_metrics)
    metric_codes = {finding.code for finding in validate_solution(source, metric_result).findings}
    assert "OBJECTIVE_ASSIGNED_METRIC_MISMATCH" in metric_codes

    assignment = valid.assignments[0]
    naive_assignment = replace(
        assignment,
        starts_at=assignment.starts_at.replace(tzinfo=None),
        ends_at=assignment.ends_at.replace(tzinfo=None),
    )
    timezone_result = replace(valid, assignments=(naive_assignment,))
    timezone_codes = {
        finding.code for finding in validate_solution(source, timezone_result).findings
    }
    assert "ASSIGNMENT_TIMEZONE_INVALID" in timezone_codes

    soft_source = problem(
        job(2, deadline_at=START - timedelta(seconds=1)),
        policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS", "TEST-REF"),
    )
    soft_result = solve_cp_sat(soft_source, CONFIG)
    false_metrics = dict(soft_result.objective_metrics)
    false_metrics["total_tardiness_seconds"] = 0
    false_metrics["tardiness_objective_value"] = 0
    findings = validate_solution(
        soft_source, replace(soft_result, objective_metrics=false_metrics)
    ).findings
    codes = {finding.code for finding in findings}
    assert "OBJECTIVE_TARDINESS_METRIC_MISMATCH" in codes


def test_model_construction_error_returns_model_invalid_without_solution_extraction(monkeypatch):
    import app.scheduling.cp_sat as cp_sat_module

    def fail_model_construction():
        raise RuntimeError("test construction failure")

    monkeypatch.setattr(cp_sat_module.cp_model, "CpModel", fail_model_construction)
    result = solve_cp_sat(problem(job(1)), CONFIG)

    assert result.solver_status == "MODEL_INVALID"
    assert result.result_status == "MODEL_UNSUPPORTED"
    assert result.assignments == ()
    assert not result.validation.valid


def test_unknown_status_never_extracts_solution_variables():
    class UnknownSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()

        def Solve(self, _model):
            return cp_model.UNKNOWN

        def BestObjectiveBound(self):
            return 0

        def BooleanValue(self, _variable):
            raise AssertionError("must not extract variables without an incumbent")

        def Value(self, _variable):
            raise AssertionError("must not extract variables without an incumbent")

    result = solve_cp_sat(problem(job(1)), CONFIG, solver_factory=UnknownSolver)
    assert result.solver_status == "UNKNOWN"
    assert result.assignments == ()


def test_model_invalid_solver_status_never_extracts_solution_variables():
    class InvalidSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()

        def Solve(self, _model):
            return cp_model.MODEL_INVALID

        def BestObjectiveBound(self):
            raise RuntimeError("not available")

        def BooleanValue(self, _variable):
            raise AssertionError("must not extract variables from invalid model")

        def Value(self, _variable):
            raise AssertionError("must not extract variables from invalid model")

    result = solve_cp_sat(problem(job(1)), CONFIG, solver_factory=InvalidSolver)
    assert result.solver_status == "MODEL_INVALID"
    assert result.result_status == "MODEL_UNSUPPORTED"
    assert result.assignments == ()


def test_primary_timeout_skips_lower_priority_tardiness_stage(monkeypatch):
    import app.scheduling.cp_sat as cp_sat_module

    class FeasiblePrimarySolver:
        def __init__(self):
            self.parameters = SimpleNamespace()
            self.delegate = cp_model.CpSolver()

        def Solve(self, model):
            self.delegate.parameters.max_time_in_seconds = self.parameters.max_time_in_seconds
            self.delegate.parameters.num_search_workers = self.parameters.num_search_workers
            self.delegate.parameters.random_seed = self.parameters.random_seed
            self.delegate.Solve(model)
            return cp_model.FEASIBLE

        def BooleanValue(self, variable):
            return self.delegate.BooleanValue(variable)

        def Value(self, variable):
            return self.delegate.Value(variable)

        def ObjectiveValue(self):
            return self.delegate.ObjectiveValue()

        def BestObjectiveBound(self):
            return self.delegate.BestObjectiveBound()

    calls = 0

    def factory():
        nonlocal calls
        calls += 1
        return FeasiblePrimarySolver()

    result = solve_cp_sat(
        problem(job(1), policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS", "TEST-REF")),
        CONFIG,
        solver_factory=factory,
    )

    assert calls == 1
    assert result.solver_status == "FEASIBLE"
    assert result.objective_stages[0].solver_status == "FEASIBLE"
    assert result.objective_stages[1].skipped_reason == "HIGHER_PRIORITY_STAGE_NOT_OPTIMAL"
    assert not result.lexicographic_optimality_established
    assert result.validation.valid


def test_secondary_timeout_preserves_primary_optimum_without_claiming_lexicographic_optimum():
    class UnknownSecondarySolver:
        def __init__(self):
            self.parameters = SimpleNamespace()

        def Solve(self, _model):
            return cp_model.UNKNOWN

        def BestObjectiveBound(self):
            return 0

        def BooleanValue(self, _variable):
            raise AssertionError("no secondary variables may be read without an incumbent")

        def Value(self, _variable):
            raise AssertionError("no secondary variables may be read without an incumbent")

    calls = 0

    def factory():
        nonlocal calls
        calls += 1
        return cp_model.CpSolver() if calls == 1 else UnknownSecondarySolver()

    result = solve_cp_sat(
        problem(job(1), policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS", "TEST-REF")),
        CONFIG,
        solver_factory=factory,
    )

    assert calls == 2
    assert result.solver_status == "FEASIBLE"
    assert result.objective_stages[0].solver_status == "OPTIMAL"
    assert result.objective_stages[1].solver_status == "UNKNOWN"
    assert result.objective_stages[1].objective_value is None
    assert result.assignments == solve_cp_sat(problem(job(1)), CONFIG).assignments
    assert not result.lexicographic_optimality_established
    assert result.validation.valid


def test_resource_idle_objective_is_explicitly_skipped_until_semantics_are_defined():
    result = solve_cp_sat(problem(job(1), idle_objective=True), CONFIG)

    idle_stage = result.objective_stages[2]
    assert idle_stage.requested
    assert idle_stage.solver_status is None
    assert idle_stage.objective_value is None
    assert idle_stage.skipped_reason == "OPERATING_WINDOWS_AND_IDLE_TIME_SEMANTICS_UNDEFINED"
    assert result.objective_metrics["resource_idle_time_value"] is None
    assert not result.lexicographic_optimality_established
    assert result.validation.valid


def test_repeated_soft_deadline_runs_keep_stage_values_and_proposal_deterministic():
    source = problem(
        job(1, resource_ids=("C1", "C2")),
        job(2, resource_ids=("C1", "C2")),
        policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS", "TEST-REF"),
    )
    first = solve_cp_sat(source, CONFIG)
    second = solve_cp_sat(source, CONFIG)

    assert [(item.job_id, item.resource_id, item.starts_at, item.ends_at)
            for item in first.assignments] == [
        (item.job_id, item.resource_id, item.starts_at, item.ends_at)
        for item in second.assignments
    ]
    assert [(stage.stage, stage.solver_status, stage.objective_value, stage.best_bound)
            for stage in first.objective_stages] == [
        (stage.stage, stage.solver_status, stage.objective_value, stage.best_bound)
        for stage in second.objective_stages
    ]
    assert first.lexicographic_optimality_established


def test_explicit_seed_and_worker_configuration_is_applied_to_every_stage():
    observed = []

    class RecordingSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()
            self.delegate = cp_model.CpSolver()

        def Solve(self, model):
            observed.append((self.parameters.random_seed, self.parameters.num_search_workers))
            self.delegate.parameters.max_time_in_seconds = self.parameters.max_time_in_seconds
            self.delegate.parameters.random_seed = self.parameters.random_seed
            self.delegate.parameters.num_search_workers = self.parameters.num_search_workers
            return self.delegate.Solve(model)

        def BooleanValue(self, variable):
            return self.delegate.BooleanValue(variable)

        def Value(self, variable):
            return self.delegate.Value(variable)

        def ObjectiveValue(self):
            return self.delegate.ObjectiveValue()

        def BestObjectiveBound(self):
            return self.delegate.BestObjectiveBound()

    configured = SolveConfig(max_time_seconds=2, random_seed=1234, num_search_workers=2)
    result = solve_cp_sat(
        problem(job(1), policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS", "TEST-REF")),
        configured,
        solver_factory=RecordingSolver,
    )

    assert observed == [(1234, 2), (1234, 2)]
    assert result.metadata.random_seed == 1234
    assert result.metadata.num_search_workers == 2


def test_sequential_stages_share_one_runtime_budget(monkeypatch):
    import app.scheduling.cp_sat as cp_sat_module

    class FakeClock:
        elapsed = 0.0

        def read(self):
            return self.elapsed

    clock = FakeClock()
    monkeypatch.setattr(cp_sat_module.time, "perf_counter", clock.read)
    observed_limits = []
    stage_advances = iter((0.4, 0.2))

    class AdvancingSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()
            self.delegate = cp_model.CpSolver()

        def Solve(self, model):
            observed_limits.append(self.parameters.max_time_in_seconds)
            self.delegate.parameters.max_time_in_seconds = self.parameters.max_time_in_seconds
            self.delegate.parameters.random_seed = self.parameters.random_seed
            self.delegate.parameters.num_search_workers = self.parameters.num_search_workers
            status = self.delegate.Solve(model)
            clock.elapsed += next(stage_advances)
            return status

        def BooleanValue(self, variable):
            return self.delegate.BooleanValue(variable)

        def Value(self, variable):
            return self.delegate.Value(variable)

        def ObjectiveValue(self):
            return self.delegate.ObjectiveValue()

        def BestObjectiveBound(self):
            return self.delegate.BestObjectiveBound()

    result = solve_cp_sat(
        problem(job(1), policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS", "TEST-REF")),
        SolveConfig(max_time_seconds=1),
        solver_factory=AdvancingSolver,
    )

    assert observed_limits[0] == 1
    assert observed_limits[1] == pytest.approx(0.6)
    assert result.objective_stages[0].remaining_budget_ms == pytest.approx(600)
    assert result.objective_stages[1].remaining_budget_ms == pytest.approx(400)
    assert result.metadata.solver_elapsed_ms == pytest.approx(600)


def test_exhausted_budget_skips_secondary_stage_and_reports_unproven_hierarchy(monkeypatch):
    import app.scheduling.cp_sat as cp_sat_module

    class FakeClock:
        elapsed = 0.0

        def read(self):
            return self.elapsed

    clock = FakeClock()
    monkeypatch.setattr(cp_sat_module.time, "perf_counter", clock.read)
    calls = 0

    class BudgetExhaustingSolver:
        def __init__(self):
            self.parameters = SimpleNamespace()
            self.delegate = cp_model.CpSolver()

        def Solve(self, model):
            nonlocal calls
            calls += 1
            self.delegate.parameters.max_time_in_seconds = self.parameters.max_time_in_seconds
            self.delegate.parameters.random_seed = self.parameters.random_seed
            self.delegate.parameters.num_search_workers = self.parameters.num_search_workers
            status = self.delegate.Solve(model)
            clock.elapsed += 1.0
            return status

        def BooleanValue(self, variable):
            return self.delegate.BooleanValue(variable)

        def Value(self, variable):
            return self.delegate.Value(variable)

        def ObjectiveValue(self):
            return self.delegate.ObjectiveValue()

        def BestObjectiveBound(self):
            return self.delegate.BestObjectiveBound()

    result = solve_cp_sat(
        problem(job(1), policy=ApprovedSoftDeadlinePolicy("SOFT_TARDINESS", "TEST-REF")),
        SolveConfig(max_time_seconds=1),
        solver_factory=BudgetExhaustingSolver,
    )

    assert calls == 1
    assert result.objective_stages[0].solver_status == "OPTIMAL"
    assert result.objective_stages[0].remaining_budget_ms == 0
    assert result.objective_stages[1].skipped_reason == "TIME_BUDGET_EXHAUSTED"
    assert result.solver_status == "FEASIBLE"
    assert not result.lexicographic_optimality_established
    assert result.validation.valid

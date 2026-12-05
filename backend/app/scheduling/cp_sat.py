"""Pure, deterministic CP-SAT scheduling service.

This module accepts an already validated snapshot. It deliberately has no
database, API, Redis, MQTT, or operational write dependencies.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal

import ortools
from ortools.sat.python import cp_model

from app.scheduling.academic_policy import ACADEMIC_BAYS, ACADEMIC_SECONDS

UTC = timezone.utc
INT64_MAX = (1 << 63) - 1
MAX_SOLVER_TIME_SECONDS = 300.0
MAX_SOLVER_JOBS = 100
MAX_SOLVER_WORKERS = 8
MAX_RANDOM_SEED = (1 << 31) - 1
MAX_RESOURCE_OPTIONS_PER_JOB = 32
MAX_OPTIONAL_INTERVALS = 4_096
MAX_ACTIVE_RESERVATIONS = 4_096


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC)


def _delta_microseconds(value: timedelta) -> int:
    return ((value.days * 86_400 + value.seconds) * 1_000_000) + value.microseconds


def _ceil_seconds(value: timedelta) -> int:
    micros = _delta_microseconds(value)
    return -(-micros // 1_000_000)


def _floor_seconds(value: timedelta) -> int:
    return _delta_microseconds(value) // 1_000_000


def datetime_to_tick_ceil(value: datetime, origin: datetime) -> int:
    """Map an instant to the next whole-second tick relative to an origin."""

    return _ceil_seconds(_utc(value) - _utc(origin))


def datetime_to_tick_floor(value: datetime, origin: datetime) -> int:
    """Map an instant to the prior whole-second tick relative to an origin."""

    return _floor_seconds(_utc(value) - _utc(origin))


def _configured_limit_ms(config: SolveConfig) -> int:
    if not isinstance(config.max_time_seconds, (int, float)) or not math.isfinite(config.max_time_seconds):
        return 0
    return max(1, math.ceil(config.max_time_seconds * 1000))


@dataclass(frozen=True)
class TimeInterval:
    """A UTC-normalized, half-open interval."""

    starts_at: datetime
    ends_at: datetime

    def __post_init__(self) -> None:
        start = _utc(self.starts_at)
        end = _utc(self.ends_at)
        if end <= start:
            raise ValueError("interval end must be later than interval start")
        object.__setattr__(self, "starts_at", start)
        object.__setattr__(self, "ends_at", end)


@dataclass(frozen=True)
class ResourceOption:
    """A resource that passed M4.3 capability validation and its valid windows."""

    resource_id: str
    capability_id: int
    allowed_intervals: tuple[TimeInterval, ...]


@dataclass(frozen=True)
class SchedulableJob:
    job_id: int
    earliest_start: datetime
    deadline_at: datetime
    duration_seconds: int
    duration_profile_id: int
    duration_profile_version: int
    duration_profile_approval_status: Literal["DRAFT", "APPROVED", "REVOKED"]
    duration_profile_provenance: Literal["MEASURED", "APPROVED_STUDY", "SYNTHETIC", "OTHER"]
    required_capability_id: int
    required_role_count: int
    resource_options: tuple[ResourceOption, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "earliest_start", _utc(self.earliest_start))
        object.__setattr__(self, "deadline_at", _utc(self.deadline_at))


@dataclass(frozen=True)
class ActiveReservation:
    resource_id: str
    interval: TimeInterval
    reservation_id: int | str


@dataclass(frozen=True)
class ExcludedJob:
    job_id: int
    reasons: tuple[str, ...]
    validation_status: Literal["INELIGIBLE", "INDETERMINATE", "UNSUPPORTED"]


@dataclass(frozen=True)
class ApprovedSoftDeadlinePolicy:
    """Explicit caller-supplied approval reference for raw tardiness seconds."""

    policy_id: str
    approval_reference: str


@dataclass(frozen=True)
class ObjectiveConfiguration:
    """Requested objective hierarchy for one normalized solver input."""

    primary: Literal["MINIMIZE_UNASSIGNED_JOBS"] = "MINIMIZE_UNASSIGNED_JOBS"
    soft_deadline_policy: ApprovedSoftDeadlinePolicy | None = None
    minimize_resource_idle_time: bool = False


@dataclass(frozen=True)
class OptimizationProblem:
    data_snapshot_at: datetime
    horizon: TimeInterval
    jobs: tuple[SchedulableJob, ...]
    active_reservations: tuple[ActiveReservation, ...] = ()
    excluded_jobs: tuple[ExcludedJob, ...] = ()
    objective_config: ObjectiveConfiguration = ObjectiveConfiguration()
    input_provenance: Literal["OPERATIONAL_SNAPSHOT", "ACADEMIC_SNAPSHOT", "SYNTHETIC_BENCHMARK"] = "OPERATIONAL_SNAPSHOT"
    snapshot_preparation_ms: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "data_snapshot_at", _utc(self.data_snapshot_at))

    @property
    def soft_deadline_policy(self) -> ApprovedSoftDeadlinePolicy | None:
        """Compatibility accessor for the explicit objective configuration."""

        return self.objective_config.soft_deadline_policy


@dataclass(frozen=True)
class SolveConfig:
    max_time_seconds: float
    max_jobs: int = MAX_SOLVER_JOBS
    random_seed: int = 0
    num_search_workers: int = 1


@dataclass(frozen=True)
class JobAssignment:
    job_id: int
    resource_id: str
    starts_at: datetime
    ends_at: datetime
    duration_profile_id: int
    duration_profile_version: int


@dataclass(frozen=True)
class UnassignedJob:
    job_id: int
    reason: str


@dataclass(frozen=True)
class SolverMetadata:
    ortools_version: str
    configured_limit_ms: int
    elapsed_ms: float
    num_search_workers: int
    random_seed: int
    max_jobs: int
    solver_elapsed_ms: float
    model_build_elapsed_ms: float
    model_validation_elapsed_ms: float
    validation_elapsed_ms: float
    snapshot_preparation_ms: float | None
    input_provenance: Literal["OPERATIONAL_SNAPSHOT", "ACADEMIC_SNAPSHOT", "SYNTHETIC_BENCHMARK"]


@dataclass(frozen=True)
class ObjectiveStageResult:
    stage: Literal[
        "MINIMIZE_UNASSIGNED_JOBS",
        "MINIMIZE_TOTAL_TARDINESS",
        "MINIMIZE_RESOURCE_IDLE_TIME",
    ]
    requested: bool
    solver_status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"] | None
    objective_value: int | None
    best_bound: int | float | None
    elapsed_ms: float | None
    model_validation_ms: float | None
    remaining_budget_ms: float | None
    skipped_reason: str | None = None


@dataclass(frozen=True)
class OptimizationResult:
    result_status: Literal["PROPOSAL", "NO_SOLUTION", "MODEL_UNSUPPORTED"]
    solver_status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"]
    execution_feasibility: Literal["NOT_EVALUATED"]
    data_snapshot_at: datetime
    horizon: TimeInterval
    assignments: tuple[JobAssignment, ...]
    unassigned_jobs: tuple[UnassignedJob, ...]
    excluded_jobs: tuple[ExcludedJob, ...]
    objective_value: int | None
    objective_metrics: dict[str, int | float | str | bool | None]
    objective_configuration: ObjectiveConfiguration
    objective_stages: tuple[ObjectiveStageResult, ...]
    lexicographic_optimality_established: bool
    metadata: SolverMetadata
    unresolved_constraints: tuple[str, ...]
    validation: SolutionValidation


@dataclass(frozen=True)
class ValidationFinding:
    code: str
    message: str
    job_id: int | None = None
    resource_id: str | None = None


@dataclass(frozen=True)
class SolutionValidation:
    valid: bool
    findings: tuple[ValidationFinding, ...]

    @property
    def status(self) -> Literal["VALID", "INVALID"]:
        return "VALID" if self.valid else "INVALID"


@dataclass
class _JobVars:
    job: SchedulableJob
    start: cp_model.IntVar
    end: cp_model.IntVar
    assigned: cp_model.IntVar
    unassigned: cp_model.IntVar
    tardiness: cp_model.IntVar | None
    choices: list[tuple[str, int, cp_model.IntVar]]


def _empty_result(
    problem: OptimizationProblem,
    config: SolveConfig,
    status: Literal["INFEASIBLE", "UNKNOWN", "MODEL_INVALID"],
    message: str,
    *,
    elapsed_ms: float = 0.0,
    solver_elapsed_ms: float = 0.0,
    model_build_elapsed_ms: float = 0.0,
    model_validation_elapsed_ms: float = 0.0,
    validation_elapsed_ms: float = 0.0,
    objective_stages: tuple[ObjectiveStageResult, ...] = (),
    lexicographic_optimality_established: bool = False,
) -> OptimizationResult:
    raw_objective = problem.objective_config
    policy = (
        raw_objective.soft_deadline_policy
        if isinstance(raw_objective, ObjectiveConfiguration)
        and isinstance(raw_objective.soft_deadline_policy, ApprovedSoftDeadlinePolicy)
        and isinstance(raw_objective.soft_deadline_policy.policy_id, str)
        and isinstance(raw_objective.soft_deadline_policy.approval_reference, str)
        else None
    )
    objective_configuration = ObjectiveConfiguration(
        soft_deadline_policy=policy,
        minimize_resource_idle_time=(
            raw_objective.minimize_resource_idle_time
            if isinstance(raw_objective, ObjectiveConfiguration)
            and type(raw_objective.minimize_resource_idle_time) is bool else False
        ),
    )
    effective_seed = (
        config.random_seed if type(config.random_seed) is int
        and 0 <= config.random_seed <= MAX_RANDOM_SEED else 0
    )
    effective_workers = (
        config.num_search_workers if type(config.num_search_workers) is int
        and 1 <= config.num_search_workers <= MAX_SOLVER_WORKERS else 1
    )
    effective_max_jobs = (
        config.max_jobs if type(config.max_jobs) is int
        and 1 <= config.max_jobs <= MAX_SOLVER_JOBS else MAX_SOLVER_JOBS
    )
    return OptimizationResult(
        result_status="MODEL_UNSUPPORTED" if status == "MODEL_INVALID" else "NO_SOLUTION",
        solver_status=status,
        execution_feasibility="NOT_EVALUATED",
        data_snapshot_at=problem.data_snapshot_at,
        horizon=problem.horizon,
        assignments=(),
        unassigned_jobs=(),
        excluded_jobs=tuple(sorted(problem.excluded_jobs, key=lambda item: item.job_id)),
        objective_value=None,
        objective_metrics={
            "eligible_job_count": None,
            "assigned_count": None,
            "unassigned_count": None,
            "total_tardiness_seconds": None,
            "objective_bound": None,
            "primary_objective_bound": None,
            "tardiness_objective_value": None,
            "resource_idle_time_value": None,
            "deadline_objective_policy": policy.policy_id if policy else None,
            "deadline_policy_approval_reference": policy.approval_reference if policy else None,
            "deadline_policy_approval_verified": False,
        },
        objective_configuration=objective_configuration,
        objective_stages=objective_stages,
        lexicographic_optimality_established=lexicographic_optimality_established,
        metadata=SolverMetadata(
            ortools_version=ortools.__version__,
            configured_limit_ms=_configured_limit_ms(config),
            elapsed_ms=elapsed_ms,
            num_search_workers=effective_workers,
            random_seed=effective_seed,
            max_jobs=effective_max_jobs,
            solver_elapsed_ms=solver_elapsed_ms,
            model_build_elapsed_ms=model_build_elapsed_ms,
            model_validation_elapsed_ms=model_validation_elapsed_ms,
            validation_elapsed_ms=validation_elapsed_ms,
            snapshot_preparation_ms=problem.snapshot_preparation_ms
            if isinstance(problem.snapshot_preparation_ms, (int, float))
            and math.isfinite(problem.snapshot_preparation_ms)
            and problem.snapshot_preparation_ms >= 0 else None,
            input_provenance=(
                problem.input_provenance
                if isinstance(problem.input_provenance, str)
                and problem.input_provenance in {"OPERATIONAL_SNAPSHOT", "ACADEMIC_SNAPSHOT", "SYNTHETIC_BENCHMARK"}
                else "OPERATIONAL_SNAPSHOT"
            ),
        ),
        unresolved_constraints=(message,),
        validation=SolutionValidation(
            valid=status != "MODEL_INVALID",
            findings=() if status != "MODEL_INVALID" else (
                ValidationFinding("MODEL_INVALID", message),
            ),
        ),
    )


def _validate(problem: OptimizationProblem, config: SolveConfig) -> str | None:
    if (
        isinstance(config.max_time_seconds, bool)
        or not isinstance(config.max_time_seconds, (int, float))
        or not math.isfinite(config.max_time_seconds)
        or config.max_time_seconds <= 0
        or config.max_time_seconds > MAX_SOLVER_TIME_SECONDS
    ):
        return f"solver time limit must be finite, positive, and at most {MAX_SOLVER_TIME_SECONDS} seconds"
    if type(config.max_jobs) is not int or not 1 <= config.max_jobs <= MAX_SOLVER_JOBS:
        return f"maximum job count must be between 1 and {MAX_SOLVER_JOBS}"
    if type(config.random_seed) is not int or not 0 <= config.random_seed <= MAX_RANDOM_SEED:
        return f"random seed must be an integer from 0 to {MAX_RANDOM_SEED}"
    if type(config.num_search_workers) is not int or not 1 <= config.num_search_workers <= MAX_SOLVER_WORKERS:
        return f"solver worker count must be between 1 and {MAX_SOLVER_WORKERS}"
    if len(problem.jobs) + len(problem.excluded_jobs) > config.max_jobs:
        return f"job and exclusion count exceeds configured limit of {config.max_jobs}"
    if not isinstance(problem.objective_config, ObjectiveConfiguration):
        return "objective configuration is required"
    if problem.objective_config.primary != "MINIMIZE_UNASSIGNED_JOBS":
        return "the supported primary objective is MINIMIZE_UNASSIGNED_JOBS"
    if type(problem.objective_config.minimize_resource_idle_time) is not bool:
        return "resource idle objective toggle must be a boolean"
    if not isinstance(problem.input_provenance, str) or problem.input_provenance not in {
        "OPERATIONAL_SNAPSHOT", "ACADEMIC_SNAPSHOT", "SYNTHETIC_BENCHMARK"
    }:
        return "unsupported scheduling input provenance"
    if problem.snapshot_preparation_ms is not None and (
        not isinstance(problem.snapshot_preparation_ms, (int, float))
        or not math.isfinite(problem.snapshot_preparation_ms)
        or problem.snapshot_preparation_ms < 0
        or problem.snapshot_preparation_ms > 86_400_000
    ):
        return "snapshot preparation duration must be finite and between 0 and 86400000 ms"
    if type(problem.data_snapshot_at) is not datetime:
        return "snapshot timestamp must be a timezone-aware datetime"
    if type(problem.horizon.starts_at) is not datetime or type(problem.horizon.ends_at) is not datetime:
        return "horizon bounds must be timezone-aware datetimes"
    horizon_seconds = _floor_seconds(problem.horizon.ends_at - problem.horizon.starts_at)
    if horizon_seconds <= 0 or horizon_seconds > INT64_MAX:
        return "planning horizon must contain a positive, representable number of whole seconds"
    if any(type(job.job_id) is not int for job in problem.jobs):
        return "job IDs must be integers"
    if len({job.job_id for job in problem.jobs}) != len(problem.jobs):
        return "job IDs must be unique"
    if any(job.job_id <= 0 for job in problem.jobs):
        return "job IDs must be positive"
    if any(type(job.duration_seconds) is not int or job.duration_seconds <= 0 for job in problem.jobs):
        return "duration must be a positive integer number of seconds"
    if any(type(job.required_role_count) is not int or job.required_role_count < 0 for job in problem.jobs):
        return "resource role count must be a non-negative integer"
    if any(
        type(job.duration_profile_id) is not int or type(job.duration_profile_version) is not int
        or job.duration_profile_id <= 0 or job.duration_profile_version <= 0
        for job in problem.jobs
    ):
        return "duration profile ID and version must be positive"
    if any(
        not (
            job.duration_profile_approval_status == "APPROVED"
            and job.duration_profile_provenance in {"MEASURED", "APPROVED_STUDY"}
        ) and not (
            (problem.input_provenance == "SYNTHETIC_BENCHMARK" or (
                problem.input_provenance == "ACADEMIC_SNAPSHOT"
                and job.duration_seconds == ACADEMIC_SECONDS
                and all(option.resource_id in ACADEMIC_BAYS for option in job.resource_options)
            ))
            and job.duration_profile_approval_status == "DRAFT"
            and job.duration_profile_provenance == "SYNTHETIC"
        )
        for job in problem.jobs
    ):
        return "solver inputs require an approved, non-synthetic duration profile"
    if any(not option.resource_id for job in problem.jobs for option in job.resource_options):
        return "resource IDs must be non-empty"
    if any(len(job.resource_options) > MAX_RESOURCE_OPTIONS_PER_JOB for job in problem.jobs):
        return f"resource options per job exceed the configured safety ceiling of {MAX_RESOURCE_OPTIONS_PER_JOB}"
    if sum(
        len(option.allowed_intervals)
        for job in problem.jobs for option in job.resource_options
    ) > MAX_OPTIONAL_INTERVALS:
        return f"optional scheduling intervals exceed the safety ceiling of {MAX_OPTIONAL_INTERVALS}"
    if any(
        type(option.capability_id) is not int or option.capability_id <= 0
        or option.capability_id != job.required_capability_id
        for job in problem.jobs for option in job.resource_options
    ):
        return "resource options must match the job's required capability"
    if any(
        type(job.required_capability_id) is not int or job.required_capability_id <= 0
        for job in problem.jobs
    ):
        return "required capability IDs must be positive"
    if len(problem.active_reservations) > MAX_ACTIVE_RESERVATIONS:
        return f"active reservation count exceeds the safety ceiling of {MAX_ACTIVE_RESERVATIONS}"
    if any(not item.resource_id for item in problem.active_reservations):
        return "reservation resource IDs must be non-empty"
    if any(type(item.job_id) is not int or item.job_id <= 0 for item in problem.excluded_jobs):
        return "excluded job IDs must be positive integers"
    if len({item.job_id for item in problem.excluded_jobs}) != len(problem.excluded_jobs):
        return "excluded job IDs must be unique"
    if {item.job_id for item in problem.excluded_jobs} & {job.job_id for job in problem.jobs}:
        return "a job cannot be both solver input and pre-excluded"
    policy = problem.soft_deadline_policy
    if policy is not None and (
        not isinstance(policy, ApprovedSoftDeadlinePolicy)
        or not isinstance(policy.policy_id, str) or not policy.policy_id.strip()
        or not isinstance(policy.approval_reference, str) or not policy.approval_reference.strip()
    ):
        return "soft deadline policy requires an ID and approval reference"
    return None


def _solver_eligible_jobs(problem: OptimizationProblem) -> set[int]:
    """Independently derive which normalized jobs should have solver variables."""

    horizon_start = problem.horizon.starts_at
    horizon_ticks = _floor_seconds(problem.horizon.ends_at - horizon_start)
    expected: set[int] = set()
    for job in problem.jobs:
        if job.required_role_count != 1:
            continue
        earliest_tick = _ceil_seconds(job.earliest_start - horizon_start)
        if earliest_tick >= horizon_ticks:
            continue
        for option in job.resource_options:
            if option.capability_id != job.required_capability_id:
                continue
            for window in option.allowed_intervals:
                lower = max(0, earliest_tick, _ceil_seconds(window.starts_at - horizon_start))
                upper = min(horizon_ticks, _floor_seconds(window.ends_at - horizon_start))
                if upper - lower >= job.duration_seconds:
                    expected.add(job.job_id)
                    break
            if job.job_id in expected:
                break
    return expected


def _status_name(status: int) -> Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"]:
    return {
        cp_model.OPTIMAL: "OPTIMAL",
        cp_model.FEASIBLE: "FEASIBLE",
        cp_model.INFEASIBLE: "INFEASIBLE",
        cp_model.UNKNOWN: "UNKNOWN",
        cp_model.MODEL_INVALID: "MODEL_INVALID",
    }.get(status, "MODEL_INVALID")


def _objective_integer(value: float) -> int:
    numeric = float(value)
    return int(numeric) if numeric.is_integer() else round(numeric)


def _best_bound(solver: cp_model.CpSolver) -> int | float | None:
    try:
        value = float(solver.BestObjectiveBound())
    except Exception:
        return None
    return int(value) if value.is_integer() else value


def _make_solver(
    solver_factory: Callable[[], cp_model.CpSolver],
    time_limit_seconds: float,
    *,
    random_seed: int,
    num_search_workers: int,
) -> cp_model.CpSolver:
    solver = solver_factory()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = num_search_workers
    solver.parameters.random_seed = random_seed
    solver.parameters.log_search_progress = False
    return solver


def validate_solution(problem: OptimizationProblem, result: OptimizationResult) -> SolutionValidation:
    """Independently validate a solver proposal against its normalized inputs.

    This function deliberately does not reuse CP-SAT variables or constraints
    and has no database, Redis, MQTT, or API dependencies.
    """

    findings: list[ValidationFinding] = []

    def fail(code: str, message: str, job_id: int | None = None, resource_id: str | None = None) -> None:
        findings.append(ValidationFinding(code, message, job_id, resource_id))

    if result.data_snapshot_at != problem.data_snapshot_at or result.horizon != problem.horizon:
        fail("SNAPSHOT_MISMATCH", "Result snapshot timestamp or horizon differs from the normalized input.")
    if result.objective_configuration != problem.objective_config:
        fail("OBJECTIVE_CONFIGURATION_MISMATCH", "Result objective configuration differs from normalized input.")
    if result.metadata.input_provenance != problem.input_provenance:
        fail("INPUT_PROVENANCE_MISMATCH", "Result input provenance differs from normalized input.")
    if result.metadata.snapshot_preparation_ms != problem.snapshot_preparation_ms:
        fail("SNAPSHOT_TIMING_MISMATCH", "Snapshot preparation timing differs from normalized input.")
    if not 1 <= result.metadata.num_search_workers <= MAX_SOLVER_WORKERS:
        fail("SOLVER_WORKER_CONFIGURATION", "Reported worker count is outside the validated bounds.")
    if not 0 <= result.metadata.random_seed <= MAX_RANDOM_SEED:
        fail("SOLVER_SEED_CONFIGURATION", "Reported random seed is outside the validated bounds.")
    if not 1 <= result.metadata.max_jobs <= MAX_SOLVER_JOBS:
        fail("SOLVER_JOB_BOUND_CONFIGURATION", "Reported maximum job count is outside the validated bounds.")
    if result.metadata.configured_limit_ms > MAX_SOLVER_TIME_SECONDS * 1000:
        fail("SOLVER_TIME_BOUND_CONFIGURATION", "Reported overall solve budget exceeds the configured ceiling.")
    if not math.isclose(
        result.metadata.solver_elapsed_ms,
        sum(stage.elapsed_ms or 0.0 for stage in result.objective_stages),
        rel_tol=1e-6,
        abs_tol=1e-3,
    ):
        fail("SOLVER_STAGE_TIMING_MISMATCH", "Total solver time differs from the sum of stage times.")
    if not math.isclose(
        result.metadata.model_validation_elapsed_ms,
        sum(stage.model_validation_ms or 0.0 for stage in result.objective_stages),
        rel_tol=1e-6,
        abs_tol=1e-3,
    ):
        fail("MODEL_VALIDATION_TIMING_MISMATCH", "Model validation time differs from the sum of stage timings.")
    if any(
        stage.remaining_budget_ms is not None
        and stage.remaining_budget_ms > result.metadata.configured_limit_ms + 1e-3
        for stage in result.objective_stages
    ):
        fail("STAGE_BUDGET_REMAINING_INVALID", "A stage reports more remaining time than the overall budget.")
    if result.execution_feasibility != "NOT_EVALUATED":
        fail("FEASIBILITY_OVERCLAIM", "This solver does not evaluate execution feasibility.")

    assignments_by_job: dict[int, list[JobAssignment]] = {}
    for assignment in result.assignments:
        assignments_by_job.setdefault(assignment.job_id, []).append(assignment)
    unassigned_by_job: dict[int, list[UnassignedJob]] = {}
    for item in result.unassigned_jobs:
        unassigned_by_job.setdefault(item.job_id, []).append(item)
    excluded_by_job: dict[int, list[ExcludedJob]] = {}
    for item in result.excluded_jobs:
        excluded_by_job.setdefault(item.job_id, []).append(item)

    for job_id, records in assignments_by_job.items():
        if len(records) != 1:
            fail("JOB_ASSIGNMENT_COUNT", "An assigned job must appear exactly once.", job_id)
    for job_id, records in unassigned_by_job.items():
        if len(records) != 1:
            fail("JOB_UNASSIGNED_COUNT", "An unassigned job must appear exactly once.", job_id)
        if any(not record.reason for record in records):
            fail("UNASSIGNED_REASON_MISSING", "An unassigned job requires an explanation.", job_id)
    for job_id in assignments_by_job.keys() & unassigned_by_job.keys():
        fail("JOB_ASSIGNED_AND_UNASSIGNED", "A job cannot be both assigned and unassigned.", job_id)
    for job_id, records in excluded_by_job.items():
        if len(records) != 1:
            fail("JOB_EXCLUSION_COUNT", "A job exclusion must appear exactly once.", job_id)
        if any(not record.reasons for record in records):
            fail("EXCLUSION_REASON_MISSING", "An excluded job requires at least one reason.", job_id)
        if job_id in assignments_by_job or job_id in unassigned_by_job:
            fail("JOB_EXCLUDED_AND_SCHEDULED", "An excluded job cannot also be assigned or unassigned.", job_id)

    jobs_by_id = {job.job_id: job for job in problem.jobs}
    input_exclusions = {item.job_id: item for item in problem.excluded_jobs}
    for job_id, expected_exclusion in input_exclusions.items():
        actual = excluded_by_job.get(job_id, [])
        if len(actual) != 1 or actual[0].reasons != expected_exclusion.reasons:
            fail("INPUT_EXCLUSION_NOT_PRESERVED", "M4.3 eligibility exclusions must be preserved.", job_id)

    for job_id in (assignments_by_job.keys() | unassigned_by_job.keys() | excluded_by_job.keys()) - (
        jobs_by_id.keys() | input_exclusions.keys()
    ):
        fail("UNKNOWN_RESULT_JOB", "Result contains a job absent from the normalized input.", job_id)

    if result.solver_status not in {"OPTIMAL", "FEASIBLE"}:
        if result.assignments or result.unassigned_jobs:
            fail("SOLUTION_EXTRACTED_WITHOUT_INCUMBENT", "Assignments must not be extracted without a valid incumbent.")
        return SolutionValidation(not findings, tuple(findings))

    expected = _solver_eligible_jobs(problem)
    for job_id in expected:
        count = len(assignments_by_job.get(job_id, ())) + len(unassigned_by_job.get(job_id, ()))
        if count != 1:
            fail("ELIGIBLE_JOB_COVERAGE", "Each solver-eligible job must be assigned or explicitly unassigned once.", job_id)
    for job in problem.jobs:
        if job.job_id not in expected:
            if job.job_id not in excluded_by_job:
                fail("INELIGIBLE_JOB_NOT_EXCLUDED", "A job outside the solver domain must be excluded.", job.job_id)
            if job.job_id in assignments_by_job or job.job_id in unassigned_by_job:
                fail("INELIGIBLE_JOB_SCHEDULED", "A job outside the solver domain cannot be scheduled.", job.job_id)

    if result.result_status != "PROPOSAL":
        fail("VALID_SOLUTION_NOT_MARKED_PROPOSAL", "A validated incumbent must be marked as a proposal.")

    assigned: list[tuple[JobAssignment, SchedulableJob]] = []
    for assignment in result.assignments:
        job = jobs_by_id.get(assignment.job_id)
        if job is None:
            fail("ASSIGNMENT_JOB_UNKNOWN", "Assignment refers to an unknown job.", assignment.job_id,
                 assignment.resource_id)
            continue
        if job.required_role_count != 1:
            fail("MULTI_ROLE_PARTIAL_ASSIGNMENT", "A multi-role job cannot be partially assigned.",
                 job.job_id, assignment.resource_id)
        matching_options = [
            option for option in job.resource_options if option.resource_id == assignment.resource_id
        ]
        if not matching_options:
            fail("RESOURCE_NOT_CAPABILITY_ELIGIBLE", "Assigned resource is not an M4.3-eligible option.",
                 job.job_id, assignment.resource_id)
        elif not any(option.capability_id == job.required_capability_id for option in matching_options):
            fail("RESOURCE_CAPABILITY_MISMATCH", "Assigned resource capability does not match the job requirement.",
                 job.job_id, assignment.resource_id)

        try:
            starts_at = _utc(assignment.starts_at)
            ends_at = _utc(assignment.ends_at)
        except (AttributeError, TypeError, ValueError):
            fail("ASSIGNMENT_TIMEZONE_INVALID", "Assignment timestamps must be timezone-aware.",
                 job.job_id, assignment.resource_id)
            continue
        if ends_at <= starts_at:
            fail("ASSIGNMENT_INTERVAL_INVALID", "Assignment finish must be later than its start.",
                 job.job_id, assignment.resource_id)
            continue
        if starts_at < problem.horizon.starts_at or ends_at > problem.horizon.ends_at:
            fail("ASSIGNMENT_OUTSIDE_HORIZON", "Assignment must fit entirely inside the planning horizon.",
                 job.job_id, assignment.resource_id)
        if (
            _delta_microseconds(starts_at - problem.horizon.starts_at) % 1_000_000 != 0
            or _delta_microseconds(ends_at - problem.horizon.starts_at) % 1_000_000 != 0
        ):
            fail("ASSIGNMENT_OFF_TICK", "Assignment timestamps must align to whole-second horizon ticks.",
                 job.job_id, assignment.resource_id)
        if starts_at < job.earliest_start:
            fail("ASSIGNMENT_BEFORE_READY", "Assignment begins before release/readiness.",
                 job.job_id, assignment.resource_id)
        if ends_at - starts_at != timedelta(seconds=job.duration_seconds):
            fail("ASSIGNMENT_DURATION_MISMATCH", "Assignment duration differs from the approved profile input.",
                 job.job_id, assignment.resource_id)
        if (assignment.duration_profile_id, assignment.duration_profile_version) != (
            job.duration_profile_id, job.duration_profile_version
        ):
            fail("DURATION_PROFILE_MISMATCH", "Assignment does not identify the approved input profile version.",
                 job.job_id, assignment.resource_id)
        if (
            job.duration_profile_approval_status != "APPROVED"
            or job.duration_profile_provenance not in {"MEASURED", "APPROVED_STUDY"}
        ) and not (
            (problem.input_provenance == "SYNTHETIC_BENCHMARK" or (
                problem.input_provenance == "ACADEMIC_SNAPSHOT"
                and job.duration_seconds == ACADEMIC_SECONDS
                and assignment.resource_id in ACADEMIC_BAYS
            ))
            and job.duration_profile_approval_status == "DRAFT"
            and job.duration_profile_provenance == "SYNTHETIC"
        ):
            fail("DURATION_PROFILE_NOT_APPROVED", "Assigned duration input is not an approved measured/study profile.",
                 job.job_id, assignment.resource_id)
        if not any(
            option.capability_id == job.required_capability_id
            and interval.starts_at <= starts_at and ends_at <= interval.ends_at
            for option in matching_options for interval in option.allowed_intervals
        ):
            fail("ASSIGNMENT_OUTSIDE_ALLOWED_WINDOW", "Assignment is outside its capability/profile/availability window.",
                 job.job_id, assignment.resource_id)
        assigned.append((assignment, job))

    by_resource: dict[str, list[JobAssignment]] = {}
    for assignment, _job in assigned:
        by_resource.setdefault(assignment.resource_id, []).append(assignment)
    for resource_id, resource_assignments in by_resource.items():
        resource_assignments.sort(key=lambda item: (_utc(item.starts_at), _utc(item.ends_at), item.job_id))
        for previous, current in zip(resource_assignments, resource_assignments[1:]):
            if _utc(current.starts_at) < _utc(previous.ends_at):
                fail("RESOURCE_JOB_OVERLAP", "Two assigned jobs overlap on the same resource.",
                     current.job_id, resource_id)
        for assignment in resource_assignments:
            start, end = _utc(assignment.starts_at), _utc(assignment.ends_at)
            for reservation in problem.active_reservations:
                if reservation.resource_id == resource_id and (
                    start < reservation.interval.ends_at and reservation.interval.starts_at < end
                ):
                    fail("ACTIVE_RESERVATION_OVERLAP", "Assignment overlaps an active reservation.",
                         assignment.job_id, resource_id)

    expected_unassigned = len(result.unassigned_jobs)
    expected_tardiness = sum(
        max(0, _floor_seconds(_utc(assignment.ends_at) - problem.horizon.starts_at)
            - _floor_seconds(job.deadline_at - problem.horizon.starts_at))
        for assignment, job in assigned
    )
    metrics = result.objective_metrics
    if metrics.get("eligible_job_count") != len(expected):
        fail("OBJECTIVE_ELIGIBLE_METRIC_MISMATCH", "Eligible count metric differs from the solver input domain.")
    if metrics.get("assigned_count") != len(result.assignments):
        fail("OBJECTIVE_ASSIGNED_METRIC_MISMATCH", "Assigned count metric differs from the returned schedule.")
    if metrics.get("unassigned_count") != expected_unassigned:
        fail("OBJECTIVE_UNASSIGNED_METRIC_MISMATCH", "Unassigned count metric differs from the returned schedule.")
    if metrics.get("total_tardiness_seconds") != expected_tardiness:
        fail("OBJECTIVE_TARDINESS_METRIC_MISMATCH", "Tardiness metric differs from the returned schedule.")
    if metrics.get("deadline_policy_approval_verified") is not False:
        fail("POLICY_REFERENCE_AUTHENTICITY_CLAIM", "A caller-supplied policy reference is not authenticated here.")
    if result.objective_value is None:
        fail("OBJECTIVE_VALUE_MISSING", "A feasible incumbent must include its objective value.")

    if result.objective_value != expected_unassigned:
        fail("PRIMARY_OBJECTIVE_MISMATCH", "Primary objective value must equal returned unassigned-job count.")
    if metrics.get("objective_bound") != metrics.get("primary_objective_bound"):
        fail("PRIMARY_BOUND_METRIC_MISMATCH", "Top-level objective bound must identify the primary-stage bound.")

    policy = problem.soft_deadline_policy
    expected_policy_id = policy.policy_id if policy else None
    expected_policy_reference = policy.approval_reference if policy else None
    if metrics.get("deadline_objective_policy") != expected_policy_id:
        fail("DEADLINE_POLICY_ID_MISMATCH", "Result policy identifier differs from objective configuration.")
    if metrics.get("deadline_policy_approval_reference") != expected_policy_reference:
        fail("DEADLINE_POLICY_REFERENCE_MISMATCH", "Result policy reference differs from objective configuration.")

    stage_order = (
        "MINIMIZE_UNASSIGNED_JOBS",
        "MINIMIZE_TOTAL_TARDINESS",
        "MINIMIZE_RESOURCE_IDLE_TIME",
    )
    stage_names = tuple(stage.stage for stage in result.objective_stages)
    if stage_names != stage_order:
        fail("OBJECTIVE_STAGE_ORDER", "Objective stages must be reported once in priority order.")
    stages = {stage.stage: stage for stage in result.objective_stages}
    primary = stages.get("MINIMIZE_UNASSIGNED_JOBS")
    tardiness_stage = stages.get("MINIMIZE_TOTAL_TARDINESS")
    idle_stage = stages.get("MINIMIZE_RESOURCE_IDLE_TIME")
    if primary is not None:
        if not primary.requested:
            fail("PRIMARY_OBJECTIVE_DISABLED", "The primary unassigned-job objective is always required.")
        if primary.objective_value != expected_unassigned:
            fail("PRIMARY_STAGE_VALUE_MISMATCH", "Primary stage value differs from the proposal.")
        if primary.solver_status == "OPTIMAL" and primary.best_bound != expected_unassigned:
            fail("PRIMARY_STAGE_BOUND_MISMATCH", "Optimal primary stage must have a matching bound.")
        if primary.best_bound is not None and primary.best_bound > expected_unassigned:
            fail("PRIMARY_STAGE_BOUND_ABOVE_INCUMBENT", "Primary-stage bound exceeds its incumbent.")

    if tardiness_stage is not None:
        should_request_tardiness = policy is not None
        if tardiness_stage.requested != should_request_tardiness:
            fail("TARDINESS_CONFIGURATION_MISMATCH", "Tardiness stage request differs from its policy setting.")
        if not should_request_tardiness and tardiness_stage.skipped_reason != "OBJECTIVE_DISABLED":
            fail("TARDINESS_DISABLED_STAGE", "Disabled tardiness stage must be explicitly marked disabled.")
        if tardiness_stage.solver_status in {"OPTIMAL", "FEASIBLE"}:
            if tardiness_stage.objective_value != expected_tardiness:
                fail("TARDINESS_STAGE_VALUE_MISMATCH", "Tardiness stage value differs from the proposal.")
            if (
                tardiness_stage.best_bound is not None
                and tardiness_stage.best_bound > expected_tardiness
            ):
                fail("TARDINESS_STAGE_BOUND_ABOVE_INCUMBENT", "Tardiness-stage bound exceeds its incumbent.")
            if (
                tardiness_stage.solver_status == "OPTIMAL"
                and tardiness_stage.best_bound != expected_tardiness
            ):
                fail("TARDINESS_STAGE_BOUND_MISMATCH", "Optimal tardiness stage must have a matching bound.")
        elif tardiness_stage.objective_value is not None:
            fail("TARDINESS_STAGE_WITHOUT_INCUMBENT", "Tardiness stage without an incumbent cannot report a value.")
        if should_request_tardiness:
            expected_skip = None
            if primary is not None and primary.solver_status != "OPTIMAL":
                expected_skip = "HIGHER_PRIORITY_STAGE_NOT_OPTIMAL"
            elif tardiness_stage.solver_status is None:
                expected_skip = "TIME_BUDGET_EXHAUSTED"
            if tardiness_stage.skipped_reason != expected_skip:
                fail("TARDINESS_STAGE_SKIP_REASON", "Tardiness stage skip reason disagrees with stage outcomes.")
        expected_tardiness_stage_value = (
            tardiness_stage.objective_value
            if tardiness_stage.solver_status in {"OPTIMAL", "FEASIBLE"} else None
        )
        if metrics.get("tardiness_objective_value") != expected_tardiness_stage_value:
            fail("TARDINESS_METRIC_STAGE_MISMATCH", "Tardiness objective metric differs from its stage record.")

    if idle_stage is not None:
        requested_idle = problem.objective_config.minimize_resource_idle_time
        if idle_stage.requested != requested_idle:
            fail("IDLE_CONFIGURATION_MISMATCH", "Idle objective stage differs from objective configuration.")
        expected_skip = (
            "OPERATING_WINDOWS_AND_IDLE_TIME_SEMANTICS_UNDEFINED"
            if requested_idle else "OBJECTIVE_DISABLED"
        )
        if idle_stage.skipped_reason != expected_skip or idle_stage.objective_value is not None:
            fail("IDLE_STAGE_UNSUPPORTED", "Idle time must remain skipped until its operational semantics are defined.")
    if metrics.get("resource_idle_time_value") is not None:
        fail("IDLE_METRIC_UNSUPPORTED", "No resource idle-time value is defined or computed.")

    expected_lexicographic = (
        primary is not None
        and primary.solver_status == "OPTIMAL"
        and (policy is None or (
            tardiness_stage is not None and tardiness_stage.solver_status == "OPTIMAL"
        ))
        and not problem.objective_config.minimize_resource_idle_time
    )
    if result.lexicographic_optimality_established != expected_lexicographic:
        fail("LEXICOGRAPHIC_STATUS_MISMATCH", "Lexicographic optimality flag does not match stage outcomes.")
    if primary is not None:
        expected_solver_status = primary.solver_status
        if policy is not None:
            if primary.solver_status != "OPTIMAL":
                expected_solver_status = "FEASIBLE"
            elif tardiness_stage is not None:
                expected_solver_status = (
                    tardiness_stage.solver_status
                    if tardiness_stage.solver_status in {"OPTIMAL", "FEASIBLE"} else "FEASIBLE"
                )
        if result.solver_status != expected_solver_status:
            fail("FINAL_SOLVER_STATUS_MISMATCH", "Top-level solver status disagrees with stage outcomes.")

    bound = metrics.get("primary_objective_bound")
    if bound is not None and bound > expected_unassigned:
        fail("OBJECTIVE_BOUND_ABOVE_INCUMBENT", "Primary minimization lower bound exceeds the incumbent objective.")

    return SolutionValidation(not findings, tuple(findings))


def _solve_cp_sat_impl(
    problem: OptimizationProblem,
    config: SolveConfig,
    *,
    solver_factory: Callable[[], cp_model.CpSolver] = cp_model.CpSolver,
) -> OptimizationResult:
    """Solve an isolated single-resource proposal from normalized input only."""

    started = time.perf_counter()
    invalid = _validate(problem, config)
    if invalid:
        return _empty_result(problem, config, "MODEL_INVALID", invalid)

    horizon_start = problem.horizon.starts_at
    horizon_seconds = _floor_seconds(problem.horizon.ends_at - horizon_start)
    if horizon_seconds <= 0:
        return _empty_result(problem, config, "MODEL_INVALID", "horizon must contain at least one whole-second tick")

    model_build_started = time.perf_counter()
    model = cp_model.CpModel()
    by_resource: dict[str, list[cp_model.IntervalVar]] = {}
    job_vars: list[_JobVars] = []
    exclusions = list(problem.excluded_jobs)
    active_jobs: list[SchedulableJob] = []

    for job in sorted(problem.jobs, key=lambda item: item.job_id):
        if job.required_role_count == 0:
            exclusions.append(ExcludedJob(job.job_id, ("RESOURCE_REQUIREMENT_MISSING",), "INELIGIBLE"))
            continue
        if job.required_role_count > 1:
            exclusions.append(ExcludedJob(job.job_id, ("MULTI_RESOURCE_ROLE_UNSUPPORTED",), "UNSUPPORTED"))
            continue
        earliest_tick = _ceil_seconds(job.earliest_start - horizon_start)
        if earliest_tick >= horizon_seconds:
            exclusions.append(ExcludedJob(job.job_id, ("JOB_START_OUTSIDE_HORIZON",), "INELIGIBLE"))
            continue
        start = model.NewIntVar(max(0, earliest_tick), horizon_seconds, f"start_{job.job_id}")
        end = model.NewIntVar(0, horizon_seconds, f"end_{job.job_id}")
        assigned = model.NewBoolVar(f"assigned_{job.job_id}")
        unassigned = model.NewBoolVar(f"unassigned_{job.job_id}")
        model.Add(start >= max(0, earliest_tick)).OnlyEnforceIf(assigned)
        model.Add(end == start + job.duration_seconds).OnlyEnforceIf(assigned)
        choices: list[tuple[str, int, cp_model.IntVar]] = []

        for option in sorted(job.resource_options, key=lambda item: item.resource_id):
            ordered_windows = sorted(
                option.allowed_intervals,
                key=lambda interval: (interval.starts_at, interval.ends_at),
            )
            for window_index, window in enumerate(ordered_windows):
                lower = max(0, _ceil_seconds(window.starts_at - horizon_start), earliest_tick)
                upper = min(horizon_seconds, _floor_seconds(window.ends_at - horizon_start))
                if upper - lower < job.duration_seconds:
                    continue
                choice = model.NewBoolVar(f"choose_{job.job_id}_{option.resource_id}_{window_index}")
                interval = model.NewOptionalIntervalVar(
                    start, job.duration_seconds, end, choice,
                    f"job_{job.job_id}_{option.resource_id}_{window_index}",
                )
                model.Add(start >= lower).OnlyEnforceIf(choice)
                model.Add(end <= upper).OnlyEnforceIf(choice)
                by_resource.setdefault(option.resource_id, []).append(interval)
                choices.append((option.resource_id, window_index, choice))

        if not choices:
            exclusions.append(ExcludedJob(job.job_id, ("NO_FEASIBLE_INTEGER_TICK_WINDOW",), "INELIGIBLE"))
            continue

        model.Add(sum(choice for _, _, choice in choices) == assigned)
        model.Add(assigned + unassigned == 1)
        tardiness = None
        if problem.soft_deadline_policy is not None:
            due_tick = _floor_seconds(job.deadline_at - horizon_start)
            max_tardy = max(0, horizon_seconds - due_tick)
            tardiness = model.NewIntVar(0, max_tardy, f"tardiness_{job.job_id}")
            model.Add(tardiness == 0).OnlyEnforceIf(unassigned)
            model.Add(tardiness >= end - due_tick).OnlyEnforceIf(assigned)
        job_vars.append(_JobVars(job, start, end, assigned, unassigned, tardiness, choices))
        active_jobs.append(job)

    # The database exclusion constraint normally guarantees active intervals do
    # not overlap. Include them as fixed intervals regardless, defensively.
    for reservation in sorted(
        problem.active_reservations,
        key=lambda item: (item.resource_id, item.interval.starts_at, item.interval.ends_at,
                          str(item.reservation_id)),
    ):
        lower = max(0, _floor_seconds(reservation.interval.starts_at - horizon_start))
        upper = min(horizon_seconds, _ceil_seconds(reservation.interval.ends_at - horizon_start))
        if upper > lower:
            fixed = model.NewFixedSizeIntervalVar(
                lower, upper - lower, f"reservation_{reservation.reservation_id}_{reservation.resource_id}"
            )
            by_resource.setdefault(reservation.resource_id, []).append(fixed)

    for intervals in by_resource.values():
        if len(intervals) > 1:
            model.AddNoOverlap(intervals)

    total_unassigned = sum(item.unassigned for item in job_vars)
    total_tardiness = sum(item.tardiness for item in job_vars if item.tardiness is not None)
    model.Minimize(total_unassigned)

    def run_stage(stage_name: str, expression) -> tuple[ObjectiveStageResult, cp_model.CpSolver | None]:
        model.Minimize(expression)
        model_validation_started = time.perf_counter()
        invalid_model = model.Validate()
        model_validation_ms = (time.perf_counter() - model_validation_started) * 1000
        if invalid_model:
            return ObjectiveStageResult(
                stage=stage_name, requested=True, solver_status="MODEL_INVALID",
                objective_value=None, best_bound=None, elapsed_ms=0.0,
                model_validation_ms=model_validation_ms,
                remaining_budget_ms=max(0.0, (config.max_time_seconds - (time.perf_counter() - started)) * 1000),
            ), None
        remaining = config.max_time_seconds - (time.perf_counter() - started)
        if remaining <= 0:
            return ObjectiveStageResult(
                stage=stage_name, requested=True, solver_status=None,
                objective_value=None, best_bound=None, elapsed_ms=0.0,
                model_validation_ms=model_validation_ms,
                remaining_budget_ms=0.0,
                skipped_reason="TIME_BUDGET_EXHAUSTED",
            ), None
        stage_solver = _make_solver(
            solver_factory,
            remaining,
            random_seed=config.random_seed,
            num_search_workers=config.num_search_workers,
        )
        stage_started = time.perf_counter()
        raw_status = stage_solver.Solve(model)
        stage_elapsed = (time.perf_counter() - stage_started) * 1000
        remaining_after = max(0.0, (config.max_time_seconds - (time.perf_counter() - started)) * 1000)
        named_status = _status_name(raw_status)
        if raw_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return ObjectiveStageResult(
                stage=stage_name, requested=True, solver_status=named_status,
                objective_value=None, best_bound=_best_bound(stage_solver), elapsed_ms=stage_elapsed,
                model_validation_ms=model_validation_ms,
                remaining_budget_ms=remaining_after,
            ), stage_solver
        return ObjectiveStageResult(
            stage=stage_name, requested=True, solver_status=named_status,
            objective_value=_objective_integer(stage_solver.ObjectiveValue()),
            best_bound=_best_bound(stage_solver), elapsed_ms=stage_elapsed,
            model_validation_ms=model_validation_ms,
            remaining_budget_ms=remaining_after,
        ), stage_solver

    def skipped_stage(
        name: Literal[
            "MINIMIZE_UNASSIGNED_JOBS",
            "MINIMIZE_TOTAL_TARDINESS",
            "MINIMIZE_RESOURCE_IDLE_TIME",
        ],
        requested: bool,
        reason: str,
    ) -> ObjectiveStageResult:
        remaining = max(0.0, (config.max_time_seconds - (time.perf_counter() - started)) * 1000)
        return ObjectiveStageResult(name, requested, None, None, None, None, None, remaining, reason)

    def extract_schedule(stage_solver: cp_model.CpSolver):
        assignments: list[JobAssignment] = []
        unassigned_jobs: list[UnassignedJob] = []
        for variables in job_vars:
            if stage_solver.BooleanValue(variables.unassigned):
                unassigned_jobs.append(UnassignedJob(
                    job_id=variables.job.job_id,
                    reason="RESOURCE_TIME_CONFLICT_OR_CAPACITY",
                ))
                continue
            resource_id = next(
                resource_id for resource_id, _, choice in variables.choices
                if stage_solver.BooleanValue(choice)
            )
            start_tick = stage_solver.Value(variables.start)
            end_tick = stage_solver.Value(variables.end)
            assignments.append(JobAssignment(
                job_id=variables.job.job_id,
                resource_id=resource_id,
                starts_at=horizon_start + timedelta(seconds=start_tick),
                ends_at=horizon_start + timedelta(seconds=end_tick),
                duration_profile_id=variables.job.duration_profile_id,
                duration_profile_version=variables.job.duration_profile_version,
            ))
        assignments.sort(key=lambda item: (item.starts_at, item.job_id, item.resource_id))
        unassigned_jobs.sort(key=lambda item: item.job_id)
        return tuple(assignments), tuple(unassigned_jobs)

    model_build_elapsed_ms = (time.perf_counter() - model_build_started) * 1000
    primary_stage, primary_solver = run_stage("MINIMIZE_UNASSIGNED_JOBS", total_unassigned)
    stages: list[ObjectiveStageResult] = [primary_stage]
    policy = problem.soft_deadline_policy
    if primary_solver is None or primary_stage.solver_status not in {"OPTIMAL", "FEASIBLE"}:
        stages.append(skipped_stage(
            "MINIMIZE_TOTAL_TARDINESS", policy is not None,
            "OBJECTIVE_DISABLED" if policy is None else "PRIMARY_OBJECTIVE_HAS_NO_INCUMBENT",
        ))
        stages.append(skipped_stage(
            "MINIMIZE_RESOURCE_IDLE_TIME",
            problem.objective_config.minimize_resource_idle_time,
            "OPERATING_WINDOWS_AND_IDLE_TIME_SEMANTICS_UNDEFINED"
            if problem.objective_config.minimize_resource_idle_time else "OBJECTIVE_DISABLED",
        ))
        status_for_result = primary_stage.solver_status or "UNKNOWN"
        result = _empty_result(
            problem, config, status_for_result, "Primary objective stage did not produce an incumbent.",
            elapsed_ms=(time.perf_counter() - started) * 1000,
            solver_elapsed_ms=sum(stage.elapsed_ms or 0.0 for stage in stages),
            model_build_elapsed_ms=model_build_elapsed_ms,
            model_validation_elapsed_ms=sum(stage.model_validation_ms or 0.0 for stage in stages),
            objective_stages=tuple(stages),
        )
        return replace(result, objective_metrics={
            **result.objective_metrics,
            "primary_objective_bound": primary_stage.best_bound,
            "tardiness_objective_value": None,
            "resource_idle_time_value": None,
        })

    primary_assignments, primary_unassigned = extract_schedule(primary_solver)
    selected_assignments, selected_unassigned = primary_assignments, primary_unassigned
    secondary_optimal = policy is None

    if primary_stage.solver_status == "OPTIMAL":
        model.Add(total_unassigned == primary_stage.objective_value)
        if policy is not None:
            tardiness_stage, tardiness_solver = run_stage("MINIMIZE_TOTAL_TARDINESS", total_tardiness)
            stages.append(tardiness_stage)
            if tardiness_solver is not None and tardiness_stage.solver_status in {"OPTIMAL", "FEASIBLE"}:
                selected_assignments, selected_unassigned = extract_schedule(tardiness_solver)
                secondary_optimal = tardiness_stage.solver_status == "OPTIMAL"
            else:
                # Keep the verified primary-optimal incumbent if the secondary
                # stage has no solution or the shared budget is exhausted.
                secondary_optimal = False
        else:
            stages.append(skipped_stage("MINIMIZE_TOTAL_TARDINESS", False, "OBJECTIVE_DISABLED"))
    else:
        secondary_optimal = False
        stages.append(skipped_stage(
            "MINIMIZE_TOTAL_TARDINESS", policy is not None,
            "OBJECTIVE_DISABLED" if policy is None else "HIGHER_PRIORITY_STAGE_NOT_OPTIMAL",
        ))

    idle_requested = problem.objective_config.minimize_resource_idle_time
    stages.append(skipped_stage(
        "MINIMIZE_RESOURCE_IDLE_TIME", idle_requested,
        "OPERATING_WINDOWS_AND_IDLE_TIME_SEMANTICS_UNDEFINED"
        if idle_requested else "OBJECTIVE_DISABLED",
    ))

    elapsed_ms = (time.perf_counter() - started) * 1000
    primary_bound = primary_stage.best_bound
    final_status = primary_stage.solver_status
    if policy is not None:
        if primary_stage.solver_status != "OPTIMAL":
            final_status = "FEASIBLE"
        elif len(stages) > 1 and stages[1].solver_status in {"OPTIMAL", "FEASIBLE"}:
            final_status = stages[1].solver_status
        else:
            final_status = "FEASIBLE"
    elif primary_stage.solver_status == "FEASIBLE":
        final_status = "FEASIBLE"

    assignments = selected_assignments
    unassigned_jobs = selected_unassigned
    tardiness_total = sum(
        max(0, _floor_seconds(assignment.ends_at - horizon_start)
            - _floor_seconds(next(job.deadline_at for job in active_jobs if job.job_id == assignment.job_id)
                             - horizon_start))
        for assignment in assignments
    )
    metadata = SolverMetadata(
        ortools_version=ortools.__version__,
        configured_limit_ms=_configured_limit_ms(config),
        elapsed_ms=elapsed_ms,
        num_search_workers=config.num_search_workers,
        random_seed=config.random_seed,
        max_jobs=config.max_jobs,
        solver_elapsed_ms=sum(stage.elapsed_ms or 0.0 for stage in stages),
        model_build_elapsed_ms=model_build_elapsed_ms,
        model_validation_elapsed_ms=sum(stage.model_validation_ms or 0.0 for stage in stages),
        validation_elapsed_ms=0.0,
        snapshot_preparation_ms=problem.snapshot_preparation_ms,
        input_provenance=problem.input_provenance,
    )
    metrics: dict[str, int | float | str | bool | None] = {
        "eligible_job_count": len(job_vars),
        "assigned_count": len(assignments),
        "unassigned_count": len(unassigned_jobs),
        "total_tardiness_seconds": tardiness_total,
        "tardiness_objective_value": (
            next((stage.objective_value for stage in stages
                  if stage.stage == "MINIMIZE_TOTAL_TARDINESS"), None)
        ),
        "resource_idle_time_value": None,
        "objective_bound": primary_bound,
        "primary_objective_bound": primary_bound,
        "deadline_objective_policy": policy.policy_id if policy else None,
        "deadline_policy_approval_reference": policy.approval_reference if policy else None,
        "deadline_policy_approval_verified": False,
    }
    lexicographic_optimality = (
        primary_stage.solver_status == "OPTIMAL"
        and secondary_optimal
        and not idle_requested
    )
    proposal = OptimizationResult(
        result_status="PROPOSAL",
        solver_status=final_status,
        execution_feasibility="NOT_EVALUATED",
        data_snapshot_at=problem.data_snapshot_at,
        horizon=problem.horizon,
        assignments=assignments,
        unassigned_jobs=unassigned_jobs,
        excluded_jobs=tuple(sorted(exclusions, key=lambda item: item.job_id)),
        objective_value=primary_stage.objective_value,
        objective_metrics=metrics,
        objective_configuration=problem.objective_config,
        objective_stages=tuple(stages),
        lexicographic_optimality_established=lexicographic_optimality,
        metadata=metadata,
        unresolved_constraints=(
            "A feasible CP-SAT proposal is not an approved operational schedule.",
            "Approval-time validation and reservation conflict checks remain required.",
            "PROPOSED reservation replanning semantics are unresolved and are not fixed solver intervals.",
            "Telemetry freshness and equipment health/fuel assignment gates are not evaluated by this model.",
            "Job dependencies and synchronized multi-resource operations are not modeled.",
            "Resource idle-time objective is skipped because operating-window and idle semantics are undefined."
            if idle_requested else "Resource idle-time objective is disabled.",
        ),
        validation=SolutionValidation(True, ()),
    )
    validation_started = time.perf_counter()
    validation = validate_solution(problem, proposal)
    validation_elapsed_ms = (time.perf_counter() - validation_started) * 1000
    return replace(
        proposal,
        result_status="PROPOSAL" if validation.valid else "MODEL_UNSUPPORTED",
        validation=validation,
        metadata=replace(
            metadata,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            validation_elapsed_ms=validation_elapsed_ms,
        ),
    )


def solve_cp_sat(
    problem: OptimizationProblem,
    config: SolveConfig,
    *,
    solver_factory: Callable[[], cp_model.CpSolver] = cp_model.CpSolver,
) -> OptimizationResult:
    """Safely construct, solve and independently validate a CP-SAT proposal."""

    started = time.perf_counter()
    try:
        return _solve_cp_sat_impl(problem, config, solver_factory=solver_factory)
    except Exception as exc:
        return _empty_result(
            problem,
            config,
            "MODEL_INVALID",
            f"CP-SAT model construction or solve failed: {type(exc).__name__}",
            elapsed_ms=(time.perf_counter() - started) * 1000,
        )

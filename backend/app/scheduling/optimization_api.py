"""Synchronous read-only API orchestration around the pure CP-SAT service."""

from __future__ import annotations

import math
import time

import ortools

from app.academic_execution import check_identity, seal, snapshot
from app.core.config import get_settings
from app.api.dependencies import read_only_repeatable_read_session
from app.scheduling.cp_sat import (
    MAX_ACTIVE_RESERVATIONS,
    MAX_OPTIONAL_INTERVALS,
    MAX_RESOURCE_OPTIONS_PER_JOB,
    OptimizationProblem,
    SolveConfig,
    solve_cp_sat,
)
from app.scheduling.optimization_snapshot import build_validated_optimization_problem
from app.schemas.optimization_api import (
    OptimizationApiRequest,
    OptimizationApiResponse,
    OptimizationAssignment,
    OptimizationExcludedJob,
    OptimizationObjectiveConfiguration,
    OptimizationObjectiveMetrics,
    OptimizationObjectiveResponseConfiguration,
    OptimizationObjectiveStage,
    OptimizationSolverConfiguration,
    OptimizationSolverMetadata,
    OptimizationUnassignedJob,
    OptimizationValidationFinding,
    OptimizationValidationResult,
)
from app.schemas.scheduling_data import EligibilityRequest


class OptimizationInputLimitExceeded(ValueError):
    pass


class InvalidOptimizationResult(RuntimeError):
    pass


def _solver_config(request: OptimizationApiRequest) -> SolveConfig:
    config = request.solver_configuration
    return SolveConfig(
        max_time_seconds=config.max_time_seconds,
        max_jobs=config.max_jobs,
        random_seed=config.random_seed,
        num_search_workers=config.num_search_workers,
    )


def _effective_config(config: SolveConfig) -> OptimizationSolverConfiguration:
    return OptimizationSolverConfiguration(
        max_time_seconds=config.max_time_seconds,
        max_jobs=config.max_jobs,
        random_seed=config.random_seed,
        num_search_workers=config.num_search_workers,
    )


def _objective_config(request: OptimizationApiRequest) -> OptimizationObjectiveResponseConfiguration:
    return OptimizationObjectiveResponseConfiguration(
        primary=request.objective_configuration.primary,
        soft_deadline_policy=None,
        minimize_resource_idle_time=request.objective_configuration.minimize_resource_idle_time,
    )


def _validate_snapshot_size(problem: OptimizationProblem, config: SolveConfig) -> None:
    total_jobs = len(problem.jobs) + len(problem.excluded_jobs)
    if total_jobs > config.max_jobs:
        raise OptimizationInputLimitExceeded("selected scheduling records exceed the configured job limit")
    if any(len(job.resource_options) > MAX_RESOURCE_OPTIONS_PER_JOB for job in problem.jobs):
        raise OptimizationInputLimitExceeded("snapshot exceeds the solver resource-option limit")
    interval_count = sum(
        len(option.allowed_intervals)
        for job in problem.jobs
        for option in job.resource_options
    )
    if interval_count > MAX_OPTIONAL_INTERVALS:
        raise OptimizationInputLimitExceeded("snapshot exceeds the solver interval limit")
    if len(problem.active_reservations) > MAX_ACTIVE_RESERVATIONS:
        raise OptimizationInputLimitExceeded("snapshot exceeds the active-reservation limit")


def _excluded_jobs(problem: OptimizationProblem) -> list[OptimizationExcludedJob]:
    return [
        OptimizationExcludedJob(
            job_id=item.job_id,
            reasons=list(item.reasons),
            validation_status=item.validation_status,
        )
        for item in sorted(problem.excluded_jobs, key=lambda excluded: excluded.job_id)
    ]


def _no_eligible_response(
    request: OptimizationApiRequest,
    config: SolveConfig,
    problem: OptimizationProblem,
    *,
    elapsed_ms: float,
) -> OptimizationApiResponse:
    snapshot_ms = problem.snapshot_preparation_ms
    return OptimizationApiResponse(
        schema_version=request.schema_version,
        outcome="NO_ELIGIBLE_JOBS",
        result_status="NO_ELIGIBLE_JOBS",
        solver_status="NOT_RUN",
        data_snapshot_at=problem.data_snapshot_at,
        horizon={"starts_at": problem.horizon.starts_at, "ends_at": problem.horizon.ends_at},
        assignments=[],
        unassigned_jobs=[],
        excluded_jobs=_excluded_jobs(problem),
        objective_value=None,
        objective_configuration=_objective_config(request),
        objective_stages=[],
        lexicographic_optimality_established=False,
        objective_metrics=OptimizationObjectiveMetrics(
            eligible_job_count=0,
            assigned_count=0,
            unassigned_count=0,
            total_tardiness_seconds=0,
            tardiness_objective_value=None,
            resource_idle_time_value=None,
            objective_bound=None,
            primary_objective_bound=None,
            deadline_objective_policy=None,
            deadline_policy_approval_reference=None,
            deadline_policy_approval_verified=False,
        ),
        solver_configuration=_effective_config(config),
        solver_metadata=OptimizationSolverMetadata(
            ortools_version=ortools.__version__,
            configured_limit_ms=math.ceil(config.max_time_seconds * 1000),
            request_elapsed_ms=elapsed_ms,
            elapsed_ms=0.0,
            solver_elapsed_ms=0.0,
            model_build_elapsed_ms=0.0,
            model_validation_elapsed_ms=0.0,
            validation_elapsed_ms=0.0,
            snapshot_preparation_ms=snapshot_ms,
            num_search_workers=config.num_search_workers,
            random_seed=config.random_seed,
            max_jobs=config.max_jobs,
            input_provenance=problem.input_provenance,
        ),
        unresolved_constraints=["No selected jobs passed M4.3 eligibility; CP-SAT was not run."],
        validation=OptimizationValidationResult(status="NOT_RUN", findings=[]),
    )


def _solver_response(
    request: OptimizationApiRequest,
    config: SolveConfig,
    result,
    problem: OptimizationProblem,
) -> OptimizationApiResponse:
    if (
        result.result_status == "MODEL_UNSUPPORTED"
        or result.solver_status == "MODEL_INVALID"
        or not result.validation.valid
        or any(stage.solver_status == "MODEL_INVALID" for stage in result.objective_stages)
    ):
        raise InvalidOptimizationResult("CP-SAT result failed model or independent proposal validation")
    if result.solver_status not in {"OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"}:
        raise InvalidOptimizationResult("CP-SAT returned an unsupported result status")

    provenance = {job.job_id: job.duration_profile_provenance for job in problem.jobs}
    return OptimizationApiResponse(
        schema_version=request.schema_version,
        outcome="SOLVER_RESULT",
        result_status=result.result_status,
        solver_status=result.solver_status,
        data_snapshot_at=result.data_snapshot_at,
        horizon={"starts_at": result.horizon.starts_at, "ends_at": result.horizon.ends_at},
        assignments=[
            OptimizationAssignment(
                job_id=item.job_id,
                resource_id=item.resource_id,
                starts_at=item.starts_at,
                ends_at=item.ends_at,
                duration_profile_id=item.duration_profile_id,
                duration_profile_version=item.duration_profile_version,
                duration_provenance=provenance[item.job_id] if request.schema_version == "1.1" else None,
            )
            for item in result.assignments
        ],
        unassigned_jobs=[OptimizationUnassignedJob(job_id=item.job_id, reason=item.reason)
                         for item in result.unassigned_jobs],
        excluded_jobs=_excluded_jobs_from_result(result),
        objective_value=result.objective_value,
        objective_configuration=_objective_config(request),
        objective_stages=[
            OptimizationObjectiveStage(
                stage=item.stage,
                requested=item.requested,
                solver_status=item.solver_status,
                objective_value=item.objective_value,
                best_bound=item.best_bound,
                elapsed_ms=item.elapsed_ms,
                model_validation_ms=item.model_validation_ms,
                remaining_budget_ms=item.remaining_budget_ms,
                skipped_reason=item.skipped_reason,
            )
            for item in result.objective_stages
        ],
        lexicographic_optimality_established=result.lexicographic_optimality_established,
        objective_metrics=OptimizationObjectiveMetrics(**result.objective_metrics),
        solver_configuration=_effective_config(config),
        solver_metadata=OptimizationSolverMetadata(
            ortools_version=result.metadata.ortools_version,
            configured_limit_ms=result.metadata.configured_limit_ms,
            request_elapsed_ms=result.metadata.elapsed_ms,
            elapsed_ms=result.metadata.elapsed_ms,
            solver_elapsed_ms=result.metadata.solver_elapsed_ms,
            model_build_elapsed_ms=result.metadata.model_build_elapsed_ms,
            model_validation_elapsed_ms=result.metadata.model_validation_elapsed_ms,
            validation_elapsed_ms=result.metadata.validation_elapsed_ms,
            snapshot_preparation_ms=result.metadata.snapshot_preparation_ms,
            num_search_workers=result.metadata.num_search_workers,
            random_seed=result.metadata.random_seed,
            max_jobs=result.metadata.max_jobs,
            input_provenance=problem.input_provenance,
        ),
        unresolved_constraints=list(result.unresolved_constraints),
        validation=OptimizationValidationResult(
            status="VALID",
            findings=[
                OptimizationValidationFinding(
                    code=item.code,
                    message=item.message,
                    job_id=item.job_id,
                    resource_id=item.resource_id,
                )
                for item in result.validation.findings
            ],
        ),
    )


def _excluded_jobs_from_result(result) -> list[OptimizationExcludedJob]:
    return [
        OptimizationExcludedJob(
            job_id=item.job_id,
            reasons=list(item.reasons),
            validation_status=item.validation_status,
        )
        for item in result.excluded_jobs
    ]


def create_optimization_response(request: OptimizationApiRequest) -> OptimizationApiResponse:
    """Load one authoritative snapshot, close it, then solve and validate."""

    started = time.perf_counter()
    config = _solver_config(request)
    eligibility_request = EligibilityRequest(
        job_ids=request.job_ids,
        starts_at=request.horizon.starts_at,
        ends_at=request.horizon.ends_at,
    )

    # This context owns the sole operational-data transaction. It exits before
    # any CP-SAT code is invoked, including the no-eligible short-circuit.
    with read_only_repeatable_read_session() as db:
        problem = build_validated_optimization_problem(db, eligibility_request)
        _validate_snapshot_size(problem, config)
        state = None
        if get_settings().academic_demo and not get_settings().evaluator_access and len(request.job_ids) == 1 and request.schema_version == "1.1":
            check_identity(db)
            state = snapshot(db, problem)

    if not problem.jobs:
        return _no_eligible_response(
            request, config, problem, elapsed_ms=(time.perf_counter() - started) * 1000
        )

    result = solve_cp_sat(problem, config)
    response = _solver_response(request, config, result, problem)
    if state and response.assignments and response.validation.status == "VALID":
        response._approval = seal(dict(request=request.model_dump(mode="json"), state=state,
            assignment=response.assignments[0].model_dump(mode="json"),
            snapshot_at=response.data_snapshot_at.isoformat(), solver_status=response.solver_status))
    return response

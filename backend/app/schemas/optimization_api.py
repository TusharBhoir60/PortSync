from datetime import timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PrivateAttr, StrictInt, field_validator, model_validator

API_SCHEMA_VERSION = "1.0"
MAX_OPTIMIZATION_JOB_IDS = 32
MAX_OPTIMIZATION_HORIZON = timedelta(days=7)
DEFAULT_OPTIMIZATION_BUDGET_SECONDS = 2.0
MAX_OPTIMIZATION_BUDGET_SECONDS = 5.0


class OptimizationHorizon(BaseModel):
    model_config = ConfigDict(extra="forbid")

    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def validate_bounds(self) -> "OptimizationHorizon":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        if self.ends_at - self.starts_at > MAX_OPTIMIZATION_HORIZON:
            raise ValueError("horizon must not exceed seven days")
        return self


class OptimizationSolverConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_time_seconds: float = Field(
        default=DEFAULT_OPTIMIZATION_BUDGET_SECONDS,
        gt=0,
        le=MAX_OPTIMIZATION_BUDGET_SECONDS,
    )
    max_jobs: int = Field(default=MAX_OPTIMIZATION_JOB_IDS, ge=1, le=MAX_OPTIMIZATION_JOB_IDS, strict=True)
    random_seed: int = Field(default=0, ge=0, le=(1 << 31) - 1, strict=True)
    num_search_workers: int = Field(default=1, ge=1, le=8, strict=True)

    @field_validator("max_time_seconds", mode="before")
    @classmethod
    def require_json_number(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("max_time_seconds must be a JSON number")
        return float(value)


class OptimizationObjectiveConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary: Literal["MINIMIZE_UNASSIGNED_JOBS"]
    minimize_resource_idle_time: bool = Field(default=False, strict=True)


class OptimizationObjectiveResponseConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary: Literal["MINIMIZE_UNASSIGNED_JOBS"]
    soft_deadline_policy: None = None
    minimize_resource_idle_time: bool


class OptimizationApiRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0", "1.1"]
    job_ids: list[StrictInt] = Field(min_length=1, max_length=MAX_OPTIMIZATION_JOB_IDS)
    horizon: OptimizationHorizon
    solver_configuration: OptimizationSolverConfiguration
    objective_configuration: OptimizationObjectiveConfiguration

    @model_validator(mode="after")
    def validate_request(self) -> "OptimizationApiRequest":
        if any(job_id <= 0 for job_id in self.job_ids):
            raise ValueError("job_ids must contain positive integers")
        if len(set(self.job_ids)) != len(self.job_ids):
            raise ValueError("job_ids must be unique")
        if len(self.job_ids) > self.solver_configuration.max_jobs:
            raise ValueError("job_ids count must not exceed solver_configuration.max_jobs")
        return self


class OptimizationAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: int
    resource_id: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    duration_profile_id: int
    duration_provenance: Literal["MEASURED", "APPROVED_STUDY", "SYNTHETIC"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    duration_profile_version: int


class OptimizationUnassignedJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: int
    reason: str


class OptimizationExcludedJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: int
    reasons: list[str]
    validation_status: Literal["INELIGIBLE", "INDETERMINATE", "UNSUPPORTED"]


class OptimizationObjectiveStage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: Literal[
        "MINIMIZE_UNASSIGNED_JOBS",
        "MINIMIZE_TOTAL_TARDINESS",
        "MINIMIZE_RESOURCE_IDLE_TIME",
    ]
    requested: bool
    solver_status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"] | None
    objective_value: int | None
    best_bound: int | float | None
    elapsed_ms: float | None
    model_validation_ms: float | None
    remaining_budget_ms: float | None
    skipped_reason: str | None


class OptimizationObjectiveMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    eligible_job_count: int | None
    assigned_count: int | None
    unassigned_count: int | None
    total_tardiness_seconds: int | None
    tardiness_objective_value: int | None
    resource_idle_time_value: int | float | None
    objective_bound: int | float | None
    primary_objective_bound: int | float | None
    deadline_objective_policy: str | None
    deadline_policy_approval_reference: str | None
    deadline_policy_approval_verified: Literal[False]


class OptimizationSolverMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ortools_version: str
    configured_limit_ms: int
    request_elapsed_ms: float = Field(
        ge=0,
        description="Route handler duration after authentication and request validation, excluding response serialization and network delivery.",
    )
    elapsed_ms: float = Field(ge=0, description="Elapsed time inside the CP-SAT service, including model construction and result validation.")
    solver_elapsed_ms: float = Field(ge=0, description="Sum of CP-SAT search-call durations across requested objective stages.")
    model_build_elapsed_ms: float
    model_validation_elapsed_ms: float
    validation_elapsed_ms: float
    snapshot_preparation_ms: float | None
    num_search_workers: int = Field(ge=1, le=8)
    random_seed: int = Field(ge=0, le=(1 << 31) - 1)
    max_jobs: int = Field(ge=1, le=MAX_OPTIMIZATION_JOB_IDS)
    input_provenance: Literal["OPERATIONAL_SNAPSHOT", "ACADEMIC_SNAPSHOT"]


class OptimizationValidationFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    job_id: int | None
    resource_id: str | None


class OptimizationValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["VALID", "NOT_RUN"]
    findings: list[OptimizationValidationFinding]


class OptimizationApiResponse(BaseModel):
    _approval: str | None = PrivateAttr(default=None)
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0", "1.1"] = API_SCHEMA_VERSION
    outcome: Literal["SOLVER_RESULT", "NO_ELIGIBLE_JOBS"]
    result_status: Literal["PROPOSAL", "NO_SOLUTION", "NO_ELIGIBLE_JOBS"]
    solver_status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "NOT_RUN"]
    execution_feasibility: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"
    data_snapshot_at: AwareDatetime
    horizon: OptimizationHorizon
    assignments: list[OptimizationAssignment]
    unassigned_jobs: list[OptimizationUnassignedJob]
    excluded_jobs: list[OptimizationExcludedJob]
    objective_value: int | None
    objective_configuration: OptimizationObjectiveResponseConfiguration
    objective_stages: list[OptimizationObjectiveStage]
    lexicographic_optimality_established: bool
    objective_metrics: OptimizationObjectiveMetrics
    solver_configuration: OptimizationSolverConfiguration
    solver_metadata: OptimizationSolverMetadata
    unresolved_constraints: list[str]
    validation: OptimizationValidationResult

    @model_validator(mode="after")
    def validate_outcome(self) -> "OptimizationApiResponse":
        if self.outcome == "NO_ELIGIBLE_JOBS":
            if (
                self.result_status != "NO_ELIGIBLE_JOBS"
                or self.solver_status != "NOT_RUN"
                or self.assignments
                or self.unassigned_jobs
                or not self.excluded_jobs
                or self.objective_stages
                or self.lexicographic_optimality_established
                or self.objective_metrics.eligible_job_count != 0
                or self.objective_metrics.assigned_count != 0
                or self.objective_metrics.unassigned_count != 0
                or self.validation.status != "NOT_RUN"
            ):
                raise ValueError("NO_ELIGIBLE_JOBS response cannot claim a solver result")
            return self

        if self.validation.status != "VALID":
            raise ValueError("solver responses must pass independent proposal validation")
        if self.result_status == "PROPOSAL" and self.solver_status not in {"OPTIMAL", "FEASIBLE"}:
            raise ValueError("proposal status requires an optimal or feasible incumbent")
        if self.result_status == "NO_SOLUTION" and self.solver_status not in {"INFEASIBLE", "UNKNOWN"}:
            raise ValueError("no-solution status must preserve infeasible or unknown solver status")
        return self

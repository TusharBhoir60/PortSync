from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.operational_validation import ValidationFinding

ScheduleStatus = Literal["ORDERED", "PARTIAL", "NO_ELIGIBLE_JOBS"]
SchedulingValidationStatus = Literal["VALID", "INVALID", "INDETERMINATE", "NOT_RUN"]


class EdfScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_ids: list[int] = Field(max_length=100)

    @model_validator(mode="after")
    def validate_unique_job_ids(self) -> "EdfScheduleRequest":
        if any(job_id <= 0 for job_id in self.job_ids):
            raise ValueError("job_ids must be positive")
        if len(set(self.job_ids)) != len(self.job_ids):
            raise ValueError("job_ids must not contain duplicates")
        return self


class ScheduleExplanation(BaseModel):
    code: str
    message: str


class EdfOrderedJob(BaseModel):
    job_id: int
    rank: int = Field(ge=1)
    deadline_at: AwareDatetime
    tie_break_key: int
    inclusion_reasons: list[ScheduleExplanation]
    ordering_reason: str
    tie_break_reason: str | None
    validation_findings: list[ValidationFinding]


class ExcludedJobReason(BaseModel):
    code: str
    reason: str


class EdfExcludedJob(BaseModel):
    job_id: int
    reasons: list[ExcludedJobReason]
    validation_findings: list[ValidationFinding] = Field(default_factory=list)


class SchedulingAssessment(BaseModel):
    priority_ordering: Literal["GENERATED", "NOT_GENERATED"]
    operational_validation: Literal["PASSED", "FAILED", "INCOMPLETE", "NOT_RUN"]
    execution_feasibility: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"


class UnresolvedSchedulingConstraint(BaseModel):
    code: str
    status: Literal["UNRESOLVED", "NON_BLOCKING_FOR_PRIORITY_ORDERING"] = "UNRESOLVED"
    explanation: str
    affected_job_ids: list[int] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class EdfScheduleResponse(BaseModel):
    algorithm: Literal["EDF"] = "EDF"
    algorithm_version: str
    status: ScheduleStatus
    execution_feasibility: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"
    validation_status: SchedulingValidationStatus
    assessment: SchedulingAssessment
    ordered_jobs: list[EdfOrderedJob]
    excluded_jobs: list[EdfExcludedJob]
    validation_findings: list[ValidationFinding]
    validation_not_assessed: list[str]
    unresolved_constraints: list[UnresolvedSchedulingConstraint]
    data_snapshot_at: AwareDatetime | None
    tie_breaker: str
    assumptions: list[str]

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Severity = Literal["ERROR", "WARNING", "INFO"]
ValidationStatus = Literal["VALID", "INVALID", "INDETERMINATE"]


class YardAssignmentCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    container_id: str = Field(min_length=1, max_length=64)
    yard_slot_id: str = Field(min_length=1, max_length=64)


class ReservationCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_id: str = Field(min_length=1, max_length=64)
    job_id: int | None = Field(default=None, gt=0)
    visit_id: int | None = Field(default=None, gt=0)
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def validate_owner_and_period(self) -> "ReservationCandidate":
        if (self.job_id is None) == (self.visit_id is None):
            raise ValueError("exactly one of job_id or visit_id is required")
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        return self


class DispatchCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    container_id: str = Field(min_length=1, max_length=64)
    mode: Literal["RAIL", "ROAD"]
    bay_id: str | None = Field(default=None, min_length=1, max_length=64)


class OperationalValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_ids: list[str] = Field(default_factory=list, max_length=100)
    visit_ids: list[int] = Field(default_factory=list, max_length=100)
    container_ids: list[str] = Field(default_factory=list, max_length=100)
    job_ids: list[int] = Field(default_factory=list, max_length=100)
    yard_assignments: list[YardAssignmentCandidate] = Field(default_factory=list, max_length=100)
    reservations: list[ReservationCandidate] = Field(default_factory=list, max_length=100)
    dispatches: list[DispatchCandidate] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_bounded_nonempty_request(self) -> "OperationalValidationRequest":
        count = sum(
            len(getattr(self, name))
            for name in (
                "resource_ids", "visit_ids", "container_ids", "job_ids",
                "yard_assignments", "reservations", "dispatches",
            )
        )
        if count == 0:
            raise ValueError("at least one operational record or proposed assignment is required")
        if count > 100:
            raise ValueError("at most 100 items may be validated in one request")
        return self


class ValidationFinding(BaseModel):
    code: str
    severity: Severity
    entity_type: str
    entity_id: str
    message: str
    constraint: str
    suggested_correction: str | None = None


class OperationalValidationResponse(BaseModel):
    valid: bool | None
    status: ValidationStatus
    findings: list[ValidationFinding]
    not_assessed: list[str]
    assessed_rules: list[str]

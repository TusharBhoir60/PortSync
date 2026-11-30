from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Code = str
CodeField = Field(min_length=1, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")


class CapabilityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code = CodeField
    description: str = Field(min_length=1, max_length=500)


class CapabilityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str | None = Field(default=None, min_length=1, max_length=500)
    active: bool | None = None

    @model_validator(mode="after")
    def has_change(self):
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        return self


class CapabilityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    description: str
    active: bool


class ResourceCapabilityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capability_id: int = Field(gt=0)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    source: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def valid_period(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        return self


class ResourceCapabilityRead(BaseModel):
    id: int
    resource_id: str
    capability_id: int
    capability_code: str
    starts_at: datetime
    ends_at: datetime
    source: str
    status: Literal["ACTIVE", "REVOKED"]


class JobResourceRequirementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role_code: Code = CodeField
    operation_code: Code = CodeField
    capability_id: int = Field(gt=0)


class JobResourceRequirementRead(BaseModel):
    id: int
    job_id: int
    role_code: str
    operation_code: str
    capability_id: int
    capability_code: str


class DurationProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_code: Code = CodeField
    role_code: Code = CodeField
    capability_id: int = Field(gt=0)
    duration_value: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    duration_unit: Literal["SECOND", "MINUTE"]
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    provenance_type: Literal["MEASURED", "APPROVED_STUDY", "SYNTHETIC", "OTHER"]
    source: str = Field(min_length=1, max_length=500)
    source_reference: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def valid_period(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        return self


class DurationProfileRead(BaseModel):
    id: int
    operation_code: str
    role_code: str
    capability_id: int
    capability_code: str
    version: int
    duration_value: Decimal
    duration_unit: Literal["SECOND", "MINUTE"]
    starts_at: datetime
    ends_at: datetime
    provenance_type: Literal["MEASURED", "APPROVED_STUDY", "SYNTHETIC", "OTHER"]
    source: str
    source_reference: str | None
    approval_status: Literal["DRAFT", "APPROVED", "REVOKED"]
    created_by: int
    created_at: datetime
    approved_by: int | None
    approved_at: datetime | None
    revoked_by: int | None
    revoked_at: datetime | None


class ResourceAvailabilityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    kind: Literal["AVAILABLE", "MAINTENANCE", "UNAVAILABLE"]
    source: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def valid_period(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        return self


class ResourceAvailabilityRead(BaseModel):
    id: int
    resource_id: str
    starts_at: datetime
    ends_at: datetime
    kind: Literal["AVAILABLE", "MAINTENANCE", "UNAVAILABLE"]
    source: str
    status: Literal["ACTIVE", "CANCELLED"]
    created_by: int
    created_at: datetime
    cancelled_by: int | None
    cancelled_at: datetime | None


class EligibilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_ids: list[int] = Field(min_length=1, max_length=100)
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def valid_request(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        if any(job_id <= 0 for job_id in self.job_ids):
            raise ValueError("job_ids must be positive")
        if len(set(self.job_ids)) != len(self.job_ids):
            raise ValueError("job_ids must be unique")
        return self


class EligibilityItem(BaseModel):
    job_id: int
    status: Literal["ELIGIBLE", "INELIGIBLE", "INDETERMINATE"]
    reasons: list[str]
    requirement_role_count: int
    candidate_resource_ids: list[str]
    duration_profile_id: int | None
    duration_profile_version: int | None


class EligibilityResponse(BaseModel):
    data_snapshot_at: AwareDatetime
    horizon_starts_at: AwareDatetime
    horizon_ends_at: AwareDatetime
    items: list[EligibilityItem]

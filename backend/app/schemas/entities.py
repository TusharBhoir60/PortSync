from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
import re
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import ORMModel

UserRole = Literal["ADMIN", "PORT_OPERATOR", "EQUIPMENT_OPERATOR", "YARD_OPERATOR", "CUSTOMS_DISPATCH"]
AccountStatus = Literal["PENDING", "ACTIVE", "REJECTED", "DISABLED"]
ResourceType = Literal["BERTH", "CRANE", "TRUCK", "RAIL_BAY", "GATE"]
ResourceStatus = Literal["AVAILABLE", "RESERVED", "OCCUPIED", "OPERATING", "RELEASED", "FAULT", "MAINTENANCE", "OFFLINE"]
VisitStatus = Literal["APPROACHING", "WAITING", "DOCKED", "OPERATING", "COMPLETED", "CANCELLED"]
ContainerStatus = Literal["WAITING", "ALLOCATED", "MOVING", "STORED", "DISPATCHED"]
ClearanceStatus = Literal["PENDING", "CLEARED", "HELD"]
JobStatus = Literal["PENDING", "PLANNED", "ACTIVE", "HELD", "COMPLETED", "CANCELLED"]
PlanStatus = Literal["PROPOSED", "APPROVED", "REJECTED", "STALE"]
ReservationStatus = Literal["PROPOSED", "ACTIVE", "COMPLETED", "CANCELLED"]
DispatchMode = Literal["RAIL", "ROAD"]
DispatchStatus = Literal["PENDING", "DISPATCHED", "CANCELLED"]
CommandAction = Literal["OPEN", "CLOSE"]
CommandStatus = Literal["PENDING", "SENT", "ACKED", "FAILED", "EXPIRED"]
TaskType = Literal["PLAN", "SIMULATION"]
TaskStatus = Literal["QUEUED", "RUNNING", "DONE", "FAILED"]


_EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$"
)


def normalize_email(value: str) -> str:
    normalized = value.strip().lower()
    local, separator, domain = normalized.partition("@")
    if (
        not separator
        or len(normalized) > 320
        or not _EMAIL_PATTERN.fullmatch(normalized)
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
        or len(local) > 64
        or len(domain) > 253
    ):
        raise ValueError("email address is invalid")
    return normalized


class RegistrationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)
    password_confirmation: str = Field(min_length=12, max_length=128)

    @model_validator(mode="after")
    def validate_registration(self) -> "RegistrationCreate":
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("name must not be blank")
        self.email = normalize_email(self.email)
        if self.password != self.password_confirmation:
            raise ValueError("password confirmation does not match")
        return self


class RegistrationPendingResponse(BaseModel):
    message: str
    account_status: Literal["PENDING"] = "PENDING"


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)
    role: UserRole

    @model_validator(mode="after")
    def validate_email_shape(self) -> "UserCreate":
        self.email = normalize_email(self.email)
        return self


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    role: UserRole | None = None
    password: str | None = Field(default=None, min_length=12, max_length=128)

    @model_validator(mode="after")
    def require_field(self) -> "UserUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        if "role" in self.model_fields_set and self.role is None:
            raise ValueError("role cannot be null")
        return self


class UserApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: UserRole


class UserRead(ORMModel):
    id: int
    name: str
    email: str
    role: UserRole | None
    active: bool
    account_status: AccountStatus


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class CurrentUserRead(BaseModel):
    """Minimal authenticated identity returned to the frontend."""

    id: int
    name: str
    role: UserRole
    evaluation_mvp: bool = False


class ResourceCreate(BaseModel):
    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    type: ResourceType
    status: ResourceStatus = "AVAILABLE"
    health_pct: Decimal | None = Field(default=None, ge=0, le=100)
    fuel_pct: Decimal | None = Field(default=None, ge=0, le=100)
    position: dict[str, Any] | None = None


class ResourceUpdate(BaseModel):
    status: ResourceStatus | None = None
    health_pct: Decimal | None = Field(default=None, ge=0, le=100)
    fuel_pct: Decimal | None = Field(default=None, ge=0, le=100)
    position: dict[str, Any] | None = None

    @model_validator(mode="after")
    def require_field(self) -> "ResourceUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        return self


class ResourceRead(ORMModel):
    id: str
    type: ResourceType
    status: ResourceStatus
    health_pct: Decimal | None
    fuel_pct: Decimal | None
    position: dict[str, Any] | None
    version: int


class VesselCreate(BaseModel):
    imo: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)


class VesselUpdate(BaseModel):
    imo: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_patch(self) -> "VesselUpdate":
        if not self.model_fields_set or any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("at least one non-null field is required")
        return self


class VesselRead(ORMModel):
    id: int
    imo: str
    name: str


class VesselVisitCreate(BaseModel):
    vessel_id: int
    eta: AwareDatetime
    ata: AwareDatetime | None = None
    departed_at: AwareDatetime | None = None
    cargo_type: str | None = None
    status: VisitStatus = "APPROACHING"


class VesselVisitUpdate(BaseModel):
    vessel_id: int | None = None
    eta: AwareDatetime | None = None
    ata: AwareDatetime | None = None
    departed_at: AwareDatetime | None = None
    cargo_type: str | None = Field(default=None, max_length=100)
    status: VisitStatus | None = None

    @model_validator(mode="after")
    def require_field(self) -> "VesselVisitUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        if "vessel_id" in self.model_fields_set and self.vessel_id is None:
            raise ValueError("vessel_id cannot be null")
        if "eta" in self.model_fields_set and self.eta is None:
            raise ValueError("eta cannot be null")
        return self


class VesselVisitRead(ORMModel):
    id: int
    vessel_id: int
    eta: datetime
    ata: datetime | None
    departed_at: datetime | None
    cargo_type: str | None
    status: VisitStatus
    version: int


class YardSlotCreate(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    block: str = Field(min_length=1, max_length=64)
    position: dict[str, Any] | None = None
    capacity: int = Field(default=1, gt=0)


class YardSlotUpdate(BaseModel):
    block: str | None = Field(default=None, min_length=1, max_length=64)
    position: dict[str, Any] | None = None
    capacity: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def require_field(self) -> "YardSlotUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        if "block" in self.model_fields_set and self.block is None:
            raise ValueError("block cannot be null")
        if "capacity" in self.model_fields_set and self.capacity is None:
            raise ValueError("capacity cannot be null")
        return self


class YardSlotRead(ORMModel):
    id: str
    block: str
    position: dict[str, Any] | None
    capacity: int
    occupied: int


class ContainerCreate(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    visit_id: int | None = None
    type: str = Field(min_length=1, max_length=50)
    size_ft: int = Field(gt=0)
    weight_kg: Decimal = Field(ge=0)
    cargo_category: str | None = None
    origin: str | None = None
    destination: str | None = None
    yard_slot_id: str | None = None
    status: ContainerStatus = "WAITING"
    clearance: ClearanceStatus = "PENDING"


class ContainerUpdate(BaseModel):
    visit_id: int | None = None
    type: str | None = Field(default=None, min_length=1, max_length=50)
    size_ft: int | None = Field(default=None, gt=0)
    weight_kg: Decimal | None = Field(default=None, ge=0)
    cargo_category: str | None = None
    origin: str | None = None
    destination: str | None = None
    yard_slot_id: str | None = None
    status: ContainerStatus | None = None
    clearance: ClearanceStatus | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> "ContainerUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("type", "size_ft", "weight_kg", "status", "clearance"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ContainerRead(ORMModel):
    id: str
    visit_id: int | None
    type: str
    size_ft: int
    weight_kg: Decimal
    cargo_category: str | None
    origin: str | None
    destination: str | None
    yard_slot_id: str | None
    status: ContainerStatus
    clearance: ClearanceStatus
    version: int


class JobCreate(BaseModel):
    container_id: str
    origin: str = Field(min_length=1, max_length=200)
    destination: str = Field(min_length=1, max_length=200)
    release_at: AwareDatetime
    deadline_at: AwareDatetime
    status: JobStatus = "PENDING"

    @model_validator(mode="after")
    def check_deadline(self) -> "JobCreate":
        if self.deadline_at <= self.release_at:
            raise ValueError("deadline_at must be later than release_at")
        return self


class JobUpdate(BaseModel):
    container_id: str | None = None
    origin: str | None = Field(default=None, min_length=1, max_length=200)
    destination: str | None = Field(default=None, min_length=1, max_length=200)
    release_at: AwareDatetime | None = None
    deadline_at: AwareDatetime | None = None
    ready_at: AwareDatetime | None = None
    completed_at: AwareDatetime | None = None
    status: JobStatus | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> "JobUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("container_id", "origin", "destination", "release_at", "deadline_at", "status"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.release_at and self.deadline_at and self.deadline_at <= self.release_at:
            raise ValueError("deadline_at must be later than release_at")
        return self


class JobRead(ORMModel):
    id: int
    container_id: str
    origin: str
    destination: str
    release_at: datetime
    deadline_at: datetime
    ready_at: datetime | None
    completed_at: datetime | None
    status: JobStatus
    version: int


class PlanRead(ORMModel):
    id: int
    method: Literal["EDF", "CP_SAT"]
    objective: Decimal | None
    details: dict[str, Any]
    state_versions: dict[str, Any]
    status: PlanStatus
    created_at: datetime
    decided_by: int | None
    decided_at: datetime | None


class ReservationRead(ORMModel):
    id: int
    plan_id: int
    job_id: int | None
    visit_id: int | None
    resource_id: str
    period: Any
    status: ReservationStatus


class DispatchCreate(BaseModel):
    container_id: str
    mode: DispatchMode
    bay_id: str | None = None
    destination: str = Field(min_length=1, max_length=200)
    planned_at: AwareDatetime
    actual_at: AwareDatetime | None = None
    status: DispatchStatus = "PENDING"


class DispatchUpdate(BaseModel):
    container_id: str | None = None
    mode: DispatchMode | None = None
    bay_id: str | None = None
    destination: str | None = Field(default=None, min_length=1, max_length=200)
    planned_at: AwareDatetime | None = None
    actual_at: AwareDatetime | None = None
    status: DispatchStatus | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> "DispatchUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in ("container_id", "mode", "destination", "planned_at", "status"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class DispatchRead(ORMModel):
    id: int
    container_id: str
    mode: DispatchMode
    bay_id: str | None
    destination: str
    planned_at: datetime
    actual_at: datetime | None
    status: DispatchStatus


class CompatibilityRead(ORMModel):
    resource_a: str
    resource_b: str
    limits: dict[str, Any]


class CommandRead(ORMModel):
    id: UUID
    target_id: str
    action: CommandAction
    status: CommandStatus
    created_by: int
    created_at: datetime
    expires_at: datetime
    acked_at: datetime | None


class EventRead(ORMModel):
    id: int
    entity_type: str
    entity_id: str
    type: str
    actor_id: int | None
    occurred_at: datetime
    details: dict[str, Any]


class TelemetryRead(ORMModel):
    device_id: str
    seq: int
    ts: datetime
    resource_id: str
    metric: str
    value: Any
    unit: str
    source: Literal["real", "synthetic"]


class TaskRead(ORMModel):
    id: int
    type: TaskType
    payload: dict[str, Any]
    status: TaskStatus
    attempts: int
    result: dict[str, Any] | None
    idempotency_key: str | None
    created_at: datetime
    started_at: datetime | None


class SimulationRunRead(ORMModel):
    id: int
    scenario: str
    seed: int
    input: dict[str, Any]
    results: dict[str, Any] | None
    status: TaskStatus
    created_by: int
    created_at: datetime

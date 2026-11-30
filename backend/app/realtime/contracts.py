from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.entities import ResourceStatus, ResourceType


class ResourceStateDelta(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    status: ResourceStatus | None = None
    health_pct: float | None = Field(default=None, ge=0, le=100)
    fuel_pct: float | None = Field(default=None, ge=0, le=100)
    position: dict[str, Any] | None = None

    @model_validator(mode="after")
    def require_changed_field(self) -> "ResourceStateDelta":
        if not self.model_fields_set:
            raise ValueError("resource state event must contain at least one changed field")
        return self


class ResourceStateData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_id: str = Field(min_length=1, max_length=64)
    resource_type: ResourceType
    version: int = Field(ge=1)
    state: ResourceStateDelta


class ResourceStateEvent(BaseModel):
    """Versioned notification envelope; data remains a PostgreSQL-backed snapshot delta."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["resource.updated"]
    schema_version: Literal[1]
    event_id: UUID
    ts: AwareDatetime
    data: ResourceStateData

    @classmethod
    def create(
        cls,
        *,
        resource_id: str,
        resource_type: str,
        version: int,
        state: dict[str, Any],
        ts: datetime,
    ) -> "ResourceStateEvent":
        return cls(
            type="resource.updated",
            schema_version=1,
            event_id=uuid4(),
            ts=ts,
            data=ResourceStateData(
                resource_id=resource_id,
                resource_type=resource_type,
                version=version,
                state=ResourceStateDelta(**state),
            ),
        )

    def serialize(self) -> str:
        return self.model_dump_json(exclude_unset=True)

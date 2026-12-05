from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint, JSONB, TSTZRANGE, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IS NULL OR role IN ('ADMIN','PORT_OPERATOR','EQUIPMENT_OPERATOR','YARD_OPERATOR','CUSTOMS_DISPATCH')",
            name="ck_users_role",
        ),
        CheckConstraint(
            "account_status IN ('PENDING','ACTIVE','REJECTED','DISABLED')",
            name="ck_users_account_status",
        ),
        CheckConstraint(
            "(account_status = 'ACTIVE') = active",
            name="ck_users_active_matches_account_status",
        ),
        CheckConstraint(
            "account_status <> 'ACTIVE' OR role IS NOT NULL",
            name="ck_active_users_have_role",
        ),
        Index("ix_users_account_status_id", "account_status", "id"),
        Index("uq_users_normalized_email", text("lower(btrim(email))"), unique=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    account_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="ACTIVE")

    decided_plans: Mapped[list[Plan]] = relationship(back_populates="decided_by_user")
    created_commands: Mapped[list[Command]] = relationship(back_populates="created_by_user")
    events: Mapped[list[Event]] = relationship(back_populates="actor")
    simulation_runs: Mapped[list[SimulationRun]] = relationship(back_populates="created_by_user")


class Vessel(Base):
    __tablename__ = "vessels"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    imo: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)

    visits: Mapped[list[VesselVisit]] = relationship(back_populates="vessel")


class VesselVisit(Base):
    __tablename__ = "vessel_visits"
    __table_args__ = (
        CheckConstraint(
            "departed_at IS NULL OR (ata IS NOT NULL AND departed_at >= ata)",
            name="ck_vessel_visits_departure_after_arrival",
        ),
        CheckConstraint(
            "status IN ('APPROACHING','WAITING','DOCKED','OPERATING','COMPLETED','CANCELLED')",
            name="ck_vessel_visits_status",
        ),
        Index("ix_vessel_visits_status_eta", "status", "eta"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    vessel_id: Mapped[int] = mapped_column(ForeignKey("vessels.id"), nullable=False, index=True)
    eta: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ata: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cargo_type: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="APPROACHING")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    vessel: Mapped[Vessel] = relationship(back_populates="visits")
    containers: Mapped[list[Container]] = relationship(back_populates="visit")
    reservations: Mapped[list[Reservation]] = relationship(back_populates="visit")


class Resource(Base):
    __tablename__ = "resources"
    __table_args__ = (
        CheckConstraint("type IN ('BERTH','CRANE','TRUCK','RAIL_BAY','GATE')", name="ck_resources_type"),
        CheckConstraint(
            "status IN ('AVAILABLE','RESERVED','OCCUPIED','OPERATING','RELEASED','FAULT','MAINTENANCE','OFFLINE')",
            name="ck_resources_status",
        ),
        CheckConstraint("health_pct IS NULL OR health_pct BETWEEN 0 AND 100", name="ck_resources_health_pct"),
        CheckConstraint("fuel_pct IS NULL OR fuel_pct BETWEEN 0 AND 100", name="ck_resources_fuel_pct"),
        CheckConstraint("version > 0", name="ck_resources_version_positive"),
        Index("ix_resources_type_status", "type", "status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="AVAILABLE")
    health_pct: Mapped[Decimal | None] = mapped_column(Numeric)
    fuel_pct: Mapped[Decimal | None] = mapped_column(Numeric)
    position: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    reservations: Mapped[list[Reservation]] = relationship(back_populates="resource")
    targeted_commands: Mapped[list[Command]] = relationship(back_populates="target")
    telemetry: Mapped[list[Telemetry]] = relationship(back_populates="resource")
    compatibility_from: Mapped[list[Compatibility]] = relationship(
        back_populates="resource_a_obj", foreign_keys="Compatibility.resource_a"
    )
    compatibility_to: Mapped[list[Compatibility]] = relationship(
        back_populates="resource_b_obj", foreign_keys="Compatibility.resource_b"
    )
    dispatch_bays: Mapped[list[Dispatch]] = relationship(back_populates="bay")
    capabilities: Mapped[list[ResourceCapability]] = relationship(back_populates="resource")
    availability_windows: Mapped[list[ResourceAvailabilityWindow]] = relationship(back_populates="resource")


class Capability(Base):
    __tablename__ = "capabilities"
    __table_args__ = (
        CheckConstraint("code = upper(code) AND length(code) > 0", name="ck_capabilities_code_upper_nonempty"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))

    resource_links: Mapped[list[ResourceCapability]] = relationship(back_populates="capability")
    job_requirements: Mapped[list[JobResourceRequirement]] = relationship(back_populates="capability")
    duration_profiles: Mapped[list[DurationProfile]] = relationship(back_populates="capability")


class ResourceCapability(Base):
    __tablename__ = "resource_capabilities"
    __table_args__ = (
        CheckConstraint(
            "NOT isempty(effective_period) AND NOT lower_inf(effective_period) AND "
            "NOT upper_inf(effective_period) AND lower_inc(effective_period) AND NOT upper_inc(effective_period)",
            name="ck_resource_capabilities_period_half_open_finite",
        ),
        ExcludeConstraint(
            ("resource_id", "="), ("capability_id", "="), ("effective_period", "&&"),
            where=text("status = 'ACTIVE'"),
            using="gist", name="resource_capabilities_no_overlap",
        ),
        CheckConstraint("status IN ('ACTIVE','REVOKED')", name="ck_resource_capability_status"),
        Index("ix_resource_capabilities_resource", "resource_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources.id", ondelete="RESTRICT"), nullable=False)
    capability_id: Mapped[int] = mapped_column(ForeignKey("capabilities.id", ondelete="RESTRICT"), nullable=False)
    effective_period: Mapped[Any] = mapped_column(TSTZRANGE, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="ACTIVE")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    revoked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    resource: Mapped[Resource] = relationship(back_populates="capabilities")
    capability: Mapped[Capability] = relationship(back_populates="resource_links")


class ResourceAvailabilityWindow(Base):
    __tablename__ = "resource_availability_windows"
    __table_args__ = (
        CheckConstraint("kind IN ('AVAILABLE','MAINTENANCE','UNAVAILABLE')", name="ck_resource_availability_kind"),
        CheckConstraint(
            "NOT isempty(period) AND NOT lower_inf(period) AND NOT upper_inf(period) AND lower_inc(period) AND NOT upper_inc(period)",
            name="ck_resource_availability_period_half_open_finite",
        ),
        ExcludeConstraint(
            ("resource_id", "="), ("period", "&&"), where=text("status = 'ACTIVE'"),
            using="gist", name="resource_availability_windows_no_overlap",
        ),
        CheckConstraint("status IN ('ACTIVE','CANCELLED')", name="ck_resource_availability_status"),
        Index("ix_resource_availability_resource_period", "resource_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources.id", ondelete="RESTRICT"), nullable=False)
    period: Mapped[Any] = mapped_column(TSTZRANGE, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="ACTIVE")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    cancelled_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    resource: Mapped[Resource] = relationship(back_populates="availability_windows")


class Compatibility(Base):
    __tablename__ = "compatibility"
    __table_args__ = (CheckConstraint("resource_a <> resource_b", name="ck_compatibility_distinct_resources"),)

    resource_a: Mapped[str] = mapped_column(ForeignKey("resources.id"), primary_key=True)
    resource_b: Mapped[str] = mapped_column(ForeignKey("resources.id"), primary_key=True)
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))

    resource_a_obj: Mapped[Resource] = relationship(back_populates="compatibility_from", foreign_keys=[resource_a])
    resource_b_obj: Mapped[Resource] = relationship(back_populates="compatibility_to", foreign_keys=[resource_b])


class YardSlot(Base):
    __tablename__ = "yard_slots"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="ck_yard_slots_capacity_positive"),
        CheckConstraint("occupied >= 0 AND occupied <= capacity", name="ck_yard_slots_occupancy"),
        Index("ix_yard_slots_block", "block"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    block: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    occupied: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    containers: Mapped[list[Container]] = relationship(back_populates="yard_slot")


class Container(Base):
    __tablename__ = "containers"
    __table_args__ = (
        CheckConstraint("size_ft > 0", name="ck_containers_size_positive"),
        CheckConstraint("weight_kg >= 0", name="ck_containers_weight_nonnegative"),
        CheckConstraint("status IN ('WAITING','ALLOCATED','MOVING','STORED','DISPATCHED')", name="ck_containers_status"),
        CheckConstraint("clearance IN ('PENDING','CLEARED','HELD')", name="ck_containers_clearance"),
        CheckConstraint("version > 0", name="ck_containers_version_positive"),
        Index("ix_containers_status", "status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    visit_id: Mapped[int | None] = mapped_column(ForeignKey("vessel_visits.id"), index=True)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    size_ft: Mapped[int] = mapped_column(Integer, nullable=False)
    weight_kg: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    cargo_category: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str | None] = mapped_column(Text)
    destination: Mapped[str | None] = mapped_column(Text)
    yard_slot_id: Mapped[str | None] = mapped_column(ForeignKey("yard_slots.id"), index=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="WAITING")
    clearance: Mapped[str] = mapped_column(Text, nullable=False, server_default="PENDING")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    visit: Mapped[VesselVisit | None] = relationship(back_populates="containers")
    yard_slot: Mapped[YardSlot | None] = relationship(back_populates="containers")
    jobs: Mapped[list[Job]] = relationship(back_populates="container")
    dispatches: Mapped[list[Dispatch]] = relationship(back_populates="container")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("deadline_at > release_at", name="ck_jobs_deadline_after_release"),
        CheckConstraint("status IN ('PENDING','PLANNED','ACTIVE','HELD','COMPLETED','CANCELLED')", name="ck_jobs_status"),
        CheckConstraint("version > 0", name="ck_jobs_version_positive"),
        Index(
            "jobs_one_open",
            "container_id",
            unique=True,
            postgresql_where=text("status IN ('PENDING','PLANNED','ACTIVE','HELD')"),
        ),
        Index("ix_jobs_status_release", "status", "release_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    container_id: Mapped[str] = mapped_column(ForeignKey("containers.id"), nullable=False, index=True)
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    destination: Mapped[str] = mapped_column(Text, nullable=False)
    release_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PENDING")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    container: Mapped[Container] = relationship(back_populates="jobs")
    reservations: Mapped[list[Reservation]] = relationship(back_populates="job")
    resource_requirements: Mapped[list[JobResourceRequirement]] = relationship(back_populates="job")


class JobResourceRequirement(Base):
    __tablename__ = "job_resource_requirements"
    __table_args__ = (
        CheckConstraint("role_code = upper(role_code) AND length(role_code) > 0", name="ck_job_resource_requirements_role_upper_nonempty"),
        CheckConstraint("operation_code = upper(operation_code) AND length(operation_code) > 0", name="ck_job_resource_requirements_operation_upper_nonempty"),
        UniqueConstraint("job_id", "role_code", name="uq_job_resource_requirement_role"),
        Index("ix_job_resource_requirements_job", "job_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False)
    role_code: Mapped[str] = mapped_column(Text, nullable=False)
    operation_code: Mapped[str] = mapped_column(Text, nullable=False)
    capability_id: Mapped[int] = mapped_column(ForeignKey("capabilities.id", ondelete="RESTRICT"), nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))

    job: Mapped[Job] = relationship(back_populates="resource_requirements")
    capability: Mapped[Capability] = relationship(back_populates="job_requirements")


class DurationProfile(Base):
    __tablename__ = "duration_profiles"
    __table_args__ = (
        CheckConstraint("version > 0", name="ck_duration_profiles_version_positive"),
        CheckConstraint("duration_value > 0", name="ck_duration_profiles_duration_positive"),
        CheckConstraint("duration_unit IN ('SECOND','MINUTE')", name="ck_duration_profiles_duration_unit"),
        CheckConstraint("provenance_type IN ('MEASURED','APPROVED_STUDY','SYNTHETIC','OTHER')", name="ck_duration_profiles_provenance_type"),
        CheckConstraint("approval_status IN ('DRAFT','APPROVED','REVOKED')", name="ck_duration_profiles_approval_status"),
        CheckConstraint(
            "NOT isempty(effective_period) AND NOT lower_inf(effective_period) AND "
            "NOT upper_inf(effective_period) AND lower_inc(effective_period) AND NOT upper_inc(effective_period)",
            name="ck_duration_profiles_period_half_open_finite",
        ),
        UniqueConstraint("operation_code", "role_code", "capability_id", "version", name="uq_duration_profile_version"),
        ExcludeConstraint(
            ("operation_code", "="), ("role_code", "="), ("capability_id", "="), ("effective_period", "&&"),
            where=text("approval_status = 'APPROVED'"), using="gist", name="duration_profiles_approved_no_overlap",
        ),
        Index("ix_duration_profiles_lookup", "operation_code", "role_code", "capability_id", "approval_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    operation_code: Mapped[str] = mapped_column(Text, nullable=False)
    role_code: Mapped[str] = mapped_column(Text, nullable=False)
    capability_id: Mapped[int] = mapped_column(ForeignKey("capabilities.id", ondelete="RESTRICT"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_value: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    duration_unit: Mapped[str] = mapped_column(Text, nullable=False)
    effective_period: Mapped[Any] = mapped_column(TSTZRANGE, nullable=False)
    provenance_type: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_reference: Mapped[str | None] = mapped_column(Text)
    approval_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="DRAFT")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    capability: Mapped[Capability] = relationship(back_populates="duration_profiles")


class Plan(Base):
    __tablename__ = "plans"
    __table_args__ = (
        CheckConstraint("method IN ('EDF','CP_SAT')", name="ck_plans_method"),
        CheckConstraint("status IN ('PROPOSED','APPROVED','REJECTED','STALE')", name="ck_plans_status"),
        Index("uq_academic_proposal", text("(details->>'proposal_id')"), unique=True,
              postgresql_where=text("details->>'kind' = 'academic_rail_v1'")),
        Index("ix_plans_status_created_at", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    method: Mapped[str] = mapped_column(Text, nullable=False)
    objective: Mapped[Decimal | None] = mapped_column(Numeric)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    state_versions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PROPOSED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    decided_by_user: Mapped[User | None] = relationship(back_populates="decided_plans")
    reservations: Mapped[list[Reservation]] = relationship(back_populates="plan")


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        CheckConstraint("NOT isempty(period) AND NOT lower_inf(period) AND NOT upper_inf(period) AND lower_inc(period) AND NOT upper_inc(period)", name="ck_reservations_half_open_period"),
        CheckConstraint("num_nonnulls(job_id, visit_id) = 1", name="ck_reservations_one_owner"),
        CheckConstraint("status IN ('PROPOSED','ACTIVE','COMPLETED','CANCELLED')", name="ck_reservations_status"),
        UniqueConstraint("plan_id", "job_id", "visit_id", "resource_id", postgresql_nulls_not_distinct=True, name="reservations_plan_id_job_id_visit_id_resource_id_key"),
        Index("ix_reservations_resource_status", "resource_id", "status"),
        ExcludeConstraint(
            ("resource_id", "="),
            ("period", "&&"),
            where=text("status = 'ACTIVE'"),
            using="gist",
            name="no_overlap",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"), nullable=False)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    visit_id: Mapped[int | None] = mapped_column(ForeignKey("vessel_visits.id"))
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources.id"), nullable=False)
    period: Mapped[Any] = mapped_column(TSTZRANGE, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PROPOSED")

    plan: Mapped[Plan] = relationship(back_populates="reservations")
    job: Mapped[Job | None] = relationship(back_populates="reservations")
    visit: Mapped[VesselVisit | None] = relationship(back_populates="reservations")
    resource: Mapped[Resource] = relationship(back_populates="reservations")


class Dispatch(Base):
    __tablename__ = "dispatches"
    __table_args__ = (
        CheckConstraint("mode IN ('RAIL','ROAD')", name="ck_dispatches_mode"),
        CheckConstraint("status IN ('PENDING','DISPATCHED','CANCELLED')", name="ck_dispatches_status"),
        Index("ix_dispatches_status_planned_at", "status", "planned_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    container_id: Mapped[str] = mapped_column(ForeignKey("containers.id"), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    bay_id: Mapped[str | None] = mapped_column(ForeignKey("resources.id"), index=True)
    destination: Mapped[str] = mapped_column(Text, nullable=False)
    planned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PENDING")

    container: Mapped[Container] = relationship(back_populates="dispatches")
    bay: Mapped[Resource | None] = relationship(back_populates="dispatch_bays")


class Command(Base):
    __tablename__ = "commands"
    __table_args__ = (
        CheckConstraint("action IN ('OPEN','CLOSE')", name="ck_commands_action"),
        CheckConstraint("status IN ('PENDING','SENT','ACKED','FAILED','EXPIRED')", name="ck_commands_status"),
        CheckConstraint("expires_at > created_at", name="ck_commands_expiry"),
        Index("ix_commands_status_created_at", "status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    target_id: Mapped[str] = mapped_column(ForeignKey("resources.id"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PENDING")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    acked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    target: Mapped[Resource] = relationship(back_populates="targeted_commands")
    created_by_user: Mapped[User] = relationship(back_populates="created_commands")


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (Index("events_entity", "entity_type", "entity_id", "occurred_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))

    actor: Mapped[User | None] = relationship(back_populates="events")


class Telemetry(Base):
    __tablename__ = "telemetry"
    __table_args__ = (
        CheckConstraint("seq >= 0", name="ck_telemetry_seq_nonnegative"),
        CheckConstraint("source IN ('real','synthetic')", name="ck_telemetry_source"),
        Index("telemetry_latest", "resource_id", "metric", text("ts DESC")),
        {"postgresql_partition_by": "RANGE (ts)"},
    )

    device_id: Mapped[str] = mapped_column(Text, primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources.id"), nullable=False)
    metric: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)

    resource: Mapped[Resource] = relationship(back_populates="telemetry")


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("type IN ('PLAN','SIMULATION')", name="ck_tasks_type"),
        CheckConstraint("status IN ('QUEUED','RUNNING','DONE','FAILED')", name="ck_tasks_status"),
        CheckConstraint("attempts >= 0", name="ck_tasks_attempts_nonnegative"),
        Index("ix_tasks_status_created_at", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="QUEUED")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    idempotency_key: Mapped[str | None] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    __table_args__ = (
        CheckConstraint("status IN ('QUEUED','RUNNING','DONE','FAILED')", name="ck_simulation_runs_status"),
        Index("ix_simulation_runs_status_created_at", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    scenario: Mapped[str] = mapped_column(Text, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    results: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="QUEUED")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))

    created_by_user: Mapped[User] = relationship(back_populates="simulation_runs")

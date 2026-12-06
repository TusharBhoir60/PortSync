from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from psycopg.types.range import Range
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import EVALUATOR_ROLE, get_current_user, get_db, get_repeatable_read_db, require_roles
from app.api.operational_common import conflict, require_version
from app.core.events import record_event
from app.models import (
    Capability,
    DurationProfile,
    Job,
    JobResourceRequirement,
    Resource,
    ResourceAvailabilityWindow,
    ResourceCapability,
    User,
)
from app.api.operational_common import make_page
from app.schemas.common import Page
from app.schemas.scheduling_data import (
    CapabilityCreate,
    CapabilityRead,
    CapabilityUpdate,
    DurationProfileCreate,
    DurationProfileRead,
    EligibilityRequest,
    EligibilityResponse,
    JobResourceRequirementCreate,
    JobResourceRequirementRead,
    ResourceAvailabilityCreate,
    ResourceAvailabilityRead,
    ResourceCapabilityCreate,
    ResourceCapabilityRead,
)
from app.scheduling.eligibility import assess_scheduling_eligibility, usable_duration_profile

router = APIRouter(tags=["scheduling data"])


def _period(start: datetime, end: datetime) -> Range:
    return Range(start, end, bounds="[)")


def _http_conflict(message: str = "Scheduling data conflicts with an existing record") -> HTTPException:
    return conflict("SCHEDULING_DATA_CONFLICT", message)


def _capability_read(row: Capability) -> CapabilityRead:
    return CapabilityRead.model_validate(row)


def _resource_capability_read(row: ResourceCapability) -> ResourceCapabilityRead:
    return ResourceCapabilityRead(
        id=row.id,
        resource_id=row.resource_id,
        capability_id=row.capability_id,
        capability_code=row.capability.code,
        starts_at=row.effective_period.lower,
        ends_at=row.effective_period.upper,
        source=row.source,
        status=row.status,
    )


def _requirement_read(row: JobResourceRequirement) -> JobResourceRequirementRead:
    return JobResourceRequirementRead(
        id=row.id,
        job_id=row.job_id,
        role_code=row.role_code,
        operation_code=row.operation_code,
        capability_id=row.capability_id,
        capability_code=row.capability.code,
    )


def _duration_profile_read(row: DurationProfile) -> DurationProfileRead:
    return DurationProfileRead(
        id=row.id,
        operation_code=row.operation_code,
        role_code=row.role_code,
        capability_id=row.capability_id,
        capability_code=row.capability.code,
        version=row.version,
        duration_value=row.duration_value,
        duration_unit=row.duration_unit,
        starts_at=row.effective_period.lower,
        ends_at=row.effective_period.upper,
        provenance_type=row.provenance_type,
        source=row.source,
        source_reference=row.source_reference,
        approval_status=row.approval_status,
        created_by=row.created_by,
        created_at=row.created_at,
        approved_by=row.approved_by,
        approved_at=row.approved_at,
        revoked_by=row.revoked_by,
        revoked_at=row.revoked_at,
    )


def _availability_read(row: ResourceAvailabilityWindow) -> ResourceAvailabilityRead:
    return ResourceAvailabilityRead(
        id=row.id,
        resource_id=row.resource_id,
        starts_at=row.period.lower,
        ends_at=row.period.upper,
        kind=row.kind,
        source=row.source,
        status=row.status,
        created_by=row.created_by,
        created_at=row.created_at,
        cancelled_by=row.cancelled_by,
        cancelled_at=row.cancelled_at,
    )


@router.get("/operations/scheduling/capabilities", response_model=Page[CapabilityRead])
async def list_capabilities(
    include_inactive: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Page[CapabilityRead]:
    if include_inactive and actor.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Only administrators may inspect inactive capabilities")
    query = db.query(Capability)
    if not include_inactive:
        query = query.filter(Capability.active.is_(True))
    result = make_page(query.order_by(Capability.code), page=page, page_size=page_size)
    return Page[CapabilityRead](items=[_capability_read(row) for row in result.items], page=result.page,
                                page_size=result.page_size, total=result.total)


@router.post("/operations/scheduling/capabilities", response_model=CapabilityRead, status_code=status.HTTP_201_CREATED)
async def create_capability(
    payload: CapabilityCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> CapabilityRead:
    row = Capability(code=payload.code, description=payload.description, created_by=actor.id)
    db.add(row)
    try:
        db.flush()
        record_event(db, entity_type="CAPABILITY", entity_id=str(row.id), event_type="CAPABILITY_CREATED", actor=actor,
                     details={"code": row.code})
        db.commit()
        return _capability_read(row)
    except IntegrityError as exc:
        db.rollback()
        raise _http_conflict("Capability code already exists") from exc


@router.patch("/operations/scheduling/capabilities/{capability_id}", response_model=CapabilityRead)
async def update_capability(
    capability_id: int,
    payload: CapabilityUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> CapabilityRead:
    row = db.scalar(select(Capability).where(Capability.id == capability_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Capability not found")
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(row, key, value)
    record_event(db, entity_type="CAPABILITY", entity_id=str(row.id), event_type="CAPABILITY_UPDATED", actor=actor,
                 details={"fields": sorted(changes)})
    db.commit()
    return _capability_read(row)


@router.get("/resources/{resource_id}/capabilities", response_model=Page[ResourceCapabilityRead])
async def list_resource_capabilities(
    resource_id: str,
    include_history: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Page[ResourceCapabilityRead]:
    if db.get(Resource, resource_id) is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    if include_history and actor.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Only administrators may inspect revoked capability links")
    query = db.query(ResourceCapability).filter(ResourceCapability.resource_id == resource_id)
    if not include_history:
        query = query.filter(ResourceCapability.status == "ACTIVE")
    result = make_page(query.order_by(ResourceCapability.id), page=page, page_size=page_size)
    return Page[ResourceCapabilityRead](items=[_resource_capability_read(row) for row in result.items], page=result.page,
                                        page_size=result.page_size, total=result.total)


@router.post("/resources/{resource_id}/capabilities", response_model=ResourceCapabilityRead, status_code=status.HTTP_201_CREATED)
async def link_resource_capability(
    resource_id: str,
    payload: ResourceCapabilityCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> ResourceCapabilityRead:
    if db.get(Resource, resource_id) is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    capability = db.get(Capability, payload.capability_id)
    if capability is None or not capability.active:
        raise conflict("INVALID_REFERENCE", "capability_id must identify an active capability")
    row = ResourceCapability(
        resource_id=resource_id,
        capability_id=payload.capability_id,
        effective_period=_period(payload.starts_at, payload.ends_at),
        source=payload.source,
        created_by=actor.id,
    )
    db.add(row)
    try:
        db.flush()
        record_event(db, entity_type="RESOURCE_CAPABILITY", entity_id=str(row.id), event_type="RESOURCE_CAPABILITY_LINKED",
                     actor=actor, details={"resource_id": resource_id, "capability_id": payload.capability_id})
        db.commit()
        return _resource_capability_read(row)
    except IntegrityError as exc:
        db.rollback()
        raise _http_conflict("Resource capability is invalid or overlaps an active link") from exc


@router.delete("/resources/{resource_id}/capabilities/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_resource_capability(
    resource_id: str,
    link_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> None:
    row = db.scalar(select(ResourceCapability).where(
        ResourceCapability.id == link_id, ResourceCapability.resource_id == resource_id
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Resource capability link not found")
    if row.status != "ACTIVE":
        raise conflict("INVALID_STATE_TRANSITION", "Only active capability links can be revoked")
    row.status = "REVOKED"
    row.revoked_by = actor.id
    row.revoked_at = datetime.now(timezone.utc)
    record_event(db, entity_type="RESOURCE_CAPABILITY", entity_id=str(row.id), event_type="RESOURCE_CAPABILITY_REVOKED",
                 actor=actor, details={"resource_id": resource_id, "capability_id": row.capability_id})
    db.commit()


@router.get("/jobs/{job_id}/resource-requirements", response_model=Page[JobResourceRequirementRead])
async def list_job_resource_requirements(
    job_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[JobResourceRequirementRead]:
    if db.get(Job, job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    query = db.query(JobResourceRequirement).filter(JobResourceRequirement.job_id == job_id)
    result = make_page(query.order_by(JobResourceRequirement.role_code), page=page, page_size=page_size)
    return Page[JobResourceRequirementRead](items=[_requirement_read(row) for row in result.items], page=result.page,
                                           page_size=result.page_size, total=result.total)


@router.post("/jobs/{job_id}/resource-requirements", response_model=JobResourceRequirementRead, status_code=status.HTTP_201_CREATED)
async def create_job_resource_requirement(
    job_id: int,
    payload: JobResourceRequirementCreate,
    response: Response,
    if_match: str = Header(..., alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> JobResourceRequirementRead:
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != "PENDING":
        raise conflict("JOB_REQUIREMENT_IMMUTABLE", "Requirements may only be changed while a job is PENDING")
    require_version(job.version, if_match)
    capability = db.get(Capability, payload.capability_id)
    if capability is None or not capability.active:
        raise conflict("INVALID_REFERENCE", "capability_id must identify an active capability")
    row = JobResourceRequirement(**payload.model_dump(), job_id=job_id, created_by=actor.id)
    db.add(row)
    try:
        db.flush()
        record_event(db, entity_type="JOB", entity_id=str(job_id), event_type="JOB_RESOURCE_REQUIREMENT_SET",
                     actor=actor, details={"role_code": row.role_code, "operation_code": row.operation_code,
                                           "capability_id": row.capability_id})
        job.version += 1
        db.commit()
        response.headers["ETag"] = f'"{job.version}"'
        return _requirement_read(row)
    except IntegrityError as exc:
        db.rollback()
        raise _http_conflict("Job role requirement already exists or violates a reference constraint") from exc


@router.delete("/jobs/{job_id}/resource-requirements/{requirement_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_job_resource_requirement(
    job_id: int,
    requirement_id: int,
    if_match: str = Header(..., alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> None:
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != "PENDING":
        raise conflict("JOB_REQUIREMENT_IMMUTABLE", "Requirements may only be changed while a job is PENDING")
    require_version(job.version, if_match)
    row = db.scalar(select(JobResourceRequirement).where(
        JobResourceRequirement.id == requirement_id, JobResourceRequirement.job_id == job_id
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Job resource requirement not found")
    record_event(db, entity_type="JOB", entity_id=str(job_id), event_type="JOB_RESOURCE_REQUIREMENT_REMOVED",
                 actor=actor, details={"role_code": row.role_code, "capability_id": row.capability_id})
    db.delete(row)
    job.version += 1
    db.commit()


@router.get("/operations/scheduling/duration-profiles", response_model=Page[DurationProfileRead])
async def list_duration_profiles(
    include_unapproved: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Page[DurationProfileRead]:
    if include_unapproved and actor.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Only administrators may inspect unapproved duration profiles")
    query = db.query(DurationProfile)
    if actor.role == EVALUATOR_ROLE:
        query = query.filter(usable_duration_profile(), DurationProfile.provenance_type == "SYNTHETIC")
    elif not include_unapproved:
        query = query.filter(DurationProfile.approval_status == "APPROVED")
    result = make_page(query.order_by(
        DurationProfile.operation_code, DurationProfile.role_code, DurationProfile.capability_id,
        DurationProfile.version,
    ), page=page, page_size=page_size)
    return Page[DurationProfileRead](items=[_duration_profile_read(row) for row in result.items], page=result.page,
                                     page_size=result.page_size, total=result.total)


@router.post("/operations/scheduling/duration-profiles", response_model=DurationProfileRead, status_code=status.HTTP_201_CREATED)
async def create_duration_profile(
    payload: DurationProfileCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> DurationProfileRead:
    capability = db.scalar(select(Capability).where(Capability.id == payload.capability_id).with_for_update())
    if capability is None or not capability.active:
        raise conflict("INVALID_REFERENCE", "capability_id must identify an active capability")
    current_version = db.scalar(select(func.max(DurationProfile.version)).where(
        DurationProfile.operation_code == payload.operation_code,
        DurationProfile.role_code == payload.role_code,
        DurationProfile.capability_id == payload.capability_id,
    )) or 0
    row = DurationProfile(
        **payload.model_dump(exclude={"starts_at", "ends_at"}),
        version=current_version + 1,
        effective_period=_period(payload.starts_at, payload.ends_at),
        created_by=actor.id,
    )
    db.add(row)
    try:
        db.flush()
        record_event(db, entity_type="DURATION_PROFILE", entity_id=str(row.id), event_type="DURATION_PROFILE_DRAFTED",
                     actor=actor, details={"operation_code": row.operation_code, "role_code": row.role_code,
                                           "capability_id": row.capability_id, "version": row.version,
                                           "provenance_type": row.provenance_type})
        db.commit()
        return _duration_profile_read(row)
    except IntegrityError as exc:
        db.rollback()
        raise _http_conflict("Duration profile version or reference conflicts with existing data") from exc


@router.post("/operations/scheduling/duration-profiles/{profile_id}/approve", response_model=DurationProfileRead)
async def approve_duration_profile(
    profile_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> DurationProfileRead:
    row = db.scalar(select(DurationProfile).where(DurationProfile.id == profile_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Duration profile not found")
    if row.approval_status != "DRAFT":
        raise conflict("INVALID_STATE_TRANSITION", "Only draft duration profiles may be approved")
    if row.provenance_type not in {"MEASURED", "APPROVED_STUDY"}:
        raise conflict("UNVERIFIED_PROFILE_PROVENANCE", "Only measured or approved-study duration profiles may be approved")
    capability = db.get(Capability, row.capability_id)
    if capability is None or not capability.active:
        raise conflict("INVALID_REFERENCE", "Only profiles for an active capability may be approved")
    row.approval_status = "APPROVED"
    row.approved_by = actor.id
    row.approved_at = datetime.now(timezone.utc)
    record_event(db, entity_type="DURATION_PROFILE", entity_id=str(row.id), event_type="DURATION_PROFILE_APPROVED",
                 actor=actor, details={"version": row.version, "operation_code": row.operation_code,
                                       "role_code": row.role_code, "capability_id": row.capability_id})
    try:
        db.commit()
        return _duration_profile_read(row)
    except IntegrityError as exc:
        db.rollback()
        raise _http_conflict("An approved duration profile already covers part of this effective period") from exc


@router.post("/operations/scheduling/duration-profiles/{profile_id}/revoke", response_model=DurationProfileRead)
async def revoke_duration_profile(
    profile_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> DurationProfileRead:
    row = db.scalar(select(DurationProfile).where(DurationProfile.id == profile_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Duration profile not found")
    if row.approval_status != "APPROVED":
        raise conflict("INVALID_STATE_TRANSITION", "Only approved duration profiles may be revoked")
    row.approval_status = "REVOKED"
    row.revoked_by = actor.id
    row.revoked_at = datetime.now(timezone.utc)
    record_event(db, entity_type="DURATION_PROFILE", entity_id=str(row.id), event_type="DURATION_PROFILE_REVOKED",
                 actor=actor, details={"version": row.version})
    db.commit()
    return _duration_profile_read(row)


@router.get("/resources/{resource_id}/availability-windows", response_model=Page[ResourceAvailabilityRead])
async def list_resource_availability(
    resource_id: str,
    include_history: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Page[ResourceAvailabilityRead]:
    if db.get(Resource, resource_id) is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    if include_history and actor.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Only administrators may inspect cancelled windows")
    query = db.query(ResourceAvailabilityWindow).filter(ResourceAvailabilityWindow.resource_id == resource_id)
    if not include_history:
        query = query.filter(ResourceAvailabilityWindow.status == "ACTIVE")
    result = make_page(query.order_by(ResourceAvailabilityWindow.id), page=page, page_size=page_size)
    return Page[ResourceAvailabilityRead](items=[_availability_read(row) for row in result.items], page=result.page,
                                          page_size=result.page_size, total=result.total)


@router.post("/resources/{resource_id}/availability-windows", response_model=ResourceAvailabilityRead, status_code=status.HTTP_201_CREATED)
async def create_resource_availability(
    resource_id: str,
    payload: ResourceAvailabilityCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> ResourceAvailabilityRead:
    if db.get(Resource, resource_id) is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    row = ResourceAvailabilityWindow(
        resource_id=resource_id,
        period=_period(payload.starts_at, payload.ends_at),
        kind=payload.kind,
        source=payload.source,
        created_by=actor.id,
    )
    db.add(row)
    try:
        db.flush()
        record_event(db, entity_type="RESOURCE_AVAILABILITY", entity_id=str(row.id),
                     event_type="RESOURCE_AVAILABILITY_CREATED", actor=actor,
                     details={"resource_id": resource_id, "kind": row.kind})
        db.commit()
        return _availability_read(row)
    except IntegrityError as exc:
        db.rollback()
        raise _http_conflict("Resource availability windows cannot overlap") from exc


@router.post("/resources/{resource_id}/availability-windows/{window_id}/cancel", response_model=ResourceAvailabilityRead)
async def cancel_resource_availability(
    resource_id: str,
    window_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> ResourceAvailabilityRead:
    row = db.scalar(select(ResourceAvailabilityWindow).where(
        ResourceAvailabilityWindow.id == window_id, ResourceAvailabilityWindow.resource_id == resource_id
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Availability window not found")
    if row.status != "ACTIVE":
        raise conflict("INVALID_STATE_TRANSITION", "Only active availability windows may be cancelled")
    row.status = "CANCELLED"
    row.cancelled_by = actor.id
    row.cancelled_at = datetime.now(timezone.utc)
    record_event(db, entity_type="RESOURCE_AVAILABILITY", entity_id=str(row.id),
                 event_type="RESOURCE_AVAILABILITY_CANCELLED", actor=actor,
                 details={"resource_id": resource_id, "kind": row.kind})
    db.commit()
    return _availability_read(row)


@router.post("/operations/scheduling/eligibility", response_model=EligibilityResponse)
async def check_scheduling_eligibility(
    payload: EligibilityRequest,
    db: Session = Depends(get_repeatable_read_db),
    _actor: User = Depends(get_current_user),
) -> EligibilityResponse:
    return assess_scheduling_eligibility(db, payload)

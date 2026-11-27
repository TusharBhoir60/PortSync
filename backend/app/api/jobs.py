from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_roles
from app.api.operational_common import conflict, make_page, require_status_transition, require_version
from app.core.events import record_event
from app.models import Container, Job, User
from app.schemas.common import Page
from app.schemas.entities import JobCreate, JobRead, JobStatus, JobUpdate

router = APIRouter(prefix="/jobs", tags=["jobs"])
_JOB_TRANSITIONS = {
    "PENDING": {"CANCELLED"},
    "PLANNED": {"CANCELLED"},
    "ACTIVE": {"CANCELLED"},
    "HELD": {"CANCELLED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}


@router.get("", response_model=Page[JobRead])
async def list_jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    job_status: JobStatus | None = Query(None, alias="status"),
    container_id: str | None = Query(None, min_length=1, max_length=64),
    release_from: datetime | None = None,
    release_to: datetime | None = None,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[JobRead]:
    query = db.query(Job)
    if job_status:
        query = query.filter(Job.status == job_status)
    if container_id:
        query = query.filter(Job.container_id == container_id)
    if release_from:
        query = query.filter(Job.release_at >= release_from)
    if release_to:
        query = query.filter(Job.release_at <= release_to)
    return make_page(query.order_by(Job.release_at, Job.id), page=page, page_size=page_size)


@router.post("", response_model=JobRead, status_code=status.HTTP_201_CREATED)
async def create_job(
    payload: JobCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> Job:
    if db.get(Container, payload.container_id) is None:
        raise conflict("INVALID_REFERENCE", "container_id does not identify a container", {"container_id": payload.container_id})
    job = Job(**payload.model_dump())
    try:
        db.add(job)
        db.flush()
        record_event(db, entity_type="JOB", entity_id=str(job.id), event_type="JOB_CREATED", actor=actor,
                     details={"container_id": job.container_id})
        db.commit()
        return job
    except IntegrityError as exc:
        db.rollback()
        raise conflict("CONFLICT", "Job violates a database constraint (including one open job per container)") from exc


@router.get("/{job_id}", response_model=JobRead)
async def get_job(
    job_id: int,
    response: Response,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    response.headers["ETag"] = f'"{job.version}"'
    return job


@router.patch("/{job_id}", response_model=JobRead)
async def update_job(
    job_id: int,
    payload: JobUpdate,
    response: Response,
    if_match: str | None = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> Job:
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    require_version(job.version, if_match)
    changes = payload.model_dump(exclude_unset=True)
    require_status_transition(job.status, changes.get("status"), allowed=_JOB_TRANSITIONS)
    if "container_id" in changes and db.get(Container, changes["container_id"]) is None:
        raise conflict("INVALID_REFERENCE", "container_id does not identify a container", {"container_id": changes["container_id"]})
    next_release = changes.get("release_at", job.release_at)
    next_deadline = changes.get("deadline_at", job.deadline_at)
    if next_deadline <= next_release:
        raise conflict("INVALID_RECORD", "deadline_at must be later than release_at")
    for key, value in changes.items():
        setattr(job, key, value)
    job.version += 1
    try:
        record_event(db, entity_type="JOB", entity_id=str(job.id), event_type="JOB_UPDATED", actor=actor,
                     details={"fields": sorted(changes)})
        db.commit()
        response.headers["ETag"] = f'"{job.version}"'
        return job
    except IntegrityError as exc:
        db.rollback()
        raise conflict("CONFLICT", "Job update violates a database constraint") from exc


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_job(
    job_id: int,
    if_match: str | None = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> Response:
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    require_version(job.version, if_match)
    require_status_transition(job.status, "CANCELLED", allowed=_JOB_TRANSITIONS)
    job.status = "CANCELLED"
    job.version += 1
    record_event(db, entity_type="JOB", entity_id=str(job.id), event_type="JOB_CANCELLED", actor=actor)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

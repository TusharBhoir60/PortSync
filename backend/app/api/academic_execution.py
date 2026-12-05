from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.orm import Session

from app.academic_execution import MARKER, check_identity, conflict, lock_writes, snapshot, unseal
from app.api.containers import _assert_occupancy_consistent, _lock_slots, _occupancy_event
from app.api.dependencies import get_current_user, get_db, require_roles
from app.core.config import get_settings
from app.core.events import record_event
from app.models import (Capability, Container, Dispatch, DurationProfile, Job, Plan, Reservation,
                        Resource, ResourceAvailabilityWindow, ResourceCapability, User, VesselVisit)
from app.realtime.contracts import ResourceStateEvent
from app.realtime.publisher import publish_resource_state_event
from app.scheduling.eligibility import usable_duration_profile
from app.scheduling.optimization_snapshot import build_validated_optimization_problem
from app.schemas.scheduling_data import EligibilityRequest

router = APIRouter(prefix="/academic", tags=["academic simulation"])
operator = require_roles("PORT_OPERATOR")
customs = require_roles("CUSTOMS_DISPATCH")


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal: str = Field(min_length=1, max_length=16000)


def begin(db, actor, role):
    check_identity(db)
    lock_writes(db)
    db.refresh(actor, with_for_update=True)
    if not actor.active or actor.account_status != "ACTIVE" or actor.role != role:
        raise HTTPException(403, "Current active role required")
    db.info[MARKER] = True


def audit(db, actor, entity, key, event, plan):
    record_event(db, entity_type=entity, entity_id=str(key), event_type=event, actor=actor,
                 details={"plan_id": plan.id, "simulated_at": plan.details["clock"], "source": "SYNTHETIC"})


def finish(db, actor, plan, job, reserve, bay, event, publish=True):
    audit(db, actor, "PLAN", plan.id, event, plan)
    if publish:
        for entity, row in (("JOB", job), ("RESOURCE", bay), ("RESERVATION", reserve)):
            audit(db, actor, entity, row.id, event, plan)
        notification = ResourceStateEvent.create(resource_id=bay.id, resource_type=bay.type,
            version=bay.version, state={"status": bay.status}, ts=datetime.now(timezone.utc))
    db.commit()
    if publish:
        publish_resource_state_event(notification)
    return view(plan, reserve, job, bay)


def view(plan, reserve, job, bay):
    return dict(plan_id=plan.id, status=plan.status, approved_by=plan.decided_by,
                approved_at=plan.decided_at, **plan.details, job_status=job.status,
                reservation_id=reserve.id, reservation_status=reserve.status, resource_status=bay.status)


def records(db, plan, *, lock: bool = False):
    stmt = select(Reservation).where(Reservation.plan_id == plan.id)
    if lock:
        stmt = stmt.with_for_update()
    reserve = db.scalars(stmt).one()
    return (
        reserve,
        db.get(Job, reserve.job_id, with_for_update=lock),
        db.get(Resource, reserve.resource_id, with_for_update=lock),
    )


@router.get("/plans")
def plans(job_id: int | None = None, container_id: str | None = None,
          db: Session = Depends(get_db), actor: User = Depends(get_current_user)):
    check_identity(db)
    query = select(Plan).where(Plan.details["kind"].astext == MARKER)
    if job_id is not None:
        query = query.where(Plan.details["assignment"]["job_id"].as_integer() == job_id)
    if container_id is not None:
        query = query.where(Plan.state_versions["container_id"].astext == container_id)
    return [view(plan, *records(db, plan)) for plan in db.scalars(query.order_by(Plan.id.desc()))]


@router.post("/plans")
def approve(payload: Approval, db: Session = Depends(get_db), actor: User = Depends(operator)):
    begin(db, actor, "PORT_OPERATOR")
    data = unseal(payload.proposal)
    key = sha256(payload.proposal.encode()).hexdigest()
    existing = db.scalar(select(Plan).where(Plan.details["proposal_id"].astext == key))
    if existing:
        return view(existing, *records(db, existing))
    req = data["request"]
    interval = EligibilityRequest(job_ids=req["job_ids"], **req["horizon"])
    now = datetime.now(timezone.utc)
    if now >= min(interval.ends_at, datetime.fromisoformat(data["snapshot_at"].replace("Z", "+00:00")) +
                  timedelta(seconds=get_settings().academic_proposal_ttl_seconds)):
        conflict("Proposal expired. Generate a new proposal.")
    problem = build_validated_optimization_problem(db, interval)
    if snapshot(db, problem) != data["state"]:
        conflict("Proposal is stale. Recheck eligibility and generate a new proposal.")
    a = data["assignment"]
    start, end = (datetime.fromisoformat(a[k].replace("Z", "+00:00")) for k in ("starts_at", "ends_at"))
    candidate = problem.jobs[0]
    bay = db.get(Resource, a["resource_id"], with_for_update=True)
    job = db.get(Job, a["job_id"], with_for_update=True)
    if not bay or not job:
        conflict("Current records do not support this exact assignment")
    db.get(Container, job.container_id, with_for_update=True)
    if (job.id != candidate.job_id or job.status != "PENDING" or bay.status != "AVAILABLE"
        or a["duration_provenance"] != "SYNTHETIC"
        or a["duration_profile_id"] != candidate.duration_profile_id
        or a["duration_profile_version"] != candidate.duration_profile_version
        or end - start != timedelta(seconds=candidate.duration_seconds)
        or start < interval.starts_at or end > interval.ends_at
        or start < candidate.earliest_start or end > candidate.deadline_at
        or not any(opt.resource_id == bay.id and any(w.starts_at <= start and end <= w.ends_at for w in opt.allowed_intervals)
                   for opt in candidate.resource_options)
        or any(r.resource_id == bay.id and r.interval.starts_at < end and start < r.interval.ends_at for r in problem.active_reservations)):
        conflict("Current records do not support this exact assignment")
    plan = Plan(method="CP_SAT", status="APPROVED", decided_at=now, decided_by=actor.id,
                state_versions=data["state"], details=dict(kind=MARKER, proposal_id=key, assignment=a,
                horizon=req["horizon"], clock=interval.starts_at.isoformat(), solver_status=data["solver_status"],
                container_id=job.container_id))
    db.add(plan)
    db.flush()
    reserve = Reservation(plan_id=plan.id, job_id=job.id, resource_id=bay.id, period=Range(start, end), status="ACTIVE")
    db.add(reserve)
    job.status, bay.status = "PLANNED", "RESERVED"
    job.version += 1
    bay.version += 1
    db.flush()
    return finish(db, actor, plan, job, reserve, bay, "ACADEMIC_PLAN_APPROVED")


def academic_plan(db, plan_id):
    plan = db.get(Plan, plan_id, with_for_update=True)
    if not plan or plan.details.get("kind") != MARKER:
        raise HTTPException(404, "Academic plan not found")
    return plan


def verify_start(db, plan, reserve, job, bay):
    box = db.get(Container, job.container_id)
    visit = db.get(VesselVisit, box.visit_id) if box.visit_id else None
    cap = plan.state_versions["capability_id"]
    a = plan.details["assignment"]
    profile = db.scalar(select(DurationProfile).where(DurationProfile.id == a["duration_profile_id"],
        DurationProfile.version == a["duration_profile_version"], usable_duration_profile(),
        DurationProfile.effective_period.contains(reserve.period)))
    link = db.scalar(select(ResourceCapability.id).where(ResourceCapability.resource_id == bay.id,
        ResourceCapability.capability_id == cap, ResourceCapability.status == "ACTIVE",
        ResourceCapability.effective_period.contains(reserve.period)))
    window = db.scalar(select(ResourceAvailabilityWindow.id).where(ResourceAvailabilityWindow.resource_id == bay.id,
        ResourceAvailabilityWindow.period.contains(reserve.period), ResourceAvailabilityWindow.status == "ACTIVE",
        ResourceAvailabilityWindow.kind == "AVAILABLE"))
    if (reserve.status != "ACTIVE" or bay.status != "RESERVED" or box.clearance != "CLEARED"
        or box.status != "WAITING" or box.version != plan.state_versions["container_version"]
        or (visit and visit.status in ("COMPLETED", "CANCELLED"))
        or not profile or not window or not link or not db.get(Capability, cap).active):
        conflict("Approved assignment prerequisites have changed")


@router.post("/plans/{plan_id}/transition/{action}")
def transition(plan_id: int, action: Literal["start","step","complete","cancel"],
               db: Session = Depends(get_db), actor: User = Depends(operator)):
    begin(db, actor, "PORT_OPERATOR")
    plan = academic_plan(db, plan_id)
    reserve, job, bay = records(db, plan, lock=True)
    clock = datetime.fromisoformat(plan.details["clock"].replace("Z", "+00:00"))
    if reserve.status != "ACTIVE":
        conflict("Reservation is already closed")
    if action == "step":
        target = reserve.period.lower if job.status == "PLANNED" else reserve.period.upper
        if job.status not in ("PLANNED","ACTIVE") or clock >= target:
            conflict("Clock is already at the next boundary")
        plan.details = {**plan.details, "clock": target.isoformat()}
        return finish(db, actor, plan, job, reserve, bay, "ACADEMIC_CLOCK_STEPPED", publish=False)
    if action == "start" and job.status == "PLANNED" and clock == reserve.period.lower:
        verify_start(db, plan, reserve, job, bay)
        job.status, bay.status = "ACTIVE", "OPERATING"
        plan.details = {**plan.details, "started_at": clock.isoformat()}
    elif action == "complete" and job.status == "ACTIVE" and bay.status == "OPERATING" and clock == reserve.period.upper:
        job.status, bay.status, reserve.status = "COMPLETED", "AVAILABLE", "COMPLETED"
        job.completed_at = clock
    elif action == "cancel" and job.status == "PLANNED":
        job.status, bay.status, reserve.status = "CANCELLED", "AVAILABLE", "CANCELLED"
    else:
        conflict("Action unavailable at the current job state or simulated time")
    job.version += 1
    bay.version += 1
    return finish(db, actor, plan, job, reserve, bay, "ACADEMIC_JOB_" + job.status)


@router.post("/dispatches/{dispatch_id}/handoff/{plan_id}")
def handoff(dispatch_id: int, plan_id: int, db: Session = Depends(get_db), actor: User = Depends(customs)):
    begin(db, actor, "CUSTOMS_DISPATCH")
    plan = academic_plan(db, plan_id)
    reserve, job, bay = records(db, plan, lock=True)
    dispatch = db.get(Dispatch, dispatch_id, with_for_update=True)
    if not dispatch:
        raise HTTPException(404, "Dispatch not found")
    box = db.get(Container, job.container_id, with_for_update=True)
    latest = db.scalar(select(Job.id).where(Job.container_id == box.id).order_by(Job.id.desc()).limit(1))
    if (dispatch.status != "PENDING" or dispatch.mode != "RAIL" or dispatch.bay_id != bay.id
        or dispatch.container_id != box.id or box.clearance != "CLEARED" or box.status != "WAITING"
        or latest != job.id or box.version != plan.state_versions["container_version"]
        or job.status != "COMPLETED" or reserve.status != "COMPLETED" or plan.details.get("dispatch_id")):
        conflict("Handoff requires a pending rail dispatch for the same cleared container and completed staging bay.")
    if box.yard_slot_id:
        slots = _lock_slots(db, {box.yard_slot_id})
        _assert_occupancy_consistent(db, slots)
        _occupancy_event(db, slots[box.yard_slot_id], actor, -1, box.id)
        box.yard_slot_id = None
    clock = max(job.completed_at, dispatch.planned_at)
    plan.details = {**plan.details, "clock": clock.isoformat(), "dispatch_id": dispatch.id}
    box.status, dispatch.status, dispatch.actual_at = "DISPATCHED", "DISPATCHED", clock
    box.version += 1
    audit(db, actor, "PLAN", plan.id, "ACADEMIC_HANDOFF_CONFIRMED", plan)
    audit(db, actor, "CONTAINER", box.id, "ACADEMIC_CONTAINER_DISPATCHED", plan)
    audit(db, actor, "DISPATCH", dispatch.id, "ACADEMIC_HANDOFF_CONFIRMED", plan)
    db.commit()
    return view(plan, reserve, job, bay)

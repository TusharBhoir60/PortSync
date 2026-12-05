"""Transaction and snapshot boundaries for the academic rail demonstration."""
import base64
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import hmac
import json

from fastapi import HTTPException
from sqlalchemy import select, text

from app.core.config import get_settings
from app.models import (
    Capability, Container, Dispatch, DurationProfile, Job, JobResourceRequirement,
    Plan, Reservation, Resource, ResourceAvailabilityWindow, ResourceCapability, VesselVisit,
)

MARKER = "academic_rail_v1"


def conflict(message):
    raise HTTPException(409, message)


def check_identity(db):
    settings = get_settings()
    if not settings.academic_demo:
        raise HTTPException(404, "Academic execution unavailable")
    identity = db.execute(text("""
        SELECT current_database(), current_user, shobj_description(oid, 'pg_database')
        FROM pg_database WHERE datname = current_database()
    """)).one()
    if tuple(identity) != ("portsync_academic", "academic_app", f"portsync-academic:{settings.demo_instance_id}"):
        raise HTTPException(403, "Academic database identity mismatch")


def lock_writes(db):
    # Try-lock avoids cycles with existing operational routes that already hold row locks.
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(741932805)")):
        conflict("Another academic write is in progress. Retry after it finishes.")


def protect_assignments(db, _context, _instances):
    if not get_settings().academic_demo or db.info.get(MARKER):
        return
    mutations = db.new.union(db.dirty).union(db.deleted)
    protected = (Job, Container, VesselVisit, Resource, Capability, DurationProfile,
                 ResourceCapability, ResourceAvailabilityWindow, JobResourceRequirement, Dispatch)
    rows = [row for row in mutations if isinstance(row, protected)]
    if not rows:
        return
    lock_writes(db)
    for plan, reservation in db.execute(select(Plan, Reservation).join(Reservation).where(
        Plan.details["kind"].astext == MARKER
    )):
        for row in rows:
            if isinstance(row, Job) and row.id == reservation.job_id:
                conflict("Manage this approved job through its academic plan.")
            if isinstance(row, Dispatch) and row.id == plan.details.get("dispatch_id") and row.id is not None:
                conflict("The simulated dispatch has already been recorded.")
            if reservation.status != "ACTIVE":
                continue
            ids = plan.state_versions
            if (isinstance(row, Container) and row.id == ids["container_id"]
                or isinstance(row, Resource) and row.id == reservation.resource_id
                or isinstance(row, VesselVisit) and row.id == ids["visit_id"]
                or isinstance(row, Capability) and row.id == ids["capability_id"]
                or isinstance(row, DurationProfile) and row.capability_id == ids["capability_id"]
                or isinstance(row, (ResourceCapability, ResourceAvailabilityWindow)) and row.resource_id == reservation.resource_id
                or isinstance(row, JobResourceRequirement) and row.job_id == reservation.job_id):
                conflict("An active academic reservation protects this record.")


def canonical(data):
    return json.dumps(data, default=str, sort_keys=True, separators=(",", ":")).encode()


def snapshot(db, problem):
    if len(problem.jobs) != 1 or problem.excluded_jobs:
        return None
    candidate = problem.jobs[0]
    if candidate.duration_profile_provenance != "SYNTHETIC":
        return None
    job = db.get(Job, candidate.job_id)
    box = db.get(Container, job.container_id)
    visit = db.get(VesselVisit, box.visit_id) if box.visit_id else None
    ids = sorted(option.resource_id for option in candidate.resource_options)
    config = []
    for model in (ResourceCapability, ResourceAvailabilityWindow):
        rows = db.scalars(select(model).where(model.resource_id.in_(ids)).order_by(model.id))
        config.extend([[str(getattr(row, col.name)) for col in model.__table__.columns] for row in rows])
    return dict(job_version=job.version, container_version=box.version, container_id=box.id,
                visit_id=box.visit_id, visit_version=visit.version if visit else None,
                capability_id=candidate.required_capability_id,
                fingerprint=hashlib.sha256(canonical([asdict(candidate), config,
                    [(rid, db.get(Resource, rid).version) for rid in ids],
                    [asdict(r) for r in problem.active_reservations]])).hexdigest())


def signature(body):
    root = get_settings().auth_secret.get_secret_value().encode()
    derived_key = hmac.new(root, b"portsync-academic-plan-v1-key", hashlib.sha256).digest()
    return hmac.new(derived_key, b"portsync-academic-plan-v1\0" + body, hashlib.sha256).hexdigest()


def seal(data):
    data = dict(data, instance=str(get_settings().demo_instance_id))
    body = base64.urlsafe_b64encode(canonical(data))
    return body.decode() + "." + signature(body)


def unseal(token):
    body, _, sig = token.partition(".")
    if not body or not body.isascii() or not sig.isascii() or not hmac.compare_digest(signature(body.encode()), sig):
        conflict("Invalid proposal signature")
    try:
        data = json.loads(base64.urlsafe_b64decode(body))
    except Exception as exc:
        raise HTTPException(409, "Invalid proposal payload") from exc
    if data.get("instance") != str(get_settings().demo_instance_id):
        conflict("Proposal belongs to another academic instance")
    return data

"""Transactional, synthetic rail staging scenario for the isolated academic database."""

import argparse
from datetime import datetime, timedelta
import json

from psycopg.types.range import Range
from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.core.database import get_session_factory, require_academic_database
from app.core.events import record_event
from app.models import (
    Base, Capability, Container, Dispatch, DurationProfile, Event, Job, JobResourceRequirement,
    Resource, ResourceAvailabilityWindow, ResourceCapability, User, Vessel, VesselVisit, YardSlot,
)
from app.scheduling.academic_policy import (
    ACADEMIC_BAYS, ACADEMIC_OPERATION, ACADEMIC_ROLE, ACADEMIC_SECONDS, ACADEMIC_SOURCE,
)

PERIOD = timedelta(days=7)


def _insert(db, row):
    db.add(row)
    db.flush()
    record_event(db, entity_type=row.__tablename__.upper(), entity_id=str(row.id),
                 event_type="SYNTHETIC_SEED", actor=None, details={"source": ACADEMIC_SOURCE})
    return row


def _account(db, role):
    email = role.lower().replace("_", "-") + "@academic.example.test"
    return db.scalars(select(User).where(User.email == email, User.role == role,
                                         User.active.is_(True), User.account_status == "ACTIVE")).one()


def _dataset(db, start, admin, operator):
    for kind, ids in (
        ("BERTH", [f"B{i}" for i in range(1, 5)]), ("CRANE", [f"C{i}" for i in range(1, 5)]),
        ("TRUCK", [f"T{i:02}" for i in range(1, 17)]), ("RAIL_BAY", ACADEMIC_BAYS), ("GATE", ["G1"]),
    ):
        for resource_id in ids:
            _insert(db, Resource(id=resource_id, type=kind, status="AVAILABLE",
                                 position={"source": "synthetic"}))
    visits = []
    for i in range(1, 4):
        vessel = _insert(db, Vessel(name=f"SYNTHETIC Academic Vessel {i}", imo=f"SYN-ACA-{i}"))
        visits.append(_insert(db, VesselVisit(vessel_id=vessel.id, eta=start-timedelta(hours=3),
                                              ata=start-timedelta(hours=2), status="OPERATING")))
    slots = [_insert(db, YardSlot(id=f"ACA-Y{i}", block="ACADEMIC", capacity=2,
                                  occupied=int(i <= 4))) for i in range(1, 9)]
    capability = _insert(db, Capability(code=ACADEMIC_OPERATION, description=ACADEMIC_SOURCE,
                                        created_by=admin.id))
    jobs = []
    for i in range(12):
        waiting = i < 8
        origin = "SYNTHETIC_QUAYSIDE" if waiting else slots[i-8].id
        container = _insert(db, Container(id=f"ACA-C{i+1:02}", visit_id=visits[i % 3].id,
                              type="SYNTHETIC_CONTAINER", size_ft=20, weight_kg=12000,
                              origin=origin, destination="SYNTHETIC_RAIL_TERMINAL",
                              status="WAITING" if waiting else "STORED", clearance="CLEARED",
                              yard_slot_id=None if waiting else origin))
        if waiting:
            job = _insert(db, Job(container_id=container.id, origin=origin, destination="RAIL_STAGING",
                                  release_at=start, ready_at=start, deadline_at=start+PERIOD))
            _insert(db, JobResourceRequirement(job_id=job.id, role_code=ACADEMIC_ROLE,
                       operation_code=ACADEMIC_OPERATION, capability_id=capability.id, created_by=operator.id))
            jobs.append(job.id)
        elif i < 11:
            _insert(db, Dispatch(container_id=container.id, mode="RAIL", bay_id=ACADEMIC_BAYS[i % 2],
                                 destination=container.destination, planned_at=start+timedelta(hours=2)))
    return capability, jobs


def _period(db, start, capability, admin, version, jobs):
    end = start + PERIOD
    period = Range(start, end, bounds="[)")
    for bay in ACADEMIC_BAYS:
        _insert(db, ResourceCapability(resource_id=bay, capability_id=capability.id,
                                       effective_period=period, source=ACADEMIC_SOURCE, created_by=admin.id))
        _insert(db, ResourceAvailabilityWindow(resource_id=bay, period=period, kind="AVAILABLE",
                                               source=ACADEMIC_SOURCE, created_by=admin.id))
    profile = _insert(db, DurationProfile(operation_code=ACADEMIC_OPERATION, role_code=ACADEMIC_ROLE,
                      capability_id=capability.id, version=version, duration_value=ACADEMIC_SECONDS,
                      duration_unit="SECOND", effective_period=period, provenance_type="SYNTHETIC",
                      source=ACADEMIC_SOURCE, approval_status="DRAFT", created_by=admin.id))
    manifest = dict(source=ACADEMIC_SOURCE, starts_at=start.isoformat(), ends_at=end.isoformat(),
                    job_ids=jobs, capability_id=capability.id, profile_id=profile.id, version=version)
    record_event(db, entity_type="ACADEMIC_FIXTURE", entity_id=ACADEMIC_SOURCE,
                 event_type="ACADEMIC_PLANNING_WINDOW", actor=None, details=manifest)
    return manifest


def _apply(db, refresh):
    db.execute(text("SELECT pg_advisory_xact_lock(741932807)"))
    latest = db.scalar(select(Event).where(Event.type == "ACADEMIC_PLANNING_WINDOW",
                       Event.entity_id == ACADEMIC_SOURCE).order_by(Event.id.desc()).limit(1))
    if latest and not refresh:
        return latest.details
    start = db.scalar(select(func.clock_timestamp())).replace(microsecond=0)
    admin = _account(db, "ADMIN")
    if refresh:
        if latest is None or start < datetime.fromisoformat(latest.details["ends_at"]):
            raise ValueError("Refresh requires an expired academic fixture window")
        previous = latest.details
        capability = db.get(Capability, previous["capability_id"], with_for_update=True)
        if capability is None or not capability.active:
            raise ValueError("Fixture capability is missing or inactive")
        old_start = datetime.fromisoformat(previous["starts_at"])
        old_end = datetime.fromisoformat(previous["ends_at"])
        old_period = Range(old_start, old_end, bounds="[)")
        for bay in ACADEMIC_BAYS:
            for model, column in ((ResourceCapability, ResourceCapability.effective_period),
                                  (ResourceAvailabilityWindow, ResourceAvailabilityWindow.period)):
                stmt = select(model).where(model.resource_id == bay, column == old_period,
                                           model.source == ACADEMIC_SOURCE, model.status == "ACTIVE")
                if model is ResourceCapability:
                    stmt = stmt.where(model.capability_id == capability.id)
                else:
                    stmt = stmt.where(model.kind == "AVAILABLE")
                if db.scalar(stmt.with_for_update()) is None:
                    raise ValueError("Prior academic grant or availability was changed")
        return _period(db, start, capability, admin, previous["version"]+1, previous["job_ids"])
    capability, jobs = _dataset(db, start, admin, _account(db, "PORT_OPERATOR"))
    return _period(db, start, capability, admin, 1, jobs)


def _apply_evaluation(db, admin_id, operator_id):
    db.execute(text("SELECT pg_advisory_xact_lock(741932807)"))
    manifest = db.scalar(select(Event).where(
        Event.type == "EVALUATION_FIXTURE_CREATED", Event.entity_id == ACADEMIC_SOURCE,
    ))
    if manifest is not None:
        return manifest.details
    operational_tables = [table for table in Base.metadata.sorted_tables if table.name not in {"users", "events"}]
    tables = ", ".join(sorted(table.name for table in operational_tables))
    db.execute(text(f"LOCK TABLE {tables}, events IN SHARE ROW EXCLUSIVE MODE"))
    if any(db.scalar(select(1).select_from(table).limit(1)) for table in operational_tables) or db.scalar(
        select(Event.id).where(Event.entity_type != "USER").limit(1),
    ) is not None:
        raise ValueError("The evaluation fixture requires an empty operational database")
    admin = db.get(User, admin_id)
    operator = db.get(User, operator_id)
    for account, role in ((admin, "ADMIN"), (operator, "PORT_OPERATOR")):
        if not account or not account.active or (account.role, account.account_status) != (role, "ACTIVE"):
            raise ValueError(f"Fixture attribution requires an existing approved {role} account")
    start = db.scalar(select(func.clock_timestamp())).replace(microsecond=0)
    capability, jobs = _dataset(db, start, admin, operator)
    manifest = _period(db, start, capability, admin, 1, jobs)
    record_event(db, entity_type="ACADEMIC_FIXTURE", entity_id=ACADEMIC_SOURCE,
                 event_type="EVALUATION_FIXTURE_CREATED", actor=None, details=manifest)
    return manifest


def run(refresh=False, *, admin_id=None, operator_id=None):
    if get_settings().evaluation_mvp:
        if refresh or admin_id is None or operator_id is None:
            raise ValueError("Evaluation initialization requires --admin-id and --operator-id")
        with get_session_factory().begin() as db:
            return _apply_evaluation(db, admin_id, operator_id)
    require_academic_database()
    with get_session_factory().begin() as db:
        return _apply(db, refresh)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-expired", action="store_true")
    parser.add_argument("--admin-id", type=int)
    parser.add_argument("--operator-id", type=int)
    args = parser.parse_args()
    print(json.dumps(run(args.refresh_expired, admin_id=args.admin_id, operator_id=args.operator_id), indent=2))

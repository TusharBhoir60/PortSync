from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Container,
    Dispatch,
    Job,
    Reservation,
    Resource,
    Vessel,
    VesselVisit,
    YardSlot,
)
from app.operations.rules import dispatch_bay_type_is_compatible, yard_capacity_allows_assignments
from app.schemas.operational_validation import (
    OperationalValidationRequest,
    OperationalValidationResponse,
    ValidationFinding,
)


def validate_operational_request(
    db: Session, request: OperationalValidationRequest
) -> OperationalValidationResponse:
    """Validate persisted references and proposed assignments without writing state."""
    findings: list[ValidationFinding] = []
    assessed: set[str] = set()
    not_assessed: set[str] = set()

    def add(
        code: str,
        entity_type: str,
        entity_id: str | int,
        message: str,
        constraint: str,
        suggestion: str | None = None,
        severity: str = "ERROR",
    ) -> None:
        findings.append(
            ValidationFinding(
                code=code,
                severity=severity,  # type: ignore[arg-type]
                entity_type=entity_type,
                entity_id=str(entity_id),
                message=message,
                constraint=constraint,
                suggested_correction=suggestion,
            )
        )

    resource_ids = set(request.resource_ids)
    resource_ids.update(candidate.resource_id for candidate in request.reservations)
    resource_ids.update(candidate.bay_id for candidate in request.dispatches if candidate.bay_id)
    resources = {
        row.id: row
        for row in db.scalars(select(Resource).where(Resource.id.in_(resource_ids))).all()
    } if resource_ids else {}

    for resource_id in request.resource_ids:
        assessed.add("resource_exists")
        assessed.add("resource_operational_status")
        resource = resources.get(resource_id)
        if resource is None:
            add("RESOURCE_NOT_FOUND", "RESOURCE", resource_id, "Resource does not exist.", "resource_exists")
        elif resource.status != "AVAILABLE":
            add(
                "RESOURCE_NOT_AVAILABLE", "RESOURCE", resource_id,
                f"Resource status is {resource.status}; only AVAILABLE resources pass this availability check.",
                "resource_operational_status",
                "Select a resource whose persisted status is AVAILABLE.",
            )

    visit_ids = set(request.visit_ids)
    visit_ids.update(candidate.visit_id for candidate in request.reservations if candidate.visit_id is not None)
    visits = {
        row.id: row
        for row in db.scalars(select(VesselVisit).where(VesselVisit.id.in_(visit_ids))).all()
    } if visit_ids else {}
    vessel_ids = {visit.vessel_id for visit in visits.values()}
    vessels = {
        row.id: row for row in db.scalars(select(Vessel).where(Vessel.id.in_(vessel_ids))).all()
    } if vessel_ids else {}
    for visit_id in request.visit_ids:
        assessed.add("vessel_visit_exists_and_references_vessel")
        visit = visits.get(visit_id)
        if visit is None:
            add("VESSEL_VISIT_NOT_FOUND", "VESSEL_VISIT", visit_id, "Vessel visit does not exist.", "vessel_visit_exists")
        elif visit.vessel_id not in vessels:
            add("VISIT_VESSEL_NOT_FOUND", "VESSEL_VISIT", visit_id, "Visit references a missing vessel.", "visit_vessel_reference")

    container_ids = set(request.container_ids)
    container_ids.update(candidate.container_id for candidate in request.yard_assignments)
    container_ids.update(candidate.container_id for candidate in request.dispatches)
    containers = {
        row.id: row
        for row in db.scalars(select(Container).where(Container.id.in_(container_ids))).all()
    } if container_ids else {}
    referenced_visit_ids = {row.visit_id for row in containers.values() if row.visit_id is not None}
    referenced_slot_ids = {row.yard_slot_id for row in containers.values() if row.yard_slot_id is not None}
    visit_ids.update(referenced_visit_ids)
    if referenced_visit_ids:
        missing_visit_rows = db.scalars(
            select(VesselVisit).where(VesselVisit.id.in_(referenced_visit_ids))
        ).all()
        visits.update({row.id: row for row in missing_visit_rows})
    slot_ids = referenced_slot_ids | {candidate.yard_slot_id for candidate in request.yard_assignments}
    slots = {
        row.id: row for row in db.scalars(select(YardSlot).where(YardSlot.id.in_(slot_ids))).all()
    } if slot_ids else {}

    for container_id in request.container_ids:
        assessed.add("container_exists_and_reference_consistency")
        container = containers.get(container_id)
        if container is None:
            add("CONTAINER_NOT_FOUND", "CONTAINER", container_id, "Container does not exist.", "container_exists")
            continue
        if container.visit_id is not None and container.visit_id not in visits:
            add("CONTAINER_VISIT_NOT_FOUND", "CONTAINER", container_id, "Container references a missing vessel visit.", "container_visit_reference")
        if container.yard_slot_id is not None and container.yard_slot_id not in slots:
            add("CONTAINER_YARD_SLOT_NOT_FOUND", "CONTAINER", container_id, "Container references a missing yard slot.", "container_yard_slot_reference")

    for container in containers.values():
        if container.visit_id is not None and container.visit_id not in visits:
            add("CONTAINER_VISIT_NOT_FOUND", "CONTAINER", container.id, "Container references a missing vessel visit.", "container_visit_reference")
        if container.yard_slot_id is not None and container.yard_slot_id not in slots:
            add("CONTAINER_YARD_SLOT_NOT_FOUND", "CONTAINER", container.id, "Container references a missing yard slot.", "container_yard_slot_reference")

    job_ids = set(request.job_ids)
    job_ids.update(candidate.job_id for candidate in request.reservations if candidate.job_id is not None)
    jobs = {
        row.id: row for row in db.scalars(select(Job).where(Job.id.in_(job_ids))).all()
    } if job_ids else {}
    job_container_ids = {job.container_id for job in jobs.values()}
    job_containers = {
        row.id: row for row in db.scalars(select(Container).where(Container.id.in_(job_container_ids))).all()
    } if job_container_ids else {}
    for job_id in request.job_ids:
        assessed.add("job_exists_and_container_reference")
        not_assessed.add("job dependencies and sequencing: the Job schema has no dependency/precedence representation")
        job = jobs.get(job_id)
        if job is None:
            add("JOB_NOT_FOUND", "JOB", job_id, "Job does not exist.", "job_exists")
        elif job.container_id not in job_containers:
            add("JOB_CONTAINER_NOT_FOUND", "JOB", job_id, "Job references a missing container.", "job_container_reference")

    for job in jobs.values():
        if job.container_id not in job_containers:
            add("JOB_CONTAINER_NOT_FOUND", "JOB", job.id, "Job references a missing container.", "job_container_reference")

    if request.yard_assignments:
        assessed.update({"yard_slot_exists", "yard_occupancy_counter_consistency", "yard_slot_capacity"})
        not_assessed.add("container-to-yard-slot size/type compatibility: no compatibility rule is defined by the schema")
        assignment_counts: Counter[str] = Counter()
        assigned_containers: set[str] = set()
        for assignment in request.yard_assignments:
            if assignment.container_id in assigned_containers:
                add("DUPLICATE_CONTAINER_ASSIGNMENT", "CONTAINER", assignment.container_id,
                    "A container appears more than once in the proposed yard assignments.", "one_proposed_slot_per_container")
                continue
            assigned_containers.add(assignment.container_id)
            container = containers.get(assignment.container_id)
            slot = slots.get(assignment.yard_slot_id)
            if container is None:
                add("CONTAINER_NOT_FOUND", "CONTAINER", assignment.container_id, "Container does not exist.", "container_exists")
            if slot is None:
                add("YARD_SLOT_NOT_FOUND", "YARD_SLOT", assignment.yard_slot_id, "Yard slot does not exist.", "yard_slot_exists")
                continue
            if container is not None and container.yard_slot_id != slot.id:
                assignment_counts[slot.id] += 1

        for slot_id, additions in assignment_counts.items():
            slot = slots[slot_id]
            actual = db.scalar(select(func.count(Container.id)).where(Container.yard_slot_id == slot_id)) or 0
            if actual != slot.occupied:
                add("YARD_OCCUPANCY_INCONSISTENT", "YARD_SLOT", slot_id,
                    "Persisted occupancy does not match the number of assigned containers.",
                    "yard_occupancy_counter_consistency",
                    "Reconcile the slot through the existing controlled yard workflow before planning.")
            elif not yard_capacity_allows_assignments(occupied=slot.occupied, capacity=slot.capacity, additions=additions):
                add("YARD_SLOT_CAPACITY_EXCEEDED", "YARD_SLOT", slot_id,
                    "Proposed container assignments exceed the slot's remaining persisted capacity.",
                    "yard_slot_capacity")

    if request.dispatches:
        assessed.update({"dispatch_container_exists", "rail_dispatch_bay_type"})
    for dispatch in request.dispatches:
        if dispatch.container_id not in containers:
            add("CONTAINER_NOT_FOUND", "CONTAINER", dispatch.container_id, "Container does not exist.", "dispatch_container_exists")
        if dispatch.bay_id is None:
            if dispatch.mode == "ROAD":
                not_assessed.add("ROAD dispatch bay requirement and bay time occupancy are undefined")
            continue
        bay = resources.get(dispatch.bay_id)
        if bay is None:
            add("DISPATCH_BAY_NOT_FOUND", "RESOURCE", dispatch.bay_id, "Dispatch bay resource does not exist.", "dispatch_bay_exists")
        elif not dispatch_bay_type_is_compatible(dispatch.mode, bay.type):
            add("INVALID_DISPATCH_BAY_TYPE", "RESOURCE", dispatch.bay_id,
                "A RAIL dispatch bay must reference a RAIL_BAY resource.", "rail_dispatch_bay_type",
                "Select a resource whose type is RAIL_BAY.")
        elif dispatch.mode == "ROAD":
            not_assessed.add("ROAD dispatch bay requirement and bay time occupancy are undefined")

    reservation_owner_resources: dict[tuple[str, str], set[str]] = defaultdict(set)
    candidate_by_resource: dict[str, list[tuple[int, object]]] = defaultdict(list)
    for index, candidate in enumerate(request.reservations):
        assessed.update({"reservation_owner_reference", "resource_exists_and_operational_status", "active_reservation_overlap"})
        resource = resources.get(candidate.resource_id)
        if resource is None:
            add("RESOURCE_NOT_FOUND", "RESOURCE", candidate.resource_id, "Resource does not exist.", "resource_exists")
        elif resource.status != "AVAILABLE":
            add("RESOURCE_NOT_AVAILABLE", "RESOURCE", candidate.resource_id,
                f"Resource status is {resource.status}; only AVAILABLE resources pass this availability check.",
                "resource_operational_status", "Select a resource whose persisted status is AVAILABLE.")

        if candidate.job_id is not None:
            owner_kind, owner_id = "JOB", str(candidate.job_id)
            owner = jobs.get(candidate.job_id)
            if owner is None:
                add("JOB_NOT_FOUND", owner_kind, owner_id, "Reservation references a missing job.", "reservation_owner_reference")
            else:
                if owner.status in {"COMPLETED", "CANCELLED"}:
                    add("JOB_NOT_SCHEDULABLE", owner_kind, owner_id,
                        f"A {owner.status.lower()} job cannot receive a proposed reservation.", "reservation_owner_state")
                reservation_owner_resources[(owner_kind, owner_id)].add(candidate.resource_id)
                not_assessed.add("job dependencies, release/deadline feasibility, and sequencing: required timing semantics are not fully specified")
                not_assessed.add("job-to-resource type compatibility: no job/resource compatibility representation is defined")
        else:
            owner_kind, owner_id = "VESSEL_VISIT", str(candidate.visit_id)
            owner = visits.get(candidate.visit_id)
            if owner is None:
                add("VESSEL_VISIT_NOT_FOUND", owner_kind, owner_id, "Reservation references a missing vessel visit.", "reservation_owner_reference")
            else:
                if owner.status in {"COMPLETED", "CANCELLED"}:
                    add("VISIT_NOT_SCHEDULABLE", owner_kind, owner_id,
                        f"A {owner.status.lower()} vessel visit cannot receive a proposed reservation.", "reservation_owner_state")
                reservation_owner_resources[(owner_kind, owner_id)].add(candidate.resource_id)
                not_assessed.add("vessel visit ETA/ATA/departure reservation windows and berth duration: scheduling semantics are not defined")
                if resource is not None and resource.type != "BERTH":
                    not_assessed.add("vessel visit/resource type compatibility: visit reservation resource type is not constrained by the schema")

        if resource is not None and resource.type in {"CRANE", "TRUCK"}:
            not_assessed.add("required equipment telemetry freshness and health/fuel thresholds: required readings and freshness limits are not defined")

        candidate_by_resource[candidate.resource_id].append((index, candidate))
        if resource is not None:
            overlapping_id = db.scalar(
                select(Reservation.id)
                .where(
                    Reservation.resource_id == candidate.resource_id,
                    Reservation.status == "ACTIVE",
                    Reservation.period.op("&&")(
                        func.tstzrange(candidate.starts_at, candidate.ends_at, "[)")
                    ),
                )
                .limit(1)
            )
            if overlapping_id is not None:
                add("RESOURCE_RESERVATION_CONFLICT", "RESOURCE", candidate.resource_id,
                    "The proposed interval overlaps an existing ACTIVE reservation.", "active_reservation_overlap")

    for candidates in candidate_by_resource.values():
        for index in range(len(candidates)):
            _, first = candidates[index]
            for _, second in candidates[index + 1 :]:
                if first.starts_at < second.ends_at and second.starts_at < first.ends_at:
                    add("PROPOSED_RESERVATION_CONFLICT", "RESOURCE", first.resource_id,
                        "Two proposed intervals overlap for the same resource.", "proposed_reservation_non_overlap")
                    break

    for (owner_kind, owner_id), assigned_resources in reservation_owner_resources.items():
        if len(assigned_resources) > 1:
            not_assessed.add(
                f"resource-pair compatibility for {owner_kind} {owner_id}: compatibility pair direction and limits are undefined"
            )

    has_errors = any(finding.severity == "ERROR" for finding in findings)
    if has_errors:
        status = "INVALID"
        valid: bool | None = False
    elif not_assessed:
        status = "INDETERMINATE"
        valid = None
    else:
        status = "VALID"
        valid = True
    return OperationalValidationResponse(
        valid=valid,
        status=status,  # type: ignore[arg-type]
        findings=findings,
        not_assessed=sorted(not_assessed),
        assessed_rules=sorted(assessed),
    )

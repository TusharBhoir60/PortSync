from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_roles
from app.api.operational_common import conflict, make_page, require_status_transition, require_version
from app.core.events import record_event
from app.models import Container, Dispatch, Job, User, VesselVisit, YardSlot
from app.operations.rules import yard_capacity_allows_assignments
from app.schemas.common import Page
from app.schemas.entities import ClearanceStatus, ContainerCreate, ContainerRead, ContainerStatus, ContainerUpdate

router = APIRouter(prefix="/containers", tags=["containers"])
_CONTAINER_TRANSITIONS = {
    "WAITING": set(),
    "ALLOCATED": set(),
    "MOVING": set(),
    "STORED": set(),
    "DISPATCHED": set(),
}


def _lock_slots(db: Session, slot_ids: set[str]) -> dict[str, YardSlot]:
    if not slot_ids:
        return {}
    rows = db.scalars(select(YardSlot).where(YardSlot.id.in_(slot_ids)).order_by(YardSlot.id).with_for_update()).all()
    return {row.id: row for row in rows}


def _assert_occupancy_consistent(db: Session, slots: dict[str, YardSlot]) -> None:
    for slot in slots.values():
        assigned = db.scalar(select(func.count(Container.id)).where(Container.yard_slot_id == slot.id)) or 0
        if assigned != slot.occupied:
            raise conflict(
                "OCCUPANCY_INCONSISTENT",
                "Yard slot occupancy counter does not match assigned containers",
                {"yard_slot_id": slot.id, "occupied": slot.occupied, "assigned_containers": assigned},
            )


def _occupancy_event(db: Session, slot: YardSlot, actor: User, delta: int, container_id: str) -> None:
    slot.occupied += delta
    record_event(
        db,
        entity_type="YARD_SLOT",
        entity_id=slot.id,
        event_type="YARD_SLOT_OCCUPANCY_CHANGED",
        actor=actor,
        details={"container_id": container_id, "delta": delta, "occupied": slot.occupied},
    )


@router.get("", response_model=Page[ContainerRead])
async def list_containers(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    container_status: ContainerStatus | None = Query(None, alias="status"),
    clearance: ClearanceStatus | None = Query(None),
    visit_id: int | None = Query(None, gt=0),
    yard_slot_id: str | None = Query(None, min_length=1, max_length=64),
    search: str | None = Query(None, min_length=1, max_length=64),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[ContainerRead]:
    query = db.query(Container)
    if container_status:
        query = query.filter(Container.status == container_status)
    if clearance:
        query = query.filter(Container.clearance == clearance)
    if visit_id is not None:
        query = query.filter(Container.visit_id == visit_id)
    if yard_slot_id:
        query = query.filter(Container.yard_slot_id == yard_slot_id)
    if search:
        query = query.filter(Container.id.ilike(f"%{search}%"))
    return make_page(query.order_by(Container.id), page=page, page_size=page_size)


@router.post("", response_model=ContainerRead, status_code=status.HTTP_201_CREATED)
async def create_container(
    payload: ContainerCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Container:
    if actor.role != "YARD_OPERATOR":
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Yard operator role is required to register containers", "details": {}},
        )
    if payload.clearance != "PENDING":
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Container clearance must be updated separately by customs dispatch", "details": {}},
        )
    if payload.visit_id is not None and db.get(VesselVisit, payload.visit_id) is None:
        raise conflict("INVALID_REFERENCE", "visit_id does not identify a vessel visit", {"visit_id": payload.visit_id})
    slots = _lock_slots(db, {payload.yard_slot_id} if payload.yard_slot_id else set())
    _assert_occupancy_consistent(db, slots)
    slot = slots.get(payload.yard_slot_id) if payload.yard_slot_id else None
    if payload.yard_slot_id and slot is None:
        raise conflict("INVALID_REFERENCE", "yard_slot_id does not identify a yard slot", {"yard_slot_id": payload.yard_slot_id})
    if slot is not None and not yard_capacity_allows_assignments(occupied=slot.occupied, capacity=slot.capacity):
        raise conflict("YARD_SLOT_FULL", "Yard slot has no remaining capacity", {"yard_slot_id": slot.id})
    container = Container(**payload.model_dump())
    try:
        db.add(container)
        db.flush()
        if slot is not None:
            _occupancy_event(db, slot, actor, 1, container.id)
        record_event(db, entity_type="CONTAINER", entity_id=container.id, event_type="CONTAINER_CREATED", actor=actor)
        db.commit()
        return container
    except IntegrityError as exc:
        db.rollback()
        raise conflict("INVALID_RECORD", "Container ID is duplicated or a referenced record is invalid") from exc


@router.get("/{container_id}", response_model=ContainerRead)
async def get_container(
    container_id: str,
    response: Response,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Container:
    container = db.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Container not found")
    response.headers["ETag"] = f'"{container.version}"'
    return container


@router.patch("/{container_id}", response_model=ContainerRead)
async def update_container(
    container_id: str,
    payload: ContainerUpdate,
    response: Response,
    if_match: str | None = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> Container:
    container = db.scalar(select(Container).where(Container.id == container_id).with_for_update())
    if container is None:
        raise HTTPException(status_code=404, detail="Container not found")
    require_version(container.version, if_match)
    changes = payload.model_dump(exclude_unset=True)
    if "clearance" in changes:
        if len(changes) != 1 or actor.role != "CUSTOMS_DISPATCH":
            raise HTTPException(
                status_code=403,
                detail={"code": "FORBIDDEN", "message": "Only customs dispatch may change clearance, as a standalone update", "details": {}},
            )
    elif actor.role != "YARD_OPERATOR":
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Yard operator role is required to update container records", "details": {}},
        )
    require_status_transition(container.status, changes.get("status"), allowed=_CONTAINER_TRANSITIONS)
    if "visit_id" in changes and changes["visit_id"] is not None and db.get(VesselVisit, changes["visit_id"]) is None:
        raise conflict("INVALID_REFERENCE", "visit_id does not identify a vessel visit", {"visit_id": changes["visit_id"]})
    old_slot_id = container.yard_slot_id
    new_slot_id = changes.get("yard_slot_id", old_slot_id)
    slots = _lock_slots(db, {slot_id for slot_id in (old_slot_id, new_slot_id) if slot_id is not None})
    _assert_occupancy_consistent(db, slots)
    if old_slot_id is not None and old_slot_id not in slots:
        raise conflict("INVALID_REFERENCE", "Container references a missing yard slot", {"yard_slot_id": old_slot_id})
    new_slot = slots.get(new_slot_id) if new_slot_id is not None else None
    if new_slot_id is not None and new_slot is None:
        raise conflict("INVALID_REFERENCE", "yard_slot_id does not identify a yard slot", {"yard_slot_id": new_slot_id})
    if new_slot_id != old_slot_id and new_slot is not None and not yard_capacity_allows_assignments(
        occupied=new_slot.occupied, capacity=new_slot.capacity
    ):
        raise conflict("YARD_SLOT_FULL", "Yard slot has no remaining capacity", {"yard_slot_id": new_slot.id})
    for key, value in changes.items():
        setattr(container, key, value)
    container.version += 1
    try:
        if new_slot_id != old_slot_id:
            if old_slot_id is not None:
                _occupancy_event(db, slots[old_slot_id], actor, -1, container.id)
            if new_slot is not None:
                _occupancy_event(db, new_slot, actor, 1, container.id)
        record_event(db, entity_type="CONTAINER", entity_id=container.id, event_type="CONTAINER_UPDATED", actor=actor,
                     details={"fields": sorted(changes)})
        db.commit()
        response.headers["ETag"] = f'"{container.version}"'
        return container
    except IntegrityError as exc:
        db.rollback()
        raise conflict("INVALID_RECORD", "Container update violates a database constraint") from exc


@router.delete("/{container_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_container(
    container_id: str,
    if_match: str | None = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("YARD_OPERATOR")),
) -> Response:
    container = db.scalar(select(Container).where(Container.id == container_id).with_for_update())
    if container is None:
        raise HTTPException(status_code=404, detail="Container not found")
    require_version(container.version, if_match)
    if db.scalar(select(Job.id).where(Job.container_id == container_id).limit(1)) is not None or db.scalar(
        select(Dispatch.id).where(Dispatch.container_id == container_id).limit(1)
    ) is not None:
        raise conflict("CONTAINER_IN_USE", "Container with jobs or dispatch history cannot be deleted")
    if container.yard_slot_id is not None:
        slots = _lock_slots(db, {container.yard_slot_id})
        _assert_occupancy_consistent(db, slots)
        slot = slots.get(container.yard_slot_id)
        if slot is None or slot.occupied < 1:
            raise conflict("OCCUPANCY_INCONSISTENT", "Container and yard slot occupancy are inconsistent")
        _occupancy_event(db, slot, actor, -1, container.id)
    record_event(db, entity_type="CONTAINER", entity_id=container.id, event_type="CONTAINER_DELETED", actor=actor)
    db.delete(container)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("CONTAINER_IN_USE", "Container is referenced by operational history") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_roles
from app.api.operational_common import conflict, make_page
from app.core.events import record_event
from app.models import Container, User, YardSlot
from app.schemas.common import Page
from app.schemas.entities import YardSlotCreate, YardSlotRead, YardSlotUpdate

router = APIRouter(prefix="/yard", tags=["yard"])


@router.get("", response_model=Page[YardSlotRead])
async def list_yard_slots(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    block: str | None = Query(None, min_length=1, max_length=64),
    search: str | None = Query(None, min_length=1, max_length=64),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[YardSlotRead]:
    query = db.query(YardSlot)
    if block:
        query = query.filter(YardSlot.block == block)
    if search:
        query = query.filter(YardSlot.id.ilike(f"%{search}%"))
    return make_page(query.order_by(YardSlot.block, YardSlot.id), page=page, page_size=page_size)


@router.post("", response_model=YardSlotRead, status_code=status.HTTP_201_CREATED)
async def create_yard_slot(
    payload: YardSlotCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("YARD_OPERATOR")),
) -> YardSlot:
    slot = YardSlot(**payload.model_dump())
    try:
        db.add(slot)
        db.flush()
        record_event(db, entity_type="YARD_SLOT", entity_id=slot.id, event_type="YARD_SLOT_CREATED", actor=actor)
        db.commit()
        return slot
    except IntegrityError as exc:
        db.rollback()
        raise conflict("CONFLICT", "Yard slot ID already exists or violates a database constraint") from exc


@router.get("/{slot_id}", response_model=YardSlotRead)
async def get_yard_slot(
    slot_id: str,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> YardSlot:
    slot = db.get(YardSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Yard slot not found")
    return slot


@router.patch("/{slot_id}", response_model=YardSlotRead)
async def update_yard_slot(
    slot_id: str,
    payload: YardSlotUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("YARD_OPERATOR")),
) -> YardSlot:
    slot = db.scalar(select(YardSlot).where(YardSlot.id == slot_id).with_for_update())
    if slot is None:
        raise HTTPException(status_code=404, detail="Yard slot not found")
    assigned = db.scalar(select(func.count(Container.id)).where(Container.yard_slot_id == slot_id)) or 0
    if assigned != slot.occupied:
        raise conflict("OCCUPANCY_INCONSISTENT", "Yard slot occupancy counter does not match assigned containers",
                       {"occupied": slot.occupied, "assigned_containers": assigned})
    changes = payload.model_dump(exclude_unset=True)
    if "capacity" in changes and changes["capacity"] < slot.occupied:
        raise conflict("CAPACITY_BELOW_OCCUPANCY", "capacity cannot be lower than current occupancy", {"occupied": slot.occupied})
    for key, value in changes.items():
        setattr(slot, key, value)
    try:
        record_event(db, entity_type="YARD_SLOT", entity_id=slot.id, event_type="YARD_SLOT_UPDATED", actor=actor,
                     details={"fields": sorted(changes)})
        db.commit()
        return slot
    except IntegrityError as exc:
        db.rollback()
        raise conflict("INVALID_RECORD", "Yard slot violates a database constraint") from exc


@router.delete("/{slot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_yard_slot(
    slot_id: str,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("YARD_OPERATOR")),
) -> Response:
    slot = db.scalar(select(YardSlot).where(YardSlot.id == slot_id).with_for_update())
    if slot is None:
        raise HTTPException(status_code=404, detail="Yard slot not found")
    assigned = db.scalar(select(func.count(Container.id)).where(Container.yard_slot_id == slot_id)) or 0
    if assigned != slot.occupied:
        raise conflict("OCCUPANCY_INCONSISTENT", "Yard slot occupancy counter does not match assigned containers",
                       {"occupied": slot.occupied, "assigned_containers": assigned})
    if assigned or slot.occupied:
        raise conflict("YARD_SLOT_IN_USE", "Yard slot is assigned to a container")
    record_event(db, entity_type="YARD_SLOT", entity_id=slot.id, event_type="YARD_SLOT_DELETED", actor=actor)
    db.delete(slot)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("YARD_SLOT_IN_USE", "Yard slot is referenced by a container") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)

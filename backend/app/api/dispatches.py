from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_roles
from app.api.operational_common import conflict, make_page, require_status_transition
from app.core.events import record_event
from app.models import Container, Dispatch, Resource, User
from app.operations.rules import dispatch_bay_type_is_compatible
from app.schemas.common import Page
from app.schemas.entities import DispatchCreate, DispatchMode, DispatchRead, DispatchStatus, DispatchUpdate

router = APIRouter(prefix="/dispatches", tags=["dispatches"])
_DISPATCH_TRANSITIONS = {"PENDING": {"CANCELLED"}, "DISPATCHED": set(), "CANCELLED": set()}


def _validate_bay(db: Session, mode: str, bay_id: str | None) -> None:
    if bay_id is None:
        return
    bay = db.get(Resource, bay_id)
    if bay is None:
        raise conflict("INVALID_REFERENCE", "bay_id does not identify a resource", {"bay_id": bay_id})
    if not dispatch_bay_type_is_compatible(mode, bay.type):
        raise conflict("INVALID_REFERENCE", "Rail dispatch bay must reference a RAIL_BAY resource", {"bay_id": bay_id})


@router.get("", response_model=Page[DispatchRead])
async def list_dispatches(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    dispatch_status: DispatchStatus | None = Query(None, alias="status"),
    mode: DispatchMode | None = Query(None),
    container_id: str | None = Query(None, min_length=1, max_length=64),
    bay_id: str | None = Query(None, min_length=1, max_length=64),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[DispatchRead]:
    query = db.query(Dispatch)
    if dispatch_status:
        query = query.filter(Dispatch.status == dispatch_status)
    if mode:
        query = query.filter(Dispatch.mode == mode)
    if container_id:
        query = query.filter(Dispatch.container_id == container_id)
    if bay_id:
        query = query.filter(Dispatch.bay_id == bay_id)
    return make_page(query.order_by(Dispatch.planned_at, Dispatch.id), page=page, page_size=page_size)


@router.post("", response_model=DispatchRead, status_code=status.HTTP_201_CREATED)
async def create_dispatch(
    payload: DispatchCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("CUSTOMS_DISPATCH")),
) -> Dispatch:
    if db.get(Container, payload.container_id) is None:
        raise conflict("INVALID_REFERENCE", "container_id does not identify a container", {"container_id": payload.container_id})
    _validate_bay(db, payload.mode, payload.bay_id)
    dispatch = Dispatch(**payload.model_dump())
    try:
        db.add(dispatch)
        db.flush()
        record_event(db, entity_type="DISPATCH", entity_id=str(dispatch.id), event_type="DISPATCH_CREATED", actor=actor,
                     details={"container_id": dispatch.container_id, "mode": dispatch.mode})
        db.commit()
        return dispatch
    except IntegrityError as exc:
        db.rollback()
        raise conflict("INVALID_RECORD", "Dispatch violates a database constraint") from exc


@router.get("/{dispatch_id}", response_model=DispatchRead)
async def get_dispatch(
    dispatch_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Dispatch:
    dispatch = db.get(Dispatch, dispatch_id)
    if dispatch is None:
        raise HTTPException(status_code=404, detail="Dispatch not found")
    return dispatch


@router.patch("/{dispatch_id}", response_model=DispatchRead)
async def update_dispatch(
    dispatch_id: int,
    payload: DispatchUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("CUSTOMS_DISPATCH")),
) -> Dispatch:
    dispatch = db.scalar(select(Dispatch).where(Dispatch.id == dispatch_id).with_for_update())
    if dispatch is None:
        raise HTTPException(status_code=404, detail="Dispatch not found")
    changes = payload.model_dump(exclude_unset=True)
    require_status_transition(dispatch.status, changes.get("status"), allowed=_DISPATCH_TRANSITIONS)
    container_id = changes.get("container_id", dispatch.container_id)
    if "container_id" in changes and db.get(Container, container_id) is None:
        raise conflict("INVALID_REFERENCE", "container_id does not identify a container", {"container_id": container_id})
    next_mode = changes.get("mode", dispatch.mode)
    next_bay_id = changes.get("bay_id", dispatch.bay_id)
    _validate_bay(db, next_mode, next_bay_id)
    for key, value in changes.items():
        setattr(dispatch, key, value)
    try:
        record_event(db, entity_type="DISPATCH", entity_id=str(dispatch.id), event_type="DISPATCH_UPDATED", actor=actor,
                     details={"fields": sorted(changes)})
        db.commit()
        return dispatch
    except IntegrityError as exc:
        db.rollback()
        raise conflict("INVALID_RECORD", "Dispatch update violates a database constraint") from exc


@router.delete("/{dispatch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_dispatch(
    dispatch_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("CUSTOMS_DISPATCH")),
) -> Response:
    dispatch = db.scalar(select(Dispatch).where(Dispatch.id == dispatch_id).with_for_update())
    if dispatch is None:
        raise HTTPException(status_code=404, detail="Dispatch not found")
    require_status_transition(dispatch.status, "CANCELLED", allowed=_DISPATCH_TRANSITIONS)
    dispatch.status = "CANCELLED"
    record_event(db, entity_type="DISPATCH", entity_id=str(dispatch.id), event_type="DISPATCH_CANCELLED", actor=actor)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_roles
from app.api.operational_common import conflict, make_page
from app.core.events import record_event
from app.models import User, Vessel, VesselVisit
from app.schemas.common import Page
from app.schemas.entities import VesselCreate, VesselRead, VesselUpdate

router = APIRouter(prefix="/vessels", tags=["vessels"])


@router.get("", response_model=Page[VesselRead])
async def list_vessels(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = Query(None, min_length=1, max_length=200),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[VesselRead]:
    query = db.query(Vessel)
    if search:
        query = query.filter(Vessel.name.ilike(f"%{search}%") | Vessel.imo.ilike(f"%{search}%"))
    return make_page(query.order_by(Vessel.id), page=page, page_size=page_size)


@router.post("", response_model=VesselRead, status_code=status.HTTP_201_CREATED)
async def create_vessel(
    payload: VesselCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> Vessel:
    vessel = Vessel(imo=payload.imo.strip(), name=payload.name.strip())
    try:
        db.add(vessel)
        db.flush()
        record_event(db, entity_type="VESSEL", entity_id=str(vessel.id), event_type="VESSEL_CREATED", actor=actor)
        db.commit()
        return vessel
    except IntegrityError as exc:
        db.rollback()
        raise conflict("CONFLICT", "Vessel IMO is already registered") from exc


@router.get("/{vessel_id}", response_model=VesselRead)
async def get_vessel(
    vessel_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Vessel:
    vessel = db.get(Vessel, vessel_id)
    if vessel is None:
        raise HTTPException(status_code=404, detail="Vessel not found")
    return vessel


@router.patch("/{vessel_id}", response_model=VesselRead)
async def update_vessel(
    vessel_id: int,
    payload: VesselUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> Vessel:
    vessel = db.get(Vessel, vessel_id, with_for_update=True)
    if vessel is None:
        raise HTTPException(status_code=404, detail="Vessel not found")
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(vessel, key, value.strip())
    try:
        record_event(db, entity_type="VESSEL", entity_id=str(vessel.id), event_type="VESSEL_UPDATED", actor=actor,
                     details={"fields": sorted(changes)})
        db.commit()
        return vessel
    except IntegrityError as exc:
        db.rollback()
        raise conflict("CONFLICT", "Vessel update conflicts with an existing IMO") from exc


@router.delete("/{vessel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vessel(
    vessel_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> Response:
    vessel = db.get(Vessel, vessel_id, with_for_update=True)
    if vessel is None:
        raise HTTPException(status_code=404, detail="Vessel not found")
    if db.scalar(select(VesselVisit.id).where(VesselVisit.vessel_id == vessel_id).limit(1)) is not None:
        raise conflict("VESSEL_IN_USE", "Vessel has visits and cannot be deleted")
    record_event(db, entity_type="VESSEL", entity_id=str(vessel.id), event_type="VESSEL_DELETED", actor=actor)
    db.delete(vessel)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("VESSEL_IN_USE", "Vessel is referenced by operational records") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)

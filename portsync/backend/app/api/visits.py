from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_roles
from app.api.operational_common import conflict, make_page, require_status_transition, require_version
from app.core.events import record_event
from app.models import User, Vessel, VesselVisit
from app.schemas.common import Page
from app.schemas.entities import VesselVisitCreate, VesselVisitRead, VesselVisitUpdate, VisitStatus

router = APIRouter(prefix="/visits", tags=["vessel visits"])
_VISIT_TRANSITIONS = {
    "APPROACHING": {"CANCELLED"},
    "WAITING": {"CANCELLED"},
    "DOCKED": {"CANCELLED"},
    "OPERATING": {"CANCELLED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}


@router.get("", response_model=Page[VesselVisitRead])
async def list_visits(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    vessel_id: int | None = Query(None, gt=0),
    visit_status: VisitStatus | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[VesselVisitRead]:
    query = db.query(VesselVisit)
    if vessel_id is not None:
        query = query.filter(VesselVisit.vessel_id == vessel_id)
    if visit_status:
        query = query.filter(VesselVisit.status == visit_status)
    return make_page(query.order_by(VesselVisit.eta, VesselVisit.id), page=page, page_size=page_size)


@router.post("", response_model=VesselVisitRead, status_code=status.HTTP_201_CREATED)
async def create_visit(
    payload: VesselVisitCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> VesselVisit:
    if db.get(Vessel, payload.vessel_id) is None:
        raise conflict("INVALID_REFERENCE", "vessel_id does not identify a registered vessel", {"vessel_id": payload.vessel_id})
    visit = VesselVisit(**payload.model_dump())
    try:
        db.add(visit)
        db.flush()
        record_event(db, entity_type="VESSEL_VISIT", entity_id=str(visit.id), event_type="VISIT_CREATED", actor=actor,
                     details={"vessel_id": visit.vessel_id})
        db.commit()
        return visit
    except IntegrityError as exc:
        db.rollback()
        raise conflict("INVALID_RECORD", "Vessel visit violates a database constraint") from exc


@router.get("/{visit_id}", response_model=VesselVisitRead)
async def get_visit(
    visit_id: int,
    response: Response,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> VesselVisit:
    visit = db.get(VesselVisit, visit_id)
    if visit is None:
        raise HTTPException(status_code=404, detail="Vessel visit not found")
    response.headers["ETag"] = f'"{visit.version}"'
    return visit


@router.patch("/{visit_id}", response_model=VesselVisitRead)
async def update_visit(
    visit_id: int,
    payload: VesselVisitUpdate,
    response: Response,
    if_match: str | None = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> VesselVisit:
    visit = db.scalar(select(VesselVisit).where(VesselVisit.id == visit_id).with_for_update())
    if visit is None:
        raise HTTPException(status_code=404, detail="Vessel visit not found")
    require_version(visit.version, if_match)
    changes = payload.model_dump(exclude_unset=True)
    require_status_transition(visit.status, changes.get("status"), allowed=_VISIT_TRANSITIONS)
    vessel_id = changes.get("vessel_id")
    if vessel_id is not None and db.get(Vessel, vessel_id) is None:
        raise conflict("INVALID_REFERENCE", "vessel_id does not identify a registered vessel", {"vessel_id": vessel_id})
    for key, value in changes.items():
        setattr(visit, key, value)
    if visit.departed_at is not None and (visit.ata is None or visit.departed_at < visit.ata):
        raise conflict("INVALID_STATE", "departed_at requires an ata no later than departure")
    visit.version += 1
    try:
        event_type = "VISIT_CANCELLED" if visit.status == "CANCELLED" else "VISIT_UPDATED"
        record_event(db, entity_type="VESSEL_VISIT", entity_id=str(visit.id), event_type=event_type, actor=actor,
                     details={"fields": sorted(changes)})
        db.commit()
        response.headers["ETag"] = f'"{visit.version}"'
        return visit
    except IntegrityError as exc:
        db.rollback()
        raise conflict("INVALID_RECORD", "Vessel visit violates a database constraint") from exc


@router.delete("/{visit_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_visit(
    visit_id: int,
    if_match: str | None = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("PORT_OPERATOR")),
) -> Response:
    visit = db.scalar(select(VesselVisit).where(VesselVisit.id == visit_id).with_for_update())
    if visit is None:
        raise HTTPException(status_code=404, detail="Vessel visit not found")
    require_version(visit.version, if_match)
    require_status_transition(visit.status, "CANCELLED", allowed=_VISIT_TRANSITIONS)
    visit.status = "CANCELLED"
    visit.version += 1
    record_event(db, entity_type="VESSEL_VISIT", entity_id=str(visit.id), event_type="VISIT_CANCELLED", actor=actor)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

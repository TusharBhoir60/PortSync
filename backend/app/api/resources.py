from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_roles
from app.core.events import record_event
from app.models import Command, Compatibility, Dispatch, Reservation, Resource, Telemetry, User
from app.realtime.contracts import ResourceStateEvent
from app.realtime.publisher import publish_resource_state_event
from app.schemas.common import Page
from app.schemas.entities import ResourceCreate, ResourceRead, ResourceStatus, ResourceType, ResourceUpdate

router = APIRouter(prefix="/resources", tags=["resources"])


def parse_match_version(value: str) -> int:
    raw = value.strip().removeprefix("W/").strip('"')
    try:
        version = int(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="If-Match must contain a numeric resource version") from exc
    if version < 1:
        raise HTTPException(status_code=422, detail="If-Match must contain a positive resource version")
    return version


@router.get("", response_model=Page[ResourceRead])
async def list_resources(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    resource_type: ResourceType | None = Query(None, alias="type"),
    resource_status: ResourceStatus | None = Query(None, alias="status"),
    search: str | None = Query(None, min_length=1, max_length=64),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[ResourceRead]:
    query = db.query(Resource)
    if resource_type is not None:
        query = query.filter(Resource.type == resource_type)
    if resource_status is not None:
        query = query.filter(Resource.status == resource_status)
    if search:
        query = query.filter(Resource.id.ilike(f"%{search}%"))
    total = query.with_entities(func.count(Resource.id)).scalar() or 0
    items = query.order_by(Resource.id).offset((page - 1) * page_size).limit(page_size).all()
    return Page(items=items, page=page, page_size=page_size, total=total)


@router.post("", response_model=ResourceRead, status_code=status.HTTP_201_CREATED)
async def create_resource(
    payload: ResourceCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> Resource:
    try:
        resource = Resource(**payload.model_dump())
        db.add(resource)
        db.flush()
        record_event(
            db,
            entity_type="RESOURCE",
            entity_id=resource.id,
            event_type="RESOURCE_CREATED",
            actor=actor,
            details={"resource_type": resource.type},
        )
        db.commit()
        return resource
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"code": "CONFLICT", "message": "Resource ID already exists or violates a database constraint", "details": {}},
        ) from exc


@router.get("/{resource_id}", response_model=ResourceRead)
async def get_resource(
    resource_id: str,
    response: Response,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Resource:
    resource = db.get(Resource, resource_id)
    if resource is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    response.headers["ETag"] = f'"{resource.version}"'
    return resource


@router.patch("/{resource_id}", response_model=ResourceRead)
async def update_resource(
    resource_id: str,
    payload: ResourceUpdate,
    response: Response,
    if_match: str = Header(..., alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> Resource:
    try:
        resource = db.get(Resource, resource_id, with_for_update=True)
        if resource is None:
            raise HTTPException(status_code=404, detail="Resource not found")
        expected_version = parse_match_version(if_match)
        if resource.version != expected_version:
            raise HTTPException(
                status_code=409,
                detail={"code": "STALE_VERSION", "message": "Resource changed since it was read", "details": {"current_version": resource.version}},
            )
        changes = payload.model_dump(exclude_unset=True)
        state_delta = {}
        for field, value in changes.items():
            previous = getattr(resource, field)
            if previous != value:
                if field in {"fuel_pct", "health_pct"} and value is not None:
                    state_delta[field] = float(value)
                else:
                    state_delta[field] = value
            setattr(resource, field, value)
        resource.version += 1
        record_event(
            db,
            entity_type="RESOURCE",
            entity_id=resource.id,
            event_type="RESOURCE_UPDATED",
            actor=actor,
            details={"fields": sorted(changes)},
        )
        event_to_publish = (
            ResourceStateEvent.create(
                resource_id=resource.id,
                resource_type=resource.type,
                version=resource.version,
                state=state_delta,
                ts=datetime.now(timezone.utc),
            )
            if state_delta
            else None
        )
        db.commit()
        if event_to_publish is not None:
            publish_resource_state_event(event_to_publish)
        response.headers["ETag"] = f'"{resource.version}"'
        return resource
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Resource update violates a database constraint") from exc


@router.delete("/{resource_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resource(
    resource_id: str,
    if_match: str = Header(..., alias="If-Match"),
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> Response:
    try:
        resource = db.get(Resource, resource_id, with_for_update=True)
        if resource is None:
            raise HTTPException(status_code=404, detail="Resource not found")
        expected_version = parse_match_version(if_match)
        if resource.version != expected_version:
            raise HTTPException(
                status_code=409,
                detail={"code": "STALE_VERSION", "message": "Resource changed since it was read", "details": {"current_version": resource.version}},
            )
        # Preserve operational references even where the source schema permits
        # NULL (for example, a dispatch bay). ORM relationship handling must
        # not silently erase historical allocation context during deletion.
        reference_checks = (
            select(Reservation.id).where(Reservation.resource_id == resource_id),
            select(Dispatch.id).where(Dispatch.bay_id == resource_id),
            select(Command.id).where(Command.target_id == resource_id),
            select(Telemetry.seq).where(Telemetry.resource_id == resource_id).limit(1),
            select(Compatibility.resource_a).where(
                or_(Compatibility.resource_a == resource_id, Compatibility.resource_b == resource_id)
            ),
        )
        if any(db.execute(check.limit(1)).first() is not None for check in reference_checks):
            raise HTTPException(
                status_code=409,
                detail={"code": "RESOURCE_IN_USE", "message": "Resource is referenced by operational history and cannot be deleted", "details": {}},
            )
        record_event(db, entity_type="RESOURCE", entity_id=resource.id, event_type="RESOURCE_DELETED", actor=actor)
        db.delete(resource)
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"code": "RESOURCE_IN_USE", "message": "Resource is referenced by operational history and cannot be deleted", "details": {}},
        ) from exc

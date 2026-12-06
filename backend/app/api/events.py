from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.core.config import get_settings

from app.api.dependencies import get_current_user, get_db
from app.models import Event, User
from app.schemas.common import Page
from app.schemas.entities import EventRead

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=Page[EventRead])
async def list_events(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    entity_type: str | None = Query(None, min_length=1, max_length=64),
    entity_id: str | None = Query(None, min_length=1, max_length=128),
    event_type: str | None = Query(None, alias="type", min_length=1, max_length=100),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> Page[EventRead]:
    query = db.query(Event)
    if get_settings().evaluation_mvp:
        query = query.filter(Event.entity_type != "USER")
    if entity_type:
        query = query.filter(Event.entity_type == entity_type)
    if entity_id:
        query = query.filter(Event.entity_id == entity_id)
    if event_type:
        query = query.filter(Event.type == event_type)
    total = query.with_entities(func.count(Event.id)).scalar() or 0
    rows = query.order_by(Event.occurred_at.desc(), Event.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return Page(items=rows, page=page, page_size=page_size, total=total)

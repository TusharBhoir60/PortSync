from typing import Any

from sqlalchemy.orm import Session

from app.models import Event, User


def record_event(
    session: Session,
    *,
    entity_type: str,
    entity_id: str,
    event_type: str,
    actor: User | None,
    details: dict[str, Any] | None = None,
) -> Event:
    event = Event(
        entity_type=entity_type,
        entity_id=entity_id,
        type=event_type,
        actor_id=actor.id if actor else None,
        details=details or {},
    )
    session.add(event)
    return event

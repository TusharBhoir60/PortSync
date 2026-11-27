from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_roles
from app.core.events import record_event
from app.core.security import hash_password
from app.models import User
from app.schemas.common import Page
from app.schemas.entities import UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=Page[UserRead])
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = None,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles("ADMIN")),
) -> Page[UserRead]:
    query = db.query(User)
    if search:
        query = query.filter(User.email.ilike(f"%{search}%") | User.name.ilike(f"%{search}%"))
    total = query.with_entities(func.count(User.id)).scalar() or 0
    rows = query.order_by(User.id).offset((page - 1) * page_size).limit(page_size).all()
    return Page(items=rows, page=page, page_size=page_size, total=total)


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> User:
    try:
        user = User(
            name=payload.name.strip(),
            email=payload.email,
            password_hash=hash_password(payload.password),
            role=payload.role,
            active=True,
        )
        db.add(user)
        db.flush()
        record_event(db, entity_type="USER", entity_id=str(user.id), event_type="USER_CREATED", actor=actor)
        db.commit()
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "CONFLICT", "message": "Email is already registered", "details": {}}) from exc


@router.get("/{user_id}", response_model=UserRead)
async def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles("ADMIN")),
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> User:
    try:
        user = db.get(User, user_id, with_for_update=True)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        values = payload.model_dump(exclude_unset=True)
        password = values.pop("password", None)
        for key, value in values.items():
            setattr(user, key, value)
        if password is not None:
            user.password_hash = hash_password(password)
        record_event(db, entity_type="USER", entity_id=str(user.id), event_type="USER_UPDATED", actor=actor,
                     details={"fields": sorted(payload.model_fields_set)})
        db.commit()
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="User update conflicts with existing data") from exc

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_roles
from app.core.events import record_event
from app.core.security import hash_password
from app.models import User
from app.schemas.common import Page
from app.schemas.entities import AccountStatus, UserApproval, UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])
_ACCOUNT_LIFECYCLE_LOCK = 713840293771


def _lock_account_lifecycle(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _ACCOUNT_LIFECYCLE_LOCK})


def _active_admin_count(db: Session) -> int:
    return int(db.scalar(select(func.count(User.id)).where(
        User.account_status == "ACTIVE", User.active.is_(True), User.role == "ADMIN"
    )) or 0)


def _transition_conflict(message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": "INVALID_ACCOUNT_TRANSITION", "message": message, "details": {}})


@router.get("", response_model=Page[UserRead])
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = None,
    account_status: AccountStatus | None = None,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_roles("ADMIN")),
) -> Page[UserRead]:
    query = db.query(User)
    if search:
        query = query.filter(User.email.ilike(f"%{search}%") | User.name.ilike(f"%{search}%"))
    if account_status:
        query = query.filter(User.account_status == account_status)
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
            account_status="ACTIVE",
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
        if "role" in payload.model_fields_set:
            _lock_account_lifecycle(db)
        user = db.get(User, user_id, with_for_update=True)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        values = payload.model_dump(exclude_unset=True)
        password = values.pop("password", None)
        new_role = values.pop("role", None) if "role" in values else None
        if new_role is not None:
            if user.account_status != "ACTIVE":
                raise _transition_conflict("Role changes for unapproved accounts must use approval")
            if user.role == "ADMIN" and new_role != "ADMIN" and _active_admin_count(db) < 2:
                raise _transition_conflict("The last active administrator cannot be demoted")
            previous_role = user.role
            user.role = new_role
            record_event(db, entity_type="USER", entity_id=str(user.id), event_type="USER_ROLE_CHANGED", actor=actor,
                         details={"old_role": previous_role, "new_role": new_role})
        for key, value in values.items():
            setattr(user, key, value)
        if password is not None:
            user.password_hash = hash_password(password)
        if values or password is not None:
            record_event(db, entity_type="USER", entity_id=str(user.id), event_type="USER_UPDATED", actor=actor,
                         details={"fields": sorted(key for key in payload.model_fields_set if key not in {"password", "role"})})
        db.commit()
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="User update conflicts with existing data") from exc


@router.post("/{user_id}/approve", response_model=UserRead)
async def approve_user(
    user_id: int,
    payload: UserApproval,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> User:
    try:
        _lock_account_lifecycle(db)
        user = db.get(User, user_id, with_for_update=True)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if user.id == actor.id:
            raise _transition_conflict("An administrator cannot approve their own account")
        if user.account_status != "PENDING":
            raise _transition_conflict("Only pending accounts can be approved")
        user.role = payload.role
        user.account_status = "ACTIVE"
        user.active = True
        record_event(db, entity_type="USER", entity_id=str(user.id), event_type="USER_APPROVED", actor=actor,
                     details={"old_status": "PENDING", "new_status": "ACTIVE", "role": payload.role})
        db.commit()
        return user
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Account approval conflicts with current data") from exc


@router.post("/{user_id}/reject", response_model=UserRead)
async def reject_user(
    user_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> User:
    _lock_account_lifecycle(db)
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == actor.id:
        raise _transition_conflict("An administrator cannot reject their own account")
    if user.account_status != "PENDING":
        raise _transition_conflict("Only pending accounts can be rejected")
    user.account_status = "REJECTED"
    user.active = False
    record_event(db, entity_type="USER", entity_id=str(user.id), event_type="USER_REJECTED", actor=actor,
                 details={"old_status": "PENDING", "new_status": "REJECTED"})
    db.commit()
    return user


@router.post("/{user_id}/deactivate", response_model=UserRead)
async def deactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> User:
    _lock_account_lifecycle(db)
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.account_status != "ACTIVE":
        raise _transition_conflict("Only active accounts can be deactivated")
    if user.role == "ADMIN" and _active_admin_count(db) < 2:
        raise _transition_conflict("The last active administrator cannot be disabled")
    user.account_status = "DISABLED"
    user.active = False
    record_event(db, entity_type="USER", entity_id=str(user.id), event_type="USER_DEACTIVATED", actor=actor,
                 details={"old_status": "ACTIVE", "new_status": "DISABLED"})
    db.commit()
    return user


@router.post("/{user_id}/reactivate", response_model=UserRead)
async def reactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("ADMIN")),
) -> User:
    _lock_account_lifecycle(db)
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.account_status != "DISABLED":
        raise _transition_conflict("Only disabled accounts can be reactivated")
    if user.role is None:
        raise _transition_conflict("A role must be assigned before reactivation")
    user.account_status = "ACTIVE"
    user.active = True
    record_event(db, entity_type="USER", entity_id=str(user.id), event_type="USER_REACTIVATED", actor=actor,
                 details={"old_status": "DISABLED", "new_status": "ACTIVE", "role": user.role})
    db.commit()
    return user

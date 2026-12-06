from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_current_user, get_db
from app.core.auth_rate_limit import enforce_auth_rate_limit
from app.core.config import get_settings
from app.core.events import record_event
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User
from app.schemas.entities import (
    CurrentUserRead,
    LoginRequest,
    RegistrationCreate,
    RegistrationPendingResponse,
    TokenResponse,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.get("/me", response_model=CurrentUserRead)
async def current_user(user: User = Depends(get_current_user)) -> CurrentUserRead:
    """Return the verified, active user represented by the bearer token."""
    return CurrentUserRead(id=user.id, name=user.name, role=user.role)


@router.post("/register", response_model=RegistrationPendingResponse, status_code=status.HTTP_202_ACCEPTED)
def register(
    payload: RegistrationCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> RegistrationPendingResponse:
    """Create a pending account without issuing an operational session."""
    if get_settings().evaluator_access:
        raise HTTPException(404, "Account registration is unavailable on the evaluator service")
    enforce_auth_rate_limit(request, action="register", email=payload.email)
    try:
        user = User(
            name=payload.name,
            email=payload.email,
            password_hash=hash_password(payload.password),
            role=None,
            active=False,
            account_status="PENDING",
        )
        db.add(user)
        db.flush()
        record_event(
            db,
            entity_type="USER",
            entity_id=str(user.id),
            event_type="USER_REGISTRATION_REQUESTED",
            actor=None,
            details={"account_status": "PENDING"},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        original = exc.orig
        sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        diagnostic = getattr(original, "diag", None)
        constraint = getattr(diagnostic, "constraint_name", None)
        if sqlstate != "23505" or constraint not in {"users_email_key", "uq_users_normalized_email"}:
            raise
        # Use the same response for existing and newly registered addresses.
    return RegistrationPendingResponse(
        message="If this registration can be accepted, it is awaiting administrator review."
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    if get_settings().evaluator_access:
        raise HTTPException(404, "Account sign-in is unavailable on the evaluator service")
    email = payload.email.strip().lower()
    enforce_auth_rate_limit(request, action="login", email=email if email else None)
    user = db.query(User).filter(User.email == email).one_or_none() if email else None
    if (
        user is None
        or user.account_status != "ACTIVE"
        or not user.active
        or user.role is None
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHENTICATED", "message": "Invalid email or password", "details": {}},
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, ttl = create_access_token(user.id)
    return TokenResponse(access_token=token, expires_in=ttl)

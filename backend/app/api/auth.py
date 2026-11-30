from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.core.config import get_settings
from app.core.security import create_access_token, verify_password
from app.models import User
from app.schemas.entities import CurrentUserRead, LoginRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.get("/me", response_model=CurrentUserRead)
async def current_user(user: User = Depends(get_current_user)) -> CurrentUserRead:
    """Return the verified, active user represented by the bearer token."""
    return CurrentUserRead(id=user.id, name=user.name, role=user.role)


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.query(User).filter(User.email == payload.email.strip().lower()).one_or_none()
    if user is None or not user.active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHENTICATED", "message": "Invalid email or password", "details": {}},
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, ttl = create_access_token(user.id)
    return TokenResponse(access_token=token, expires_in=ttl)

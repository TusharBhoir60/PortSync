from collections.abc import Generator
from contextlib import contextmanager
from typing import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core.config import get_settings
from app.core.database import get_engine, get_session_factory
from app.core.security import decode_access_token
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def read_only_repeatable_read_session() -> Generator[Session, None, None]:
    """Own and close one read-only repeatable-read database snapshot."""
    connection = get_engine().connect().execution_options(isolation_level="REPEATABLE READ")
    session = Session(bind=connection, autoflush=False, expire_on_commit=False)
    try:
        session.execute(text("SET TRANSACTION READ ONLY"))
        yield session
    finally:
        session.close()
        connection.close()


def get_repeatable_read_db() -> Generator[Session, None, None]:
    """FastAPI dependency preserving the shared snapshot-session lifecycle."""
    with read_only_repeatable_read_session() as session:
        yield session


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "UNAUTHENTICATED", "message": "A valid bearer token is required", "details": {}},
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    user = resolve_access_token(credentials.credentials, db)
    if user is None:
        raise unauthorized
    if get_settings().evaluation_mvp and request.method not in {"GET", "HEAD"}:
        # These POSTs use read-only scheduling snapshots. Account writes still enforce ADMIN.
        endpoint = request.scope.get("endpoint")
        module = getattr(endpoint, "__module__", "")
        name = getattr(endpoint, "__name__", "")
        if module != "app.api.users" and (module, name) not in {
            ("app.api.scheduling_data", "check_scheduling_eligibility"),
            ("app.api.optimization", "request_optimization_proposal"),
        }:
            raise HTTPException(403, "Evaluation operational records are read-only")
    return user


def resolve_access_token(token: str, db: Session) -> User | None:
    """Resolve the existing signed access token and require an active account."""
    user_id = decode_access_token(token)
    user = db.get(User, user_id) if user_id is not None else None
    return user if user is not None and user.account_status == "ACTIVE" and user.active and user.role is not None else None


def require_roles(*roles: str) -> Callable[..., User]:
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "FORBIDDEN", "message": "The user cannot perform this action", "details": {}},
            )
        return user

    return dependency

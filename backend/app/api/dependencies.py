from collections.abc import Generator
from contextlib import contextmanager
from typing import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.academic_execution import check_identity
from app.core.auth_rate_limit import enforce_auth_rate_limit
from app.core.config import get_settings
from app.core.database import get_engine, get_session_factory
from app.core.security import decode_access_token, is_evaluator_token
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)

EVALUATOR_ROLE = "DEMO_VIEWER"
EVALUATOR_READS = frozenset({
    "current_user", "list_resources", "get_resource", "list_vessels", "get_vessel",
    "list_visits", "get_visit", "list_containers", "get_container",
    "list_yard_slots", "get_yard_slot", "list_jobs", "get_job", "list_dispatches",
    "get_dispatch", "list_capabilities", "list_resource_capabilities",
    "list_job_resource_requirements", "list_duration_profiles", "list_resource_availability",
    "list_events", "evaluator_window",
})
EVALUATOR_PLANNING = frozenset({"check_scheduling_eligibility", "request_optimization_proposal"})


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        if get_settings().evaluator_access:
            session.execute(text("SET TRANSACTION READ ONLY"))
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
    if is_evaluator_token(credentials.credentials):
        endpoint = request.scope.get("endpoint")
        endpoint_name = getattr(endpoint, "__name__", "")
        if request.method == "POST" and endpoint_name in EVALUATOR_PLANNING:
            enforce_auth_rate_limit(request, action="evaluator_planning")
        elif request.method != "GET" or endpoint_name not in EVALUATOR_READS:
            raise HTTPException(403, "Evaluator sessions only allow academic browsing and proposals")
        check_identity(db)
        return User(id=-1, name="Academic evaluator", role=EVALUATOR_ROLE)
    user = resolve_access_token(credentials.credentials, db)
    if user is None:
        raise unauthorized
    return user


def resolve_access_token(token: str, db: Session) -> User | None:
    """Resolve the existing signed access token and require an active account."""
    if get_settings().evaluator_access:
        return None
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

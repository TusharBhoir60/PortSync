"""Credential-free sessions for a dedicated, seeded academic instance."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.academic_execution import check_identity
from app.api.dependencies import EVALUATOR_ROLE, get_db, require_roles
from app.core.auth_rate_limit import enforce_auth_rate_limit
from app.core.config import get_settings
from app.core.security import create_evaluator_token
from app.models import Event, User
from app.scheduling.academic_policy import ACADEMIC_SOURCE, EVALUATOR_FIXTURE_EMAIL
from app.schemas.entities import TokenResponse

router = APIRouter(tags=["academic evaluation"])


class EvaluatorWindow(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime


def fixture_window(db: Session) -> EvaluatorWindow:
    # Proposals replay the original fixture, including its original job deadlines.
    event = db.scalar(select(Event).where(
        Event.entity_type == "ACADEMIC_FIXTURE", Event.type == "ACADEMIC_PLANNING_WINDOW", Event.entity_id == ACADEMIC_SOURCE,
    ).order_by(Event.id).limit(1))
    if event is None:
        raise HTTPException(503, "The academic dataset is unavailable")
    if get_settings().hosted_evaluator:
        accounts = db.execute(select(User.email, User.role, User.active, User.account_status).limit(2)).all()
        if accounts != [(EVALUATOR_FIXTURE_EMAIL, None, False, "DISABLED")]:
            raise HTTPException(503, "The hosted evaluator requires its dedicated fixture database")
    return EvaluatorWindow.model_validate(event.details)


def limit_evaluator_session(request: Request) -> None:
    enforce_auth_rate_limit(request, action="evaluator_session")


@router.post("/auth/demo", response_model=TokenResponse, dependencies=[Depends(limit_evaluator_session)])
def start_evaluator_session(response: Response, db: Session = Depends(get_db)) -> TokenResponse:
    check_identity(db)
    fixture_window(db)
    token, ttl = create_evaluator_token()
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=token, expires_in=ttl)


@router.get("/operations/scheduling/demo-window", response_model=EvaluatorWindow)
def evaluator_window(db: Session = Depends(get_db),
                     _actor: User = Depends(require_roles(EVALUATOR_ROLE))) -> EvaluatorWindow:
    return fixture_window(db)

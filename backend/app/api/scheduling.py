from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_repeatable_read_db
from app.models import User
from app.scheduling.service import create_edf_order
from app.schemas.scheduling import EdfScheduleRequest, EdfScheduleResponse

router = APIRouter(prefix="/operations/scheduling", tags=["operational scheduling"])


@router.post("/edf", response_model=EdfScheduleResponse)
async def schedule_earliest_deadline_first(
    payload: EdfScheduleRequest,
    db: Session = Depends(get_repeatable_read_db),
    _actor: User = Depends(get_current_user),
) -> EdfScheduleResponse:
    """Return a non-persistent EDF ordering preview for the requested jobs."""
    return create_edf_order(db, payload)

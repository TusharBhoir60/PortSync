from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models import User
from app.operations.validation import validate_operational_request
from app.schemas.operational_validation import (
    OperationalValidationRequest,
    OperationalValidationResponse,
)

router = APIRouter(prefix="/operations", tags=["operational validation"])


@router.post("/validate", response_model=OperationalValidationResponse)
async def validate_operations(
    payload: OperationalValidationRequest,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_current_user),
) -> OperationalValidationResponse:
    """Read-only validation preview; any authenticated read-scope user may use it."""
    return validate_operational_request(db, payload)

import logging
import time
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import EVALUATOR_ROLE, require_roles
from app.core.config import get_settings
from app.models import User
from app.scheduling.optimization_api import (
    InvalidOptimizationResult,
    OptimizationInputLimitExceeded,
    create_optimization_response,
)
from app.schemas.optimization_api import OptimizationApiRequest, OptimizationApiResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/operations/scheduling", tags=["operational scheduling"])

# This is intentionally process-local. It prevents concurrent CPU-heavy solves
# in one API process but does not coordinate multiple replicas.
_optimization_admission_lock = Lock()


@router.post("/optimization", response_model=OptimizationApiResponse)
def request_optimization_proposal(
    payload: OptimizationApiRequest,
    http_response: Response,
    _actor: User = Depends(require_roles("PORT_OPERATOR", EVALUATOR_ROLE)),
) -> OptimizationApiResponse:
    """Return a validated, non-persistent CP-SAT proposal."""

    if get_settings().academic_demo and payload.schema_version == "1.0":
        raise HTTPException(status_code=422, detail="Academic proposals require schema version 1.1 for duration provenance")
    if _actor.role == EVALUATOR_ROLE and (
        payload.solver_configuration.num_search_workers != 1
        or payload.solver_configuration.max_time_seconds > 2
    ):
        raise HTTPException(422, "Evaluator proposals use one worker and at most two seconds")
    handler_started = time.perf_counter()
    if not _optimization_admission_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail={
                "code": "OPTIMIZATION_BUSY",
                "message": "An optimization request is already running in this API process",
                "details": {},
            },
            headers={"Retry-After": "1"},
        )

    try:
        try:
            response = create_optimization_response(payload)
            if response._approval and _actor.role != EVALUATOR_ROLE:
                http_response.headers["X-Academic-Proposal"] = response._approval
            request_elapsed_ms = (time.perf_counter() - handler_started) * 1000
            metadata = response.solver_metadata.model_copy(
                update={"request_elapsed_ms": request_elapsed_ms}
            )
            return response.model_copy(update={"solver_metadata": metadata})
        except OptimizationInputLimitExceeded as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "OPTIMIZATION_INPUT_LIMIT_EXCEEDED",
                    "message": str(exc),
                    "details": {},
                },
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "OPTIMIZATION_SNAPSHOT_UNAVAILABLE",
                    "message": "The authoritative scheduling snapshot is unavailable",
                    "details": {},
                },
            ) from exc
        except InvalidOptimizationResult as exc:
            logger.error("Optimization proposal validation failed", extra={"failure_type": type(exc).__name__})
            raise HTTPException(
                status_code=500,
                detail={
                    "code": "SOLVER_OUTPUT_INVALID",
                    "message": "The optimizer did not produce a valid proposal",
                    "details": {},
                },
            ) from exc
        except HTTPException:
            raise
        except Exception as exc:
            # Avoid logging exception text, which may include database details.
            logger.error("Optimization request failed", extra={"failure_type": type(exc).__name__})
            raise HTTPException(
                status_code=500,
                detail={
                    "code": "OPTIMIZATION_FAILED",
                    "message": "The optimization request could not be completed",
                    "details": {},
                },
            ) from exc
    finally:
        logger.info(
            "Optimization request handler finished",
            extra={"request_elapsed_ms": (time.perf_counter() - handler_started) * 1000},
        )
        _optimization_admission_lock.release()

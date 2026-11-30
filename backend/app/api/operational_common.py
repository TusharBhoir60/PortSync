from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Query

from app.schemas.common import Page


def page_query(query: Query, *, page: int, page_size: int) -> tuple[list[Any], int]:
    # Query.with_entities(func.count()) can drop the FROM clause for simple
    # ORM queries, making PostgreSQL return the count of an implicit row.
    # Query.count() retains the query's FROM/filter clauses and counts rows.
    total = query.order_by(None).count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return rows, total


def make_page(query: Query, *, page: int, page_size: int) -> Page[Any]:
    rows, total = page_query(query, page=page, page_size=page_size)
    return Page(items=rows, page=page, page_size=page_size, total=total)


def require_status_transition(
    current: str,
    requested: str | None,
    *,
    allowed: dict[str, set[str]],
) -> None:
    if requested is None or requested == current:
        return
    if requested not in allowed.get(current, set()):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INVALID_STATE_TRANSITION",
                "message": f"Status cannot change from {current} to {requested}",
                "details": {"current_status": current, "requested_status": requested},
            },
        )


def require_version(current: int, if_match: str | None) -> None:
    if if_match is None:
        raise HTTPException(
            status_code=428,
            detail={"code": "PRECONDITION_REQUIRED", "message": "If-Match with the current version is required", "details": {}},
        )
    raw = if_match.strip().removeprefix("W/").strip('"')
    try:
        expected = int(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "VALIDATION_ERROR", "message": "If-Match must contain a numeric version", "details": {}},
        ) from exc
    if expected != current:
        raise HTTPException(
            status_code=409,
            detail={"code": "STALE_VERSION", "message": "Record changed since it was read", "details": {"current_version": current}},
        )


def conflict(code: str, message: str, details: dict[str, Any] | None = None) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"code": code, "message": message, "details": details or {}},
    )

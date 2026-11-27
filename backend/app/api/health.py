from collections.abc import Callable

from fastapi import APIRouter, HTTPException, status

from app.core import health

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", summary="Liveness probe")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", summary="Dependency readiness probe")
async def ready() -> dict[str, object]:
    checks: dict[str, Callable[[], None]] = {
        "postgresql": health.check_database,
        "redis": health.check_redis,
        "mqtt": health.check_mqtt,
    }
    services: dict[str, str] = {}
    for name, check in checks.items():
        try:
            check()
            services[name] = "ok"
        except Exception:
            services[name] = "unavailable"

    if not all(value == "ok" for value in services.values()):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "degraded", "services": services},
        )
    return {"status": "ok", "services": services}

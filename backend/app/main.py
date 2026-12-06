from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.containers import router as containers_router
from app.api.dispatches import router as dispatches_router
from app.api.errors import install_error_handlers
from app.api.events import router as events_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.operational_validation import router as operational_validation_router
from app.api.optimization import router as optimization_router
from app.api.resources import router as resources_router
from app.api.realtime import router as realtime_router
from app.api.scheduling import router as scheduling_router
from app.api.scheduling_data import router as scheduling_data_router
from app.api.users import router as users_router
from app.api.vessels import router as vessels_router
from app.api.visits import router as visits_router
from app.api.yard import router as yard_router
from app.core.config import get_settings

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0")
install_error_handlers(app)
app.include_router(health_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(users_router, prefix="/api")
app.include_router(resources_router, prefix="/api")
app.include_router(vessels_router, prefix="/api")
app.include_router(visits_router, prefix="/api")
app.include_router(containers_router, prefix="/api")
app.include_router(yard_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")
app.include_router(operational_validation_router, prefix="/api")
app.include_router(optimization_router, prefix="/api")
app.include_router(scheduling_router, prefix="/api")
app.include_router(scheduling_data_router, prefix="/api")
app.include_router(dispatches_router, prefix="/api")
app.include_router(events_router, prefix="/api")
app.include_router(realtime_router, prefix="/api")

if settings.evaluator_access:
    from app.api.evaluator import router as evaluator_router

    app.add_middleware(
        CORSMiddleware, allow_origins=settings.evaluator_allowed_origins,
        allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(evaluator_router, prefix="/api")

if settings.academic_demo and not settings.evaluator_access:
    from app.api.academic_execution import router as academic_execution_router
    app.include_router(academic_execution_router, prefix="/api")

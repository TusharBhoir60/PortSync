from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.academic import guard_academic_connections
from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    engine = create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 2},
    )
    guard_academic_connections(engine, get_settings())
    return engine


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def require_academic_database() -> None:
    if not get_settings().academic_demo:
        raise RuntimeError("This command requires academic demo mode")
    with get_engine().connect():  # The engine checks the cluster marker on connection.
        pass

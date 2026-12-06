from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine

from app.academic_demo import initialize_accounts
from app.core.academic import guard_academic_connections
from app.core.config import Settings
from app.core.database import get_engine


def demo_settings(**overrides):
    config = dict(app_env="academic-demo", academic_demo=True, demo_instance_id=uuid4(),
                  auth_secret="a" * 40, redis_url="redis://redis:6379/0", mqtt_host="mosquitto",
                  database_url="postgresql+psycopg://academic_app@postgres:5432/portsync_academic")
    return Settings(_env_file=None, **(config | overrides))


def test_demo_default_off_and_initializer_refuses_standard_mode():
    assert not Settings(_env_file=None).academic_demo
    with pytest.raises(RuntimeError, match="requires academic demo mode"):
        initialize_accounts({})


@pytest.mark.parametrize("overrides", [
    {"app_env": "production"}, {"app_env": "prod"}, {"app_env": "development"},
    {"academic_demo": False}, {"demo_instance_id": None},
    {"database_url": "postgresql+psycopg://academic_app@postgres:5432/portsync"},
    {"redis_url": "redis://other:6379/0"}, {"mqtt_host": "other"},
])
def test_demo_configuration_fails_closed(overrides):
    with pytest.raises(ValidationError):
        demo_settings(**overrides)


def test_actual_unmarked_postgres_is_refused():
    engine = create_engine(get_engine().url)
    try:
        guard_academic_connections(engine, demo_settings())
        with pytest.raises(RuntimeError, match="database identity mismatch"), engine.connect():
            pytest.fail("Unexpected connection to unmarked cluster")
    finally:
        engine.dispose()


def test_evaluation_requires_a_pinned_render_target_and_database_marker():
    values = dict(app_env="evaluation-mvp", evaluation_postgres_host="dpg-eval-a",
                  demo_instance_id=uuid4(), auth_secret="a" * 40,
                  database_url="postgresql+psycopg://owner:test@dpg-eval-a/evaluation?sslmode=require")
    settings = Settings(_env_file=None, **values)
    assert settings.academic_inputs and not settings.academic_demo
    for override in (
        {"app_env": "production"},
        {"evaluation_postgres_host": "dpg-other-a"},
        {"evaluation_postgres_host": None},
        {"demo_instance_id": None},
        {"database_url": values["database_url"] + "&host=other"},
        {"database_url": values["database_url"].replace("require", "disable")},
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **(values | override))
    engine = create_engine(get_engine().url)
    try:
        guard_academic_connections(engine, settings)
        with pytest.raises(RuntimeError, match="database identity mismatch"), engine.connect():
            pytest.fail("Unexpected connection to unmarked cluster")
    finally:
        engine.dispose()

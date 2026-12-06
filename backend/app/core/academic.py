"""Database identity check shared by academic runtime, migrations and fixture commands."""

from sqlalchemy import Engine, event

from app.core.config import Settings


def guard_academic_connections(engine: Engine, settings: Settings) -> None:
    if not settings.academic_inputs:
        return
    if settings.evaluation_mvp:
        expected = (engine.url.database, engine.url.username, f"portsync-evaluation:{settings.demo_instance_id}")
    else:
        expected = ("portsync_academic", "academic_app", f"portsync-academic:{settings.demo_instance_id}")

    @event.listens_for(engine, "connect")
    def verify_identity(connection, _record):
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT current_database(), current_user, shobj_description(oid, 'pg_database')
                FROM pg_database WHERE datname = current_database()
            """)
            identity = cursor.fetchone()
        connection.rollback()
        if identity != expected:
            raise RuntimeError("Academic database identity mismatch")

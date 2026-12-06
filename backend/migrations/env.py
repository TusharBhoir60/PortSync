from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.academic import guard_academic_connections
from app.core.config import get_settings
from app.models.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
target_metadata = Base.metadata


def include_name(name: str, type_: str, _parent_names: dict[str, str]) -> bool:
    # The canonical range-partitioned telemetry table owns this child partition.
    # It is declared by SQL migration and intentionally not an independent ORM table.
    if type_ == "table" and name == "telemetry_default":
        return False
    return True


def run_migrations_offline() -> None:
    if get_settings().academic_inputs:
        raise RuntimeError("Academic migrations require an identity-checked connection")
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        include_name=include_name,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    guard_academic_connections(connectable, get_settings())
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, include_name=include_name)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

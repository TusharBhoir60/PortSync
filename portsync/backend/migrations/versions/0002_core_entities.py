"""Create the PostgreSQL core entity schema from contracts/schema.sql.

Revision ID: 0002_core_entities
Revises: 0001_foundation
"""
from alembic import op

revision = "0002_core_entities"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL 16 provides gen_random_uuid() in core. btree_gist is required
    # by the active-reservation exclusion constraint in the canonical contract.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.execute("""CREATE TABLE users (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('ADMIN','PORT_OPERATOR','EQUIPMENT_OPERATOR','YARD_OPERATOR','CUSTOMS_DISPATCH')),
        active BOOLEAN NOT NULL DEFAULT TRUE
    )""")
    op.execute("""CREATE TABLE vessels (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        imo TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL
    )""")
    op.execute("""CREATE TABLE vessel_visits (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        vessel_id BIGINT NOT NULL REFERENCES vessels,
        eta TIMESTAMPTZ NOT NULL,
        ata TIMESTAMPTZ,
        departed_at TIMESTAMPTZ,
        cargo_type TEXT,
        status TEXT NOT NULL DEFAULT 'APPROACHING' CHECK (status IN ('APPROACHING','WAITING','DOCKED','OPERATING','COMPLETED','CANCELLED')),
        version INTEGER NOT NULL DEFAULT 1,
        CHECK (departed_at IS NULL OR (ata IS NOT NULL AND departed_at >= ata))
    )""")
    op.execute("""CREATE TABLE resources (
        id TEXT PRIMARY KEY,
        type TEXT NOT NULL CHECK (type IN ('BERTH','CRANE','TRUCK','RAIL_BAY','GATE')),
        status TEXT NOT NULL DEFAULT 'AVAILABLE' CHECK (status IN ('AVAILABLE','RESERVED','OCCUPIED','OPERATING','RELEASED','FAULT','MAINTENANCE','OFFLINE')),
        health_pct NUMERIC CHECK (health_pct BETWEEN 0 AND 100),
        fuel_pct NUMERIC CHECK (fuel_pct BETWEEN 0 AND 100),
        position JSONB,
        version INTEGER NOT NULL DEFAULT 1
    )""")
    op.execute("""CREATE TABLE compatibility (
        resource_a TEXT NOT NULL REFERENCES resources,
        resource_b TEXT NOT NULL REFERENCES resources,
        limits JSONB NOT NULL DEFAULT '{}',
        PRIMARY KEY (resource_a, resource_b),
        CHECK (resource_a <> resource_b)
    )""")
    op.execute("""CREATE TABLE yard_slots (
        id TEXT PRIMARY KEY,
        block TEXT NOT NULL,
        position JSONB,
        capacity INTEGER NOT NULL DEFAULT 1 CHECK (capacity > 0),
        occupied INTEGER NOT NULL DEFAULT 0 CHECK (occupied >= 0 AND occupied <= capacity)
    )""")
    op.execute("""CREATE TABLE containers (
        id TEXT PRIMARY KEY,
        visit_id BIGINT REFERENCES vessel_visits,
        type TEXT NOT NULL,
        size_ft INTEGER NOT NULL CHECK (size_ft > 0),
        weight_kg NUMERIC NOT NULL CHECK (weight_kg >= 0),
        cargo_category TEXT,
        origin TEXT,
        destination TEXT,
        yard_slot_id TEXT REFERENCES yard_slots,
        status TEXT NOT NULL DEFAULT 'WAITING' CHECK (status IN ('WAITING','ALLOCATED','MOVING','STORED','DISPATCHED')),
        clearance TEXT NOT NULL DEFAULT 'PENDING' CHECK (clearance IN ('PENDING','CLEARED','HELD')),
        version INTEGER NOT NULL DEFAULT 1
    )""")
    op.execute("""CREATE TABLE jobs (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        container_id TEXT NOT NULL REFERENCES containers,
        origin TEXT NOT NULL,
        destination TEXT NOT NULL,
        release_at TIMESTAMPTZ NOT NULL,
        deadline_at TIMESTAMPTZ NOT NULL,
        ready_at TIMESTAMPTZ,
        completed_at TIMESTAMPTZ,
        status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PLANNED','ACTIVE','HELD','COMPLETED','CANCELLED')),
        version INTEGER NOT NULL DEFAULT 1,
        CHECK (deadline_at > release_at)
    )""")
    op.execute("CREATE UNIQUE INDEX jobs_one_open ON jobs (container_id) WHERE status IN ('PENDING','PLANNED','ACTIVE','HELD')")
    op.execute("""CREATE TABLE plans (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        method TEXT NOT NULL CHECK (method IN ('EDF','CP_SAT')),
        objective NUMERIC,
        details JSONB NOT NULL DEFAULT '{}',
        state_versions JSONB NOT NULL,
        status TEXT NOT NULL DEFAULT 'PROPOSED' CHECK (status IN ('PROPOSED','APPROVED','REJECTED','STALE')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        decided_by BIGINT REFERENCES users,
        decided_at TIMESTAMPTZ
    )""")
    op.execute("""CREATE TABLE reservations (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        plan_id BIGINT NOT NULL REFERENCES plans,
        job_id BIGINT REFERENCES jobs,
        visit_id BIGINT REFERENCES vessel_visits,
        resource_id TEXT NOT NULL REFERENCES resources,
        period TSTZRANGE NOT NULL CHECK (NOT isempty(period) AND NOT lower_inf(period) AND NOT upper_inf(period) AND lower_inc(period) AND NOT upper_inc(period)),
        status TEXT NOT NULL DEFAULT 'PROPOSED' CHECK (status IN ('PROPOSED','ACTIVE','COMPLETED','CANCELLED')),
        CHECK (num_nonnulls(job_id, visit_id) = 1),
        UNIQUE NULLS NOT DISTINCT (plan_id, job_id, visit_id, resource_id),
        CONSTRAINT no_overlap EXCLUDE USING gist (resource_id WITH =, period WITH &&) WHERE (status = 'ACTIVE')
    )""")
    op.execute("""CREATE TABLE dispatches (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        container_id TEXT NOT NULL REFERENCES containers,
        mode TEXT NOT NULL CHECK (mode IN ('RAIL','ROAD')),
        bay_id TEXT REFERENCES resources,
        destination TEXT NOT NULL,
        planned_at TIMESTAMPTZ NOT NULL,
        actual_at TIMESTAMPTZ,
        status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','DISPATCHED','CANCELLED'))
    )""")
    op.execute("""CREATE TABLE commands (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        target_id TEXT NOT NULL REFERENCES resources,
        action TEXT NOT NULL CHECK (action IN ('OPEN','CLOSE')),
        status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SENT','ACKED','FAILED','EXPIRED')),
        created_by BIGINT NOT NULL REFERENCES users,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at TIMESTAMPTZ NOT NULL,
        acked_at TIMESTAMPTZ,
        CHECK (expires_at > created_at)
    )""")
    op.execute("""CREATE TABLE events (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        type TEXT NOT NULL,
        actor_id BIGINT REFERENCES users,
        occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        details JSONB NOT NULL DEFAULT '{}'
    )""")
    op.execute("""CREATE TABLE telemetry (
        device_id TEXT NOT NULL,
        seq BIGINT NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        resource_id TEXT NOT NULL REFERENCES resources,
        metric TEXT NOT NULL,
        value JSONB NOT NULL,
        unit TEXT NOT NULL,
        source TEXT NOT NULL CHECK (source IN ('real','synthetic')),
        PRIMARY KEY (device_id, seq, ts)
    ) PARTITION BY RANGE (ts)""")
    op.execute("CREATE TABLE telemetry_default PARTITION OF telemetry DEFAULT")
    op.execute("""CREATE TABLE tasks (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        type TEXT NOT NULL CHECK (type IN ('PLAN','SIMULATION')),
        payload JSONB NOT NULL,
        status TEXT NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','RUNNING','DONE','FAILED')),
        attempts INTEGER NOT NULL DEFAULT 0,
        result JSONB,
        idempotency_key TEXT UNIQUE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        started_at TIMESTAMPTZ
    )""")
    op.execute("""CREATE TABLE simulation_runs (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        scenario TEXT NOT NULL,
        seed INTEGER NOT NULL,
        input JSONB NOT NULL,
        results JSONB,
        status TEXT NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','RUNNING','DONE','FAILED')),
        created_by BIGINT NOT NULL REFERENCES users,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")

    for statement in (
        "CREATE INDEX events_entity ON events (entity_type, entity_id, occurred_at)",
        "CREATE INDEX telemetry_latest ON telemetry (resource_id, metric, ts DESC)",
        "CREATE INDEX ix_vessel_visits_vessel_id ON vessel_visits (vessel_id)",
        "CREATE INDEX ix_vessel_visits_status_eta ON vessel_visits (status, eta)",
        "CREATE INDEX ix_resources_type_status ON resources (type, status)",
        "CREATE INDEX ix_yard_slots_block ON yard_slots (block)",
        "CREATE INDEX ix_containers_visit_id ON containers (visit_id)",
        "CREATE INDEX ix_containers_yard_slot_id ON containers (yard_slot_id)",
        "CREATE INDEX ix_containers_status ON containers (status)",
        "CREATE INDEX ix_jobs_container_id ON jobs (container_id)",
        "CREATE INDEX ix_jobs_status_release ON jobs (status, release_at)",
        "CREATE INDEX ix_reservations_resource_status ON reservations (resource_id, status)",
        "CREATE INDEX ix_dispatches_container_id ON dispatches (container_id)",
        "CREATE INDEX ix_dispatches_bay_id ON dispatches (bay_id)",
        "CREATE INDEX ix_dispatches_status_planned_at ON dispatches (status, planned_at)",
        "CREATE INDEX ix_commands_target_id ON commands (target_id)",
        "CREATE INDEX ix_commands_status_created_at ON commands (status, created_at)",
        "CREATE INDEX ix_tasks_status_created_at ON tasks (status, created_at)",
        "CREATE INDEX ix_simulation_runs_status_created_at ON simulation_runs (status, created_at)",
        "CREATE INDEX ix_plans_status_created_at ON plans (status, created_at)",
    ):
        op.execute(statement)


def downgrade() -> None:
    for table in (
        "simulation_runs", "tasks", "telemetry", "events", "commands", "dispatches",
        "reservations", "plans", "jobs", "containers", "yard_slots", "compatibility",
        "resources", "vessel_visits", "vessels", "users",
    ):
        op.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')

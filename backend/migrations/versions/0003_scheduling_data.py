"""Add normalized resource scheduling data.

Revision ID: 0003_scheduling_data
Revises: 0002_core_entities
"""
from alembic import op

revision = "0003_scheduling_data"
down_revision = "0002_core_entities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.execute("""CREATE TABLE capabilities (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        code TEXT NOT NULL UNIQUE CHECK (code = upper(code) AND length(code) > 0),
        description TEXT NOT NULL,
        active BOOLEAN NOT NULL DEFAULT TRUE,
        created_by BIGINT NOT NULL REFERENCES users(id),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE resource_capabilities (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        resource_id TEXT NOT NULL REFERENCES resources(id) ON DELETE RESTRICT,
        capability_id BIGINT NOT NULL REFERENCES capabilities(id) ON DELETE RESTRICT,
        effective_period TSTZRANGE NOT NULL,
        source TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','REVOKED')),
        created_by BIGINT NOT NULL REFERENCES users(id),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        revoked_by BIGINT REFERENCES users(id),
        revoked_at TIMESTAMPTZ,
        CHECK (NOT isempty(effective_period) AND NOT lower_inf(effective_period) AND NOT upper_inf(effective_period)
            AND lower_inc(effective_period) AND NOT upper_inc(effective_period)),
        CONSTRAINT resource_capabilities_no_overlap EXCLUDE USING gist
            (resource_id WITH =, capability_id WITH =, effective_period WITH &&) WHERE (status = 'ACTIVE')
    )""")
    op.execute("CREATE INDEX ix_resource_capabilities_resource ON resource_capabilities (resource_id)")
    op.execute("""CREATE TABLE job_resource_requirements (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        job_id BIGINT NOT NULL REFERENCES jobs(id) ON DELETE RESTRICT,
        role_code TEXT NOT NULL CHECK (role_code = upper(role_code) AND length(role_code) > 0),
        operation_code TEXT NOT NULL CHECK (operation_code = upper(operation_code) AND length(operation_code) > 0),
        capability_id BIGINT NOT NULL REFERENCES capabilities(id) ON DELETE RESTRICT,
        created_by BIGINT NOT NULL REFERENCES users(id),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT uq_job_resource_requirement_role UNIQUE (job_id, role_code)
    )""")
    op.execute("CREATE INDEX ix_job_resource_requirements_job ON job_resource_requirements (job_id)")
    op.execute("""CREATE TABLE duration_profiles (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        operation_code TEXT NOT NULL CHECK (operation_code = upper(operation_code) AND length(operation_code) > 0),
        role_code TEXT NOT NULL CHECK (role_code = upper(role_code) AND length(role_code) > 0),
        capability_id BIGINT NOT NULL REFERENCES capabilities(id) ON DELETE RESTRICT,
        version INTEGER NOT NULL CHECK (version > 0),
        duration_value NUMERIC(12,3) NOT NULL CHECK (duration_value > 0),
        duration_unit TEXT NOT NULL CHECK (duration_unit IN ('SECOND','MINUTE')),
        effective_period TSTZRANGE NOT NULL,
        provenance_type TEXT NOT NULL CHECK (provenance_type IN ('MEASURED','APPROVED_STUDY','SYNTHETIC','OTHER')),
        source TEXT NOT NULL,
        source_reference TEXT,
        approval_status TEXT NOT NULL DEFAULT 'DRAFT' CHECK (approval_status IN ('DRAFT','APPROVED','REVOKED')),
        created_by BIGINT NOT NULL REFERENCES users(id),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        approved_by BIGINT REFERENCES users(id),
        approved_at TIMESTAMPTZ,
        revoked_by BIGINT REFERENCES users(id),
        revoked_at TIMESTAMPTZ,
        CHECK (NOT isempty(effective_period) AND NOT lower_inf(effective_period) AND NOT upper_inf(effective_period)
            AND lower_inc(effective_period) AND NOT upper_inc(effective_period)),
        CONSTRAINT uq_duration_profile_version UNIQUE (operation_code, role_code, capability_id, version),
        CONSTRAINT duration_profiles_approved_no_overlap EXCLUDE USING gist
            (operation_code WITH =, role_code WITH =, capability_id WITH =, effective_period WITH &&)
            WHERE (approval_status = 'APPROVED')
    )""")
    op.execute("CREATE INDEX ix_duration_profiles_lookup ON duration_profiles (operation_code, role_code, capability_id, approval_status)")
    op.execute("""CREATE TABLE resource_availability_windows (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        resource_id TEXT NOT NULL REFERENCES resources(id) ON DELETE RESTRICT,
        period TSTZRANGE NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('AVAILABLE','MAINTENANCE','UNAVAILABLE')),
        source TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','CANCELLED')),
        created_by BIGINT NOT NULL REFERENCES users(id),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        cancelled_by BIGINT REFERENCES users(id),
        cancelled_at TIMESTAMPTZ,
        CHECK (NOT isempty(period) AND NOT lower_inf(period) AND NOT upper_inf(period)
            AND lower_inc(period) AND NOT upper_inc(period)),
        CONSTRAINT resource_availability_windows_no_overlap EXCLUDE USING gist
            (resource_id WITH =, period WITH &&) WHERE (status = 'ACTIVE')
    )""")
    op.execute("CREATE INDEX ix_resource_availability_resource_period ON resource_availability_windows (resource_id, status)")


def downgrade() -> None:
    op.execute("DROP TABLE resource_availability_windows")
    op.execute("DROP TABLE duration_profiles")
    op.execute("DROP TABLE job_resource_requirements")
    op.execute("DROP TABLE resource_capabilities")
    op.execute("DROP TABLE capabilities")

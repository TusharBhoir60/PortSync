"""Add account lifecycle states and normalized email uniqueness.

Revision ID: 0004_user_account_lifecycle
Revises: 0003_scheduling_data
"""
from alembic import op
import sqlalchemy as sa


revision = "0004_user_account_lifecycle"
down_revision = "0003_scheduling_data"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Abort without changing account rows if normalization would merge identities.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM users
                GROUP BY lower(btrim(email))
                HAVING count(*) > 1
            ) THEN
                RAISE EXCEPTION 'users contain duplicate normalized email addresses; resolve collisions before migration';
            END IF;
        END $$
    """)
    op.execute("UPDATE users SET email = lower(btrim(email)) WHERE email <> lower(btrim(email))")
    op.add_column("users", sa.Column("account_status", sa.Text(), nullable=True))
    op.execute("UPDATE users SET account_status = CASE WHEN active THEN 'ACTIVE' ELSE 'DISABLED' END")
    op.alter_column("users", "account_status", nullable=False, server_default="ACTIVE")
    op.alter_column("users", "role", nullable=True)
    # The original raw CREATE TABLE omitted an explicit name, so PostgreSQL
    # assigns users_role_check; tolerate either name across schema histories.
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_role")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check")
    op.create_check_constraint(
        "ck_users_role",
        "users",
        "role IS NULL OR role IN ('ADMIN','PORT_OPERATOR','EQUIPMENT_OPERATOR','YARD_OPERATOR','CUSTOMS_DISPATCH')",
    )
    op.create_check_constraint(
        "ck_users_account_status", "users", "account_status IN ('PENDING','ACTIVE','REJECTED','DISABLED')"
    )
    op.create_check_constraint(
        "ck_users_active_matches_account_status", "users", "(account_status = 'ACTIVE') = active"
    )
    op.create_check_constraint(
        "ck_active_users_have_role", "users", "account_status <> 'ACTIVE' OR role IS NOT NULL"
    )
    op.create_index("ix_users_account_status_id", "users", ["account_status", "id"])
    op.execute("CREATE UNIQUE INDEX uq_users_normalized_email ON users (lower(btrim(email)))")


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM users
                WHERE account_status IN ('PENDING','REJECTED') OR role IS NULL
            ) THEN
                RAISE EXCEPTION 'account lifecycle data cannot be represented by the legacy users schema';
            END IF;
        END $$
    """)
    op.drop_index("uq_users_normalized_email", table_name="users")
    op.drop_index("ix_users_account_status_id", table_name="users")
    op.drop_constraint("ck_active_users_have_role", "users", type_="check")
    op.drop_constraint("ck_users_active_matches_account_status", "users", type_="check")
    op.drop_constraint("ck_users_account_status", "users", type_="check")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.alter_column("users", "role", nullable=False)
    op.drop_column("users", "account_status")
    # Email values are normalized by upgrade and are intentionally not rewritten
    # on downgrade; reverting case cannot safely restore prior user input.

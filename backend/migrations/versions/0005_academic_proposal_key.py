"""Enforce one approval per academic proposal across retries."""
from alembic import op

revision = "0005_academic_proposal_key"
down_revision = "0004_user_account_lifecycle"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE UNIQUE INDEX uq_academic_proposal ON plans ((details->>'proposal_id'))
                  WHERE details->>'kind' = 'academic_rail_v1'""")


def downgrade():
    op.drop_index("uq_academic_proposal", table_name="plans")

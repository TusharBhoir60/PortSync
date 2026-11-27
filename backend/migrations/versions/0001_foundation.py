"""Establish the migration baseline without introducing business tables."""

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Milestone 1 intentionally creates no domain schema.
    pass


def downgrade() -> None:
    pass

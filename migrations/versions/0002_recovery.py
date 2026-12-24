"""Bound reconciliation lookups as completed job history grows."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_index("job_history", "jobs", ["queue", "work_key", "state"])


def downgrade() -> None:
    op.drop_index("job_history", table_name="jobs")

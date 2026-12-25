"""Share request budgets across API instances and restarts."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE rate_limit_buckets (
            environment text NOT NULL,
            actor_id bigint NOT NULL REFERENCES actors(id),
            operation text NOT NULL,
            full_at timestamptz NOT NULL,
            PRIMARY KEY (environment, actor_id, operation)
        )
    """)


def downgrade() -> None:
    op.drop_table("rate_limit_buckets")

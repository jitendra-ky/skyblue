"""PostGIS, domain tables, guarded assignments and derived capacity."""

from __future__ import annotations

from alembic import op

from tomato.adapters.postgres.models_v1 import metadata

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    metadata.create_all(op.get_bind(), checkfirst=False)
    op.execute("""
    CREATE FUNCTION protect_load() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF (TG_OP='INSERT' AND NEW.active_load<>0) OR
           (TG_OP='UPDATE' AND pg_trigger_depth()=1 AND NEW.active_load<>OLD.active_load) THEN
           RAISE EXCEPTION 'assignment-owned load' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER derived_load BEFORE INSERT OR UPDATE OF active_load ON riders FOR EACH ROW EXECUTE FUNCTION protect_load()"
    )
    op.execute("""
    CREATE FUNCTION maintain_assignment_load() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP='INSERT' AND NEW.ended_at IS NULL THEN
            UPDATE riders SET active_load=active_load+1 WHERE id=NEW.rider_id AND active_load<capacity;
        ELSIF TG_OP='UPDATE' AND OLD.ended_at IS NULL AND NEW.ended_at IS NOT NULL
          AND (NEW.offer_id,NEW.order_id,NEW.rider_id,NEW.assigned_at) =
              (OLD.offer_id,OLD.order_id,OLD.rider_id,OLD.assigned_at) THEN
            UPDATE riders SET active_load=active_load-1 WHERE id=OLD.rider_id AND active_load>0;
        ELSE
            RAISE EXCEPTION 'immutable assignment' USING ERRCODE='23514';
        END IF;
        IF NOT FOUND THEN RAISE EXCEPTION 'capacity violation' USING ERRCODE='23514'; END IF;
        RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER assignment_load AFTER INSERT OR UPDATE OR DELETE ON assignments FOR EACH ROW EXECUTE FUNCTION maintain_assignment_load()"
    )


def downgrade() -> None:
    metadata.drop_all(op.get_bind(), checkfirst=False)
    op.execute("DROP FUNCTION maintain_assignment_load()")
    op.execute("DROP FUNCTION protect_load()")

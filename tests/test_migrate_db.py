"""The migration runner against a real Postgres."""

import psycopg
import pytest

from askops.db.migrate import MigrationError, load_migrations, migrate

VIEWS = {
    "v_invoices",
    "v_subscription_health",
    "v_payment_attempts",
    "v_invoice_lines",
    "v_adjustments",
    "v_revenue_monthly",
}

OPS_TABLES = {
    "organization",
    "plan",
    "subscription",
    "invoice",
    "payment_attempt",
    "invoice_line_item",
    "credit_note",
    "refund",
    "dispute",
    "fx_rate",
}


def test_applies_every_file_once(empty_db: str) -> None:
    first = migrate(empty_db)
    assert first == [m.name for m in load_migrations()]
    assert migrate(empty_db) == []


def test_creates_the_tables_and_six_views(migrated_db: str) -> None:
    with psycopg.connect(migrated_db) as conn:
        rows = conn.execute(
            "SELECT table_name, table_type FROM information_schema.tables"
            " WHERE table_schema = 'ops_data'"
        ).fetchall()
    tables = {name for name, kind in rows if kind == "BASE TABLE"}
    views = {name for name, kind in rows if kind == "VIEW"}
    assert tables == OPS_TABLES
    assert views == VIEWS


def test_every_view_carries_organization_id(migrated_db: str) -> None:
    # The scope rewrite (F13) filters each view on this column.
    with psycopg.connect(migrated_db) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.columns"
            " WHERE table_schema = 'ops_data' AND column_name = 'organization_id'"
        ).fetchall()
    assert {name for (name,) in rows} >= VIEWS


def test_refuses_an_edited_migration(migrated_db: str) -> None:
    with psycopg.connect(migrated_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE public.schema_migration SET checksum = 'edited' WHERE version = '0002'"
        )
    with pytest.raises(MigrationError, match="changed after it was applied"):
        migrate(migrated_db)


def test_refuses_a_migration_it_does_not_know(migrated_db: str) -> None:
    with psycopg.connect(migrated_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO public.schema_migration (version, name, checksum)"
            " VALUES ('9999', '9999_from_the_future.sql', 'x')"
        )
    with pytest.raises(MigrationError, match="does not know"):
        migrate(migrated_db)


def test_a_failing_file_leaves_nothing_behind(empty_db: str) -> None:
    # 0001 creates the schemas; if it failed half-way, nothing of it may remain.
    with psycopg.connect(empty_db, autocommit=True) as conn:
        conn.execute("CREATE SCHEMA askops")  # makes 0001 fail on its second statement
    with pytest.raises(psycopg.errors.DuplicateSchema):
        migrate(empty_db)
    with psycopg.connect(empty_db) as conn:
        ops = conn.execute("SELECT 1 FROM pg_namespace WHERE nspname = 'ops_data'").fetchone()
        done = conn.execute("SELECT count(*) FROM public.schema_migration").fetchone()
    assert ops is None
    assert done == (0,)

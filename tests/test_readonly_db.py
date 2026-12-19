"""The read-only role (F04): the six views and nothing else, read-only, with a timeout."""

from __future__ import annotations

import psycopg
import pytest
from psycopg import errors, sql

from askops.datagen.generate import SMALL, generate
from askops.datagen.load import load
from askops.db.limits import MODEL_VIEWS


def test_reader_can_query_every_view(migrated_db: str, reader_url: str) -> None:
    load(migrated_db, generate(SMALL))
    with psycopg.connect(reader_url) as conn:
        for view in MODEL_VIEWS:
            q = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("ops_data", view))
            row = conn.execute(q).fetchone()
            assert row is not None and row[0] > 0, view


@pytest.mark.parametrize("table", ["invoice", "payment_attempt", "organization", "fx_rate"])
def test_reader_cannot_read_base_tables(reader_url: str, table: str) -> None:
    with psycopg.connect(reader_url) as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute(sql.SQL("SELECT 1 FROM {}").format(sql.Identifier("ops_data", table)))


def test_reader_cannot_read_app_tables(reader_url: str) -> None:
    with psycopg.connect(reader_url) as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute("SELECT 1 FROM askops.app_user")


def test_sessions_are_read_only_by_default(reader_url: str) -> None:
    with psycopg.connect(reader_url) as conn:
        assert conn.execute("SHOW default_transaction_read_only").fetchone() == ("on",)
        with pytest.raises(errors.ReadOnlySqlTransaction):
            conn.execute("CREATE TEMP TABLE t (x int)")


def test_writes_are_refused_even_outside_read_only_mode(reader_url: str) -> None:
    with psycopg.connect(reader_url) as conn:
        conn.execute("SET default_transaction_read_only = off")
        conn.commit()
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("DELETE FROM ops_data.invoice")


def test_slow_queries_are_stopped(reader_url: str) -> None:
    with psycopg.connect(reader_url) as conn:
        assert conn.execute("SHOW statement_timeout").fetchone() == ("5s",)
        conn.execute("SET statement_timeout = '200ms'")  # same mechanism, faster test
        with pytest.raises(errors.QueryCanceled):
            conn.execute("SELECT pg_sleep(2)")


def test_reader_can_convert_currencies(migrated_db: str, reader_url: str) -> None:
    load(migrated_db, generate(SMALL))
    with psycopg.connect(reader_url) as conn:
        # fx_convert reads fx_rate, which the reader may not read directly.
        row = conn.execute(
            "SELECT ops_data.fx_convert(10000, 'EUR', 'USD', current_date)"
        ).fetchone()
        assert row is not None and row[0] is not None and row[0] > 10000
        row = conn.execute(
            "SELECT sum(overdue_amount_usd_cents) FROM ops_data.v_subscription_health"
        ).fetchone()
        assert row is not None and row[0] is not None

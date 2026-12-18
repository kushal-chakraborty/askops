"""Loading generated data into a real database, and reading it back through the views."""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import sql

from askops.datagen.generate import SMALL, TABLES, generate
from askops.datagen.load import load

ANCHOR = datetime(2026, 12, 18, 9, tzinfo=UTC)


def table_counts(url: str) -> dict[str, int]:
    with psycopg.connect(url) as conn:
        counts = {}
        for name in TABLES:
            q = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("ops_data", name))
            row = conn.execute(q).fetchone()
            assert row is not None
            counts[name] = row[0]
        return counts


def test_load_writes_every_row(migrated_db: str) -> None:
    ds = generate(SMALL, ANCHOR)
    assert load(migrated_db, ds) == ds.counts()
    assert table_counts(migrated_db) == ds.counts()


def test_reload_replaces_instead_of_adding(migrated_db: str) -> None:
    load(migrated_db, generate(SMALL, ANCHOR))
    other = generate(SMALL, ANCHOR.replace(day=1))
    load(migrated_db, other)
    assert table_counts(migrated_db) == other.counts()


def test_failed_load_keeps_the_old_data(migrated_db: str) -> None:
    good = generate(SMALL, ANCHOR)
    load(migrated_db, good)
    bad = generate(SMALL, ANCHOR)
    bad.tables["invoice"] = bad.tables["invoice"][1:]  # line items now point at a missing invoice
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        load(migrated_db, bad)
    assert table_counts(migrated_db) == good.counts()


def test_views_see_the_loaded_data(migrated_db: str) -> None:
    ds = generate(SMALL, ANCHOR)
    load(migrated_db, ds)
    with psycopg.connect(migrated_db) as conn:
        n_invoices = conn.execute("SELECT count(*) FROM ops_data.v_invoices").fetchone()
        assert n_invoices == (ds.counts()["invoice"],)

        # Summing lines in the view gives back the invoice totals: amounts are consistent.
        mismatched = conn.execute(
            """
            SELECT count(*) FROM ops_data.v_invoices v
            WHERE v.amount_cents <> (SELECT sum(l.amount_cents) FROM ops_data.v_invoice_lines l
                                     WHERE l.invoice_id = v.invoice_id)
            """
        ).fetchone()
        assert mismatched == (0,)

        # One currency per org, so every amount converts and nothing is left out.
        months = conn.execute(
            "SELECT count(*), sum(unconverted_events), max(month) FROM ops_data.v_revenue_monthly"
        ).fetchone()
        assert months is not None
        assert months[0] > 0
        assert months[1] == 0
        assert months[2] <= ANCHOR.date()

        statuses = conn.execute(
            "SELECT DISTINCT subscription_status FROM ops_data.v_subscription_health"
        ).fetchall()
        assert {s for (s,) in statuses} >= {"active", "past_due"}

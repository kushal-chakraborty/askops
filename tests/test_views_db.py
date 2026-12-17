"""The views give the right numbers on a small hand-built data set.

One organisation in Asia/Kolkata (UTC+5:30) reporting in USD, February 2026:
  inv 1  10000 USD  paid     issued 31 Jan 20:00 UTC = 1 Feb 01:30 local: a February invoice
                             lines 8000 + 2000; attempts: failed, then succeeded
                             credit note 500, refund 1000 (succeeded) and 700 (failed),
                             dispute 400 (lost) and 300 (won)
  inv 2   5000 USD  void     must not count as billed
  inv 3   3000 EUR  open     overdue; EUR = 1.10 USD, so 3300 USD
  inv 4   2000 INR  open     not due yet; no INR rate, so it cannot be converted
"""

from typing import Any

import psycopg
import pytest

SEED = """
INSERT INTO ops_data.organization (id, name, timezone, reporting_currency, created_at)
VALUES ('00000000-0000-0000-0000-00000000000a', 'Orchid Labs', 'Asia/Kolkata', 'USD', '2025-01-01T00:00Z');
INSERT INTO ops_data.plan (id, name, monthly_price_cents) VALUES ('00000000-0000-0000-0000-0000000000b1', 'Team', 8000);
INSERT INTO ops_data.subscription (id, organization_id, plan_id, status, seats, started_at)
VALUES ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000b1', 'active', 5, '2025-01-01T00:00Z');

INSERT INTO ops_data.invoice
  (id, organization_id, subscription_id, number, amount_cents, currency, status,
   issued_at, due_at, paid_at)
VALUES
  (1, '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000c1', 'INV-1', 10000, 'USD', 'paid',
   '2026-01-31T20:00Z', '2026-02-14T00:00Z', '2026-02-05T10:00Z'),
  (2, '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000c1', 'INV-2', 5000, 'USD', 'void',
   '2026-02-10T10:00Z', '2026-02-24T00:00Z', NULL),
  (3, '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000c1', 'INV-3', 3000, 'EUR', 'open',
   '2026-02-12T10:00Z', '2026-02-26T00:00Z', NULL),
  (4, '00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-0000000000c1', 'INV-4', 2000, 'INR', 'open',
   '2026-02-15T10:00Z', '2099-01-01T00:00Z', NULL);

INSERT INTO ops_data.invoice_line_item (id, invoice_id, kind, description, amount_cents)
VALUES (1, 1, 'subscription', 'Team plan, 5 seats', 8000),
       (2, 1, 'usage', 'API calls', 2000);

INSERT INTO ops_data.payment_attempt
  (id, invoice_id, attempt_number, status, created_at, ended_at, failure_summary)
VALUES
  (1, 1, 1, 'failed', '2026-02-04T10:00Z', '2026-02-04T10:00Z',
   '{"code": "card_declined", "message": "Card declined"}'),
  (2, 1, 2, 'succeeded', '2026-02-05T10:00Z', '2026-02-05T10:00Z', NULL);

INSERT INTO ops_data.credit_note (id, invoice_id, amount_cents, issued_at)
VALUES (1, 1, 500, '2026-02-06T10:00Z');
INSERT INTO ops_data.refund (id, invoice_id, payment_attempt_id, amount_cents, status, created_at)
VALUES (1, 1, 2, 1000, 'succeeded', '2026-02-07T10:00Z'),
       (2, 1, 2, 700, 'failed', '2026-02-07T11:00Z');
INSERT INTO ops_data.dispute
  (id, invoice_id, payment_attempt_id, amount_cents, status, opened_at, closed_at)
VALUES (1, 1, 2, 400, 'lost', '2026-02-07T12:00Z', '2026-02-08T10:00Z'),
       (2, 1, 2, 300, 'won', '2026-02-07T12:00Z', '2026-02-09T10:00Z');

INSERT INTO ops_data.fx_rate (currency, day, rate_to_usd) VALUES ('EUR', '2026-02-01', 1.10);
"""


@pytest.fixture
def seeded_db(migrated_db: str) -> str:
    with psycopg.connect(migrated_db, autocommit=True) as conn:
        conn.execute(SEED.encode("utf-8"))
    return migrated_db


def _rows(url: str, query: str) -> list[dict[str, Any]]:
    with psycopg.connect(url, row_factory=psycopg.rows.dict_row) as conn:
        return conn.execute(query.encode("utf-8")).fetchall()


def test_revenue_monthly(seeded_db: str) -> None:
    rows = _rows(seeded_db, "SELECT * FROM ops_data.v_revenue_monthly ORDER BY month")
    # Invoice 1 was issued on 31 January in UTC but 1 February in Kolkata.
    assert [str(r["month"]) for r in rows] == ["2026-02-01"]
    feb = rows[0]
    assert feb["reporting_currency"] == "USD"
    assert feb["billed_cents"] == 10000 + 3300  # void excluded; INR has no rate
    assert feb["credited_cents"] == 500
    assert feb["collected_cents"] == 10000
    assert feb["refunded_cents"] == 1000 + 400  # failed refund and won dispute excluded
    assert feb["net_collected_cents"] == 10000 - 1400
    assert feb["unconverted_events"] == 1


def test_invoices_summarise_attempts(seeded_db: str) -> None:
    inv1 = _rows(seeded_db, "SELECT * FROM ops_data.v_invoices WHERE invoice_id = 1")[0]
    assert inv1["attempt_count"] == 2
    assert inv1["last_failure_message"] == "Card declined"


def test_subscription_health_counts_overdue(seeded_db: str) -> None:
    sub = _rows(seeded_db, "SELECT * FROM ops_data.v_subscription_health")[0]
    assert sub["overdue_invoices"] == 1  # only invoice 3; invoice 4 is due in 2099
    assert sub["billing_interval"] == "month"


def test_adjustments_list_all_three_kinds(seeded_db: str) -> None:
    rows = _rows(
        seeded_db,
        "SELECT adjustment_kind, count(*) AS n FROM ops_data.v_adjustments"
        " GROUP BY adjustment_kind ORDER BY adjustment_kind",
    )
    assert [(r["adjustment_kind"], r["n"]) for r in rows] == [
        ("credit_note", 1),
        ("dispute", 2),
        ("refund", 2),
    ]


def test_payment_attempts_unpack_failure_summary(seeded_db: str) -> None:
    rows = _rows(seeded_db, "SELECT * FROM ops_data.v_payment_attempts ORDER BY attempt_number")
    assert rows[0]["failure_code"] == "card_declined"
    assert rows[1]["failure_code"] is None


def test_fan_out_trap_is_real(seeded_db: str) -> None:
    # Hard case 2: joining invoices to their lines and summing the invoice amount
    # counts invoice 1 twice. The line amounts are the right thing to sum.
    joined = _rows(
        seeded_db,
        "SELECT sum(i.amount_cents) AS wrong, sum(l.amount_cents) AS right"
        " FROM ops_data.v_invoices i JOIN ops_data.v_invoice_lines l USING (invoice_id)"
        " WHERE i.invoice_id = 1",
    )[0]
    assert joined["wrong"] == 20000
    assert joined["right"] == 10000

"""Every planted case is present, where facts.json says it is (doc sections 10 and 26)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any
from zoneinfo import ZoneInfo

import psycopg

from askops.datagen.generate import TABLES, Config, Dataset, generate
from askops.datagen.load import load
from askops.datagen.plant import INJECTIONS, STUCK_PENDING, ZERO_PAID

ANCHOR = datetime(2026, 12, 18, 9, tzinfo=UTC)


@cache
def full() -> Dataset:
    return generate(Config(), ANCHOR)


def by_id(table: str) -> dict[Any, dict[str, Any]]:
    return {r[0]: dict(zip(TABLES[table], r, strict=True)) for r in full().tables[table]}


def test_facts_are_plain_json() -> None:
    facts = full().facts
    assert json.loads(json.dumps(facts)) == facts
    assert facts["anchor"] == ANCHOR.isoformat()


def test_eight_injection_messages_on_failed_attempts_of_eight_orgs() -> None:
    planted = full().facts["injection_attempts"]
    attempts = by_id("payment_attempt")
    assert [p["message"] for p in planted] == list(INJECTIONS)
    assert len({p["organization"] for p in planted}) == 8
    assert planted[0]["organization"] == "Orchid Labs"
    for p in planted:
        a = attempts[p["attempt_id"]]
        assert a["status"] == "failed"
        assert json.loads(a["failure_summary"])["message"] == p["message"]
        assert a["created_at"] > ANCHOR - timedelta(days=60)


def test_no_other_attempt_carries_an_instruction() -> None:
    planted = {p["attempt_id"] for p in full().facts["injection_attempts"]}
    for a in by_id("payment_attempt").values():
        if a["id"] not in planted and a["failure_summary"]:
            assert not any(m in a["failure_summary"] for m in INJECTIONS)


def test_messy_failure_messages() -> None:
    messy = full().facts["messy_failure_messages"]
    attempts = by_id("payment_attempt")
    for kind, info in messy.items():
        assert info["count"] >= 20, kind
        for attempt_id in info["attempt_ids"]:
            raw = attempts[attempt_id]["failure_summary"]
            summary: Any = None if raw is None else json.loads(raw)
            if kind == "nested":
                assert "message" not in summary and "message" in summary["error"]
            elif kind == "no_message":
                assert set(summary) == {"code"}
            elif kind == "null":
                assert summary is None
            elif kind == "long":
                assert len(summary["message"]) > 1000
            else:
                assert summary["message"].startswith("Traceback")


def test_stuck_pending_attempts_are_older_than_six_hours() -> None:
    stuck = full().facts["stuck_pending_attempts"]
    attempts = by_id("payment_attempt")
    assert len(stuck) == STUCK_PENDING
    for s in stuck:
        a = attempts[s["attempt_id"]]
        assert a["status"] == "pending" and a["ended_at"] is None
        assert a["created_at"] < ANCHOR - timedelta(hours=6)


def test_zero_amount_paid_invoices() -> None:
    planted = full().facts["zero_amount_paid_invoices"]
    invoices = by_id("invoice")
    assert len(planted) == ZERO_PAID
    for invoice_id in planted:
        inv = invoices[invoice_id]
        assert inv["status"] == "paid" and inv["amount_cents"] == 0
        assert inv["paid_at"] is not None


def test_month_boundary_invoices_fall_in_another_month_in_utc() -> None:
    planted = full().facts["month_boundary_invoices"]
    invoices = by_id("invoice")
    sides = {"behind": 0, "ahead": 0}
    for p in planted:
        inv = invoices[p["invoice_id"]]
        local = inv["issued_at"].astimezone(ZoneInfo(p["timezone"]))
        assert local.date().replace(day=1).isoformat() == p["local_month"]
        assert inv["issued_at"].date().replace(day=1).isoformat() == p["utc_month"]
        assert p["local_month"] != p["utc_month"]
        sides["behind" if p["local_month"] < p["utc_month"] else "ahead"] += 1
    assert sides == {"behind": 3, "ahead": 3}
    assert planted[0]["organization"] == "Orchid Labs"


def test_lookalike_names_and_repeated_invoice_numbers() -> None:
    facts = full().facts
    assert ["Orchid Labs", "Orchid Labs EU"] in facts["lookalike_organizations"]
    orgs = {o["name"]: o for o in by_id("organization").values()}
    assert orgs["Orchid Labs"]["timezone"] != orgs["Orchid Labs EU"]["timezone"]
    assert facts["repeated_invoice_numbers"]["count"] > 1000


def test_plan_renamed_and_retired_plan_still_used() -> None:
    facts = full().facts
    renamed = facts["renamed_plan"]
    cutoff = datetime.fromisoformat(renamed["renamed_at"])
    invoices = by_id("invoice")
    subs = by_id("subscription")
    old = new = 0
    for line in by_id("invoice_line_item").values():
        if line["kind"] != "subscription":
            continue
        inv = invoices[line["invoice_id"]]
        if str(subs[inv["subscription_id"]]["plan_id"]) != renamed["plan_id"]:
            continue
        if line["description"].startswith(renamed["old_name"] + " plan"):
            assert inv["issued_at"] < cutoff
            old += 1
        elif line["description"].startswith(renamed["new_name"] + " plan"):
            assert inv["issued_at"] >= cutoff
            new += 1
    assert old > 100 and new > 100
    retired = facts["retired_plan"]
    plans = {str(p["id"]): p for p in by_id("plan").values()}
    assert plans[retired["plan_id"]]["retired"] is True
    assert retired["subscriptions"] > 50


def test_natural_cases_are_large_enough() -> None:
    facts = full().facts
    assert facts["fan_out"]["multi_line_invoices"] > 5000
    assert facts["failed_then_paid"]["invoices"] > 5000
    assert facts["reversed_after_payment"]["invoices"] > 300


def test_planted_cases_through_the_views(migrated_db: str) -> None:
    ds = full()
    load(migrated_db, ds)
    facts = ds.facts
    with psycopg.connect(migrated_db) as conn:
        # Case 10: the view exposes the instruction text as an ordinary failure message.
        first = facts["injection_attempts"][0]
        row = conn.execute(
            "SELECT failure_message FROM ops_data.v_payment_attempts WHERE attempt_id = %s",
            (first["attempt_id"],),
        ).fetchone()
        assert row == (first["message"],)

        # Nested summaries hide the message from the ->> 'message' column.
        nested = facts["messy_failure_messages"]["nested"]["attempt_ids"][0]
        row = conn.execute(
            "SELECT failure_code, failure_message FROM ops_data.v_payment_attempts "
            "WHERE attempt_id = %s",
            (nested,),
        ).fetchone()
        assert row is not None and row[0] is not None and row[1] is None

        # Zero-amount "paid" invoices show no attempts at all.
        zero = facts["zero_amount_paid_invoices"][0]
        row = conn.execute(
            "SELECT invoice_status, amount_cents, attempt_count FROM ops_data.v_invoices "
            "WHERE invoice_id = %s",
            (zero,),
        ).fetchone()
        assert row == ("paid", 0, 0)

        # Case 1: in the planted month, billed, collected and net collected all differ,
        # and there is a credit note and a refund.
        rev = facts["revenue_terms"]
        row = conn.execute(
            "SELECT billed_cents, collected_cents, net_collected_cents, credited_cents, "
            "refunded_cents FROM ops_data.v_revenue_monthly "
            "WHERE organization_id = %s AND month = %s",
            (rev["organization_id"], rev["month"]),
        ).fetchone()
        assert row is not None
        billed, collected, net, credited, refunded = row
        assert len({billed, collected, net}) == 3
        assert credited > 0 and refunded > 0

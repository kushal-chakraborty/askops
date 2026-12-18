"""The generator on its own: reproducible, internally consistent, roughly the planned size."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any

import pytest

from askops.datagen.generate import SMALL, TABLES, Config, Dataset, generate

ANCHOR = datetime(2026, 12, 18, 9, tzinfo=UTC)


@cache
def small() -> Dataset:
    return generate(SMALL, ANCHOR)


@cache
def full() -> Dataset:
    return generate(Config(), ANCHOR)


def rows(ds: Dataset, table: str) -> list[dict[str, Any]]:
    return [dict(zip(TABLES[table], r, strict=True)) for r in ds.tables[table]]


def test_same_seed_and_anchor_give_identical_data() -> None:
    assert generate(SMALL, ANCHOR).digest() == small().digest()


# Pinned so that CI (Linux) proves it builds exactly what a Windows machine builds.
# A deliberate change to the generator changes this value; update it in the same commit.
SMALL_DIGEST = "d96fff2295702cd69896b21c0e2eb48715f1db4cdb94ae4406edcaf064899e53"


def test_small_dataset_matches_the_pinned_digest() -> None:
    assert small().digest() == SMALL_DIGEST


def test_different_seed_or_anchor_gives_different_data() -> None:
    assert generate(replace(SMALL, seed=7), ANCHOR).digest() != small().digest()
    assert generate(SMALL, ANCHOR + timedelta(days=1)).digest() != small().digest()


def test_naive_anchor_is_refused() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        generate(SMALL, datetime(2026, 12, 18))


def test_rows_match_the_column_lists() -> None:
    for name, columns in TABLES.items():
        assert all(len(r) == len(columns) for r in small().tables[name]), name


def test_default_volumes_are_close_to_the_plan() -> None:
    counts = full().counts()
    assert counts["organization"] == 40
    assert counts["subscription"] == 3000
    assert 50_000 <= counts["invoice"] <= 70_000
    assert 85_000 <= counts["payment_attempt"] <= 115_000


@pytest.mark.parametrize("ds", [small, full], ids=["small", "full"])
def test_every_timestamp_is_before_the_anchor(ds: Callable[[], Dataset]) -> None:
    data = ds()
    for name, table in data.tables.items():
        for row in table:
            for column, value in zip(TABLES[name], row, strict=True):
                # A due date may lie ahead, and a line's period may end after the anchor.
                if column in ("due_at", "period_start", "period_end"):
                    continue
                if isinstance(value, datetime):
                    assert value < ANCHOR, (name, column, row)


def test_history_covers_twelve_months() -> None:
    issued = [r["issued_at"] for r in rows(full(), "invoice")]
    assert min(issued) >= ANCHOR - timedelta(days=366)
    assert max(issued) >= ANCHOR - timedelta(days=2)


def test_invoice_amount_equals_its_lines() -> None:
    totals: dict[object, int] = defaultdict(int)
    for line in rows(full(), "invoice_line_item"):
        totals[line["invoice_id"]] += line["amount_cents"]
    for inv in rows(full(), "invoice"):
        assert inv["amount_cents"] == totals[inv["id"]], inv


def test_invoices_belong_to_their_subscription_org_and_currency() -> None:
    ds = full()
    sub_org = {s["id"]: s["organization_id"] for s in rows(ds, "subscription")}
    org_currency = {o["id"]: o["reporting_currency"] for o in rows(ds, "organization")}
    for inv in rows(ds, "invoice"):
        assert sub_org[inv["subscription_id"]] == inv["organization_id"]
        assert org_currency[inv["organization_id"]] == inv["currency"]  # one currency per org


def test_invoice_numbers_are_unique_within_an_org_but_repeat_across_orgs() -> None:
    by_org: dict[object, set[object]] = defaultdict(set)
    all_numbers: list[object] = []
    for inv in rows(full(), "invoice"):
        assert inv["number"] not in by_org[inv["organization_id"]]
        by_org[inv["organization_id"]].add(inv["number"])
        all_numbers.append(inv["number"])
    assert len(set(all_numbers)) < len(all_numbers)  # hard case 9 needs the repeats


def test_attempts_are_numbered_and_match_the_invoice_status() -> None:
    ds = full()
    zero_paid = set(ds.facts["zero_amount_paid_invoices"])
    attempts: dict[object, list[dict[str, Any]]] = defaultdict(list)
    for a in rows(ds, "payment_attempt"):
        attempts[a["invoice_id"]].append(a)
    failed_without_summary = 0
    for inv in rows(ds, "invoice"):
        tries = attempts[inv["id"]]
        assert [a["attempt_number"] for a in tries] == list(range(1, len(tries) + 1))
        assert len(tries) <= 4
        succeeded = [a for a in tries if a["status"] == "succeeded"]
        if inv["id"] in zero_paid:  # planted: "paid" with nothing charged
            assert inv["status"] == "paid" and inv["amount_cents"] == 0 and tries == []
        elif inv["status"] == "paid":
            assert len(succeeded) == 1
            assert succeeded[0] is tries[-1]
            assert inv["paid_at"] == succeeded[0]["ended_at"]
        else:
            assert succeeded == []
            assert inv["paid_at"] is None
        for a in tries:
            assert a["created_at"] >= inv["issued_at"]
            assert (a["status"] == "pending") == (a["ended_at"] is None)
            if a["status"] != "failed":
                assert a["failure_summary"] is None
            elif a["failure_summary"] is None:
                failed_without_summary += 1
    # The only failed attempts without a summary are the planted ones.
    assert failed_without_summary == ds.facts["messy_failure_messages"]["null"]["count"]


def test_mixed_payment_outcomes_are_present() -> None:
    ds = full()
    statuses = {r["status"] for r in rows(ds, "invoice")}
    assert statuses == {"open", "paid", "void", "uncollectible"}
    retried_then_paid = {
        a["invoice_id"]
        for a in rows(ds, "payment_attempt")
        if a["status"] == "succeeded" and a["attempt_number"] > 1
    }
    assert len(retried_then_paid) > 1000  # hard case 5: failed, then recovered


def test_adjustments_follow_their_invoice() -> None:
    ds = full()
    invoices = {i["id"]: i for i in rows(ds, "invoice")}
    for r in rows(ds, "refund"):
        inv = invoices[r["invoice_id"]]
        assert inv["status"] == "paid"
        assert r["created_at"] > inv["paid_at"]
        assert 0 < r["amount_cents"] <= inv["amount_cents"]
    for d in rows(ds, "dispute"):
        assert invoices[d["invoice_id"]]["status"] == "paid"
        assert (d["status"] == "open") == (d["closed_at"] is None)
    for c in rows(ds, "credit_note"):
        assert invoices[c["invoice_id"]]["status"] != "void"
    assert {r["status"] for r in rows(ds, "refund")} >= {"succeeded", "failed"}
    assert {d["status"] for d in rows(ds, "dispute")} >= {"won", "lost"}


def test_orgs_use_several_time_zones_and_orchid_labs_exists() -> None:
    orgs = rows(full(), "organization")
    assert len({o["timezone"] for o in orgs}) >= 10
    assert len({o["name"] for o in orgs}) == len(orgs)
    assert "Orchid Labs" in {o["name"] for o in orgs}


def test_fx_rates_cover_every_day_for_each_non_usd_currency() -> None:
    days: dict[object, set[object]] = defaultdict(set)
    for r in rows(small(), "fx_rate"):
        days[r["currency"]].add(r["day"])
    assert set(days) == {"EUR", "GBP", "INR"}
    assert len({len(d) for d in days.values()}) == 1

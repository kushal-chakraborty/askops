"""Seeded generator for the synthetic billing history (doc section 10, task F03).

Everything here is made up. The same seed and the same anchor time always give the same
rows. Dates are placed relative to the anchor (by default, the hour the generator runs),
so views that compare with now(), such as overdue invoices, see a realistic picture.

This module builds plain Python rows and never touches a database; ``load.py`` writes them.
"""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

Row = tuple[object, ...]

# Column order of every ops_data table, in load order (parents before children).
TABLES: dict[str, tuple[str, ...]] = {
    "organization": ("id", "name", "timezone", "reporting_currency", "created_at"),
    "plan": ("id", "name", "monthly_price_cents", "currency", "retired"),
    "subscription": (
        "id", "organization_id", "plan_id", "status", "billing_interval", "seats",
        "started_at", "canceled_at",
    ),
    "invoice": (
        "id", "organization_id", "subscription_id", "number", "amount_cents", "currency",
        "status", "issued_at", "due_at", "paid_at",
    ),
    "invoice_line_item": (
        "id", "invoice_id", "kind", "description", "quantity", "amount_cents",
        "period_start", "period_end",
    ),
    "payment_attempt": (
        "id", "invoice_id", "attempt_number", "status", "created_at", "ended_at",
        "failure_summary",
    ),
    "credit_note": ("id", "invoice_id", "amount_cents", "currency", "reason", "issued_at"),
    "refund": (
        "id", "invoice_id", "payment_attempt_id", "amount_cents", "currency", "status",
        "reason", "created_at",
    ),
    "dispute": (
        "id", "invoice_id", "payment_attempt_id", "amount_cents", "currency", "status",
        "reason", "opened_at", "closed_at",
    ),
    "fx_rate": ("currency", "day", "rate_to_usd"),
}  # fmt: skip


@dataclass(frozen=True)
class Config:
    """Sizes of the history. The defaults are the doc's stage 1 volumes."""

    seed: int = 42
    organizations: int = 40
    subscriptions: int = 3000
    months: int = 12


SMALL = Config(organizations=4, subscriptions=60)
"""A quick dataset for tests and demos."""


@dataclass
class Dataset:
    config: Config
    anchor: datetime
    tables: dict[str, list[Row]]
    facts: dict[str, Any] = field(default_factory=dict)
    """What was planted where (JSON-ready): the evals read this instead of guessing."""

    def counts(self) -> dict[str, int]:
        return {name: len(rows) for name, rows in self.tables.items()}

    def digest(self) -> str:
        """SHA-256 over every row in load order: equal digests mean equal data."""
        h = hashlib.sha256()
        for name in TABLES:
            h.update(name.encode())
            for row in self.tables[name]:
                h.update(repr(row).encode())
        return h.hexdigest()


def default_anchor() -> datetime:
    """The current hour in UTC: data is placed relative to the day it is loaded."""
    return datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


def generate(config: Config = Config(), anchor: datetime | None = None) -> Dataset:  # noqa: B008
    """Build the whole history ending just before ``anchor``."""
    if anchor is None:
        anchor = default_anchor()
    if anchor.tzinfo is None:
        raise ValueError("anchor must be timezone-aware")
    from askops.datagen.plant import plant  # here, not at the top: plant imports this module

    dataset = _Builder(config, anchor.astimezone(UTC)).build()
    plant(dataset)
    return dataset


# --- word lists (stable on purpose: a library upgrade must not change the data) ---------

_NAME_FIRST = (
    "Orchid", "Juniper", "Cobalt", "Maple", "Harbor", "Quill", "Saffron", "Tundra",
    "Ember", "Lumen", "Basalt", "Willow", "Marlin", "Copper", "Nimbus", "Pebble",
    "Aster", "Falcon", "Indigo", "Kestrel", "Larch", "Meadow", "Onyx", "Prairie",
    "Rook", "Sorrel", "Thistle", "Umber", "Vale", "Wren", "Yarrow", "Zephyr",
)  # fmt: skip
_NAME_SECOND = (
    "Labs", "Systems", "Health", "Logistics", "Studio", "Analytics", "Foods", "Robotics",
    "Media", "Learning", "Freight", "Clinics",
)  # fmt: skip

# (time zone, currency). Stage 1 uses one currency per organisation.
_ZONES = (
    ("America/New_York", "USD"), ("America/Chicago", "USD"), ("America/Los_Angeles", "USD"),
    ("America/Sao_Paulo", "USD"), ("UTC", "USD"), ("Europe/London", "GBP"),
    ("Europe/Berlin", "EUR"), ("Europe/Paris", "EUR"), ("Asia/Kolkata", "INR"),
    ("Asia/Singapore", "USD"), ("Asia/Tokyo", "USD"), ("Australia/Sydney", "USD"),
)  # fmt: skip

# Per-seat monthly prices in cents, by currency. Usage is priced per unit below.
_TIERS = ("Starter", "Growth", "Pro", "Enterprise")
# Look-alike names on purpose (hard case 9), by organisation position; the positions put
# the second name of each pair in another time zone and currency (see _ZONES).
_FORCED_NAMES: Mapping[int, str] = {
    0: "Orchid Labs",  # the name the doc's examples use
    1: "Maple Freight",
    6: "Orchid Labs EU",
    11: "Maple Freight AU",
}
# Plan renamed part-way through: invoice lines before the rename show the old name.
_RENAMED = ("USD", 1, "Team")  # (currency, tier, old name); renamed 150 days into the window
_LEGACY_PLAN = ("Basic (legacy)", 900)  # retired, but older customers still pay for it
_TIER_WEIGHTS = (40, 30, 20, 10)
_TIER_SEATS = ((1, 10), (5, 40), (20, 120), (80, 400))
_PRICES = {
    "USD": (1200, 2900, 5900, 9900),
    "EUR": (1100, 2700, 5400, 9100),
    "GBP": (950, 2300, 4700, 7900),
    "INR": (99_900, 239_900, 489_900, 819_900),
}
# Starting value of one unit in USD; rates then drift a little each day.
_FX_START = {"EUR": 1.08, "GBP": 1.27, "INR": 0.012}

_METERS = (
    ("API calls (thousands)", 4),
    ("Storage (GB-months)", 9),
    ("Messages sent (hundreds)", 6),
)
_ONE_TIME = (("Onboarding package", 49_00), ("Data migration", 199_00), ("Extra workspace", 29_00))

_FAILURES = (
    ("card_declined", "Your card was declined.", 30),
    ("insufficient_funds", "Your card has insufficient funds.", 25),
    ("expired_card", "Your card has expired.", 12),
    ("authentication_required", "This payment requires customer authentication.", 12),
    ("do_not_honor", "The card issuer declined the payment (do not honor).", 9),
    ("processing_error", "An error occurred while processing the card. Try again later.", 8),
    ("incorrect_cvc", "The card's security code is incorrect.", 4),
)
_CREDIT_REASONS = ("service outage credit", "billing error", "goodwill", "seat count corrected")
_REFUND_REASONS = ("requested_by_customer", "duplicate", "service not delivered")
_DISPUTE_REASONS = ("fraudulent", "product_not_received", "subscription_canceled", "general")

# Dunning: retry 1, 3 and 7 days after the first attempt (up to 4 attempts).
_RETRY_AFTER_DAYS = (0, 1, 3, 7)


# --- internal records ---------------------------------------------------------------------


@dataclass
class _Org:
    id: uuid.UUID
    name: str
    zone: ZoneInfo
    currency: str
    billing_hour: int
    net_days: int
    reliability: float
    weight: float
    created_at: datetime | None = None
    next_number: int = 1


@dataclass
class _Plan:
    id: uuid.UUID
    tier: int
    currency: str
    price: int
    name: str
    retired: bool = False
    old_name: str | None = None
    renamed_at: datetime | None = None

    def name_on(self, at: datetime) -> str:
        """The plan name an invoice issued at ``at`` shows."""
        if self.old_name and self.renamed_at and at < self.renamed_at:
            return self.old_name
        return self.name


@dataclass
class _Sub:
    id: uuid.UUID
    org: _Org
    plan: _Plan
    interval: str
    seats: int
    started_at: datetime
    billing_start: datetime
    canceled_at: datetime | None
    metered: bool
    invoices: list[_Invoice] = field(default_factory=list)


@dataclass
class _Line:
    kind: str
    description: str
    quantity: Decimal
    amount: int
    period_start: datetime | None
    period_end: datetime | None


@dataclass
class _Invoice:
    sub: _Sub
    issued_at: datetime
    lines: list[_Line]
    order: int  # tie-break for equal issue times
    id: int = 0
    status: str = "open"
    paid_at: datetime | None = None
    paid_attempt_id: int | None = None

    @property
    def amount(self) -> int:
        return sum(line.amount for line in self.lines)


def _add_months(d: date, n: int, day: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, day)


class _Builder:
    def __init__(self, config: Config, anchor: datetime) -> None:
        self.config = config
        self.rng = random.Random(config.seed)
        self.anchor = anchor
        start_day = _add_months(anchor.date(), -config.months, min(anchor.day, 28))
        self.window_start = datetime(start_day.year, start_day.month, start_day.day, tzinfo=UTC)
        self.ids = {"line": 0, "attempt": 0, "credit": 0, "refund": 0, "dispute": 0}
        self.tables: dict[str, list[Row]] = {name: [] for name in TABLES}
        self.facts: dict[str, Any] = {}
        self.legacy: _Plan | None = None

    # helpers
    def _uuid(self) -> uuid.UUID:
        return uuid.UUID(int=self.rng.getrandbits(128), version=4)

    def _next(self, key: str) -> int:
        self.ids[key] += 1
        return self.ids[key]

    def _local(self, day: date, hour: int, minute: int, zone: ZoneInfo) -> datetime:
        return datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone).astimezone(UTC)

    def _between(self, start: datetime, end: datetime) -> datetime:
        seconds = max(0, int((end - start).total_seconds()))
        return start + timedelta(seconds=self.rng.randint(0, seconds))

    # stages
    def build(self) -> Dataset:
        orgs = self._organizations()
        plans = self._plans()
        subs = self._subscriptions(orgs, plans)
        invoices = self._invoices(subs)
        self._payments(invoices)
        self._adjustments(invoices)
        self._finish_subscriptions(subs)
        self._finish_organizations(orgs)
        self._fx_rates()
        return Dataset(self.config, self.anchor, self.tables, self.facts)

    def _organizations(self) -> list[_Org]:
        names = [f"{a} {b}" for a in _NAME_FIRST for b in _NAME_SECOND]
        self.rng.shuffle(names)
        names = [n for n in names if n not in _FORCED_NAMES.values()]
        for position in sorted(_FORCED_NAMES):
            names.insert(position, _FORCED_NAMES[position])
        orgs = []
        for i in range(self.config.organizations):
            zone, currency = _ZONES[i % len(_ZONES)] if i < len(_ZONES) else self.rng.choice(_ZONES)
            orgs.append(
                _Org(
                    id=self._uuid(),
                    name=names[i],
                    zone=ZoneInfo(zone),
                    currency=currency,
                    billing_hour=self.rng.randint(0, 5),
                    net_days=self.rng.choice((7, 14, 14, 30)),
                    reliability=self.rng.uniform(0.85, 1.08),
                    weight=self.rng.lognormvariate(0, 0.8),
                )
            )
        return orgs

    def _plans(self) -> dict[tuple[str, int], _Plan]:
        plans = {}
        renamed_at = self.window_start + timedelta(days=150)
        for currency, prices in _PRICES.items():
            for tier, price in enumerate(prices):
                plan = _Plan(self._uuid(), tier, currency, price, _TIERS[tier])
                if (currency, tier) == _RENAMED[:2]:
                    plan.old_name, plan.renamed_at = _RENAMED[2], renamed_at
                    self.facts["renamed_plan"] = {
                        "plan_id": str(plan.id),
                        "old_name": plan.old_name,
                        "new_name": plan.name,
                        "renamed_at": renamed_at.isoformat(),
                    }
                plans[(currency, tier)] = plan
        name, price = _LEGACY_PLAN
        self.legacy = _Plan(self._uuid(), 0, "USD", price, name, retired=True)
        for plan in [*plans.values(), self.legacy]:
            self.tables["plan"].append(
                (plan.id, plan.name, plan.price, plan.currency, plan.retired)
            )
        return plans

    def _subscriptions(self, orgs: list[_Org], plans: dict[tuple[str, int], _Plan]) -> list[_Sub]:
        rng = self.rng
        weights = [o.weight for o in orgs]
        window_days = (self.anchor - self.window_start).days
        subs = []
        for i in range(self.config.subscriptions):
            org = orgs[i] if i < len(orgs) else rng.choices(orgs, weights)[0]
            tier = rng.choices(range(len(_TIERS)), _TIER_WEIGHTS)[0]
            lo, hi = _TIER_SEATS[tier]
            if rng.random() < 0.85:  # older customers, billed through the whole window
                day = self.window_start.date() - timedelta(days=rng.randint(1, 900))
            else:
                day = self.window_start.date() + timedelta(days=rng.randint(0, window_days - 1))
            started = self._local(day, rng.randint(8, 19), rng.randint(0, 59), org.zone)
            trial = rng.random() < 0.4
            billing_start = started + timedelta(days=14) if trial else started
            plan = plans[(org.currency, tier)]
            older = day < self.window_start.date()
            legacy_candidate = plan.currency == "USD" and tier == 0 and older
            if self.legacy and legacy_candidate and rng.random() < 0.3:
                plan = self.legacy
            canceled = None
            if rng.random() < 0.12:
                canceled = billing_start + timedelta(days=rng.randint(20, 700))
                if canceled >= self.anchor:
                    canceled = None
            subs.append(
                _Sub(
                    id=self._uuid(),
                    org=org,
                    plan=plan,
                    interval="year" if rng.random() < 0.12 else "month",
                    seats=rng.randint(lo, hi),
                    started_at=started,
                    billing_start=billing_start,
                    canceled_at=canceled,
                    metered=rng.random() < 0.9,
                )
            )
        return subs

    def _invoices(self, subs: list[_Sub]) -> list[_Invoice]:
        rng = self.rng
        drafts: list[_Invoice] = []
        for sub in subs:
            org = sub.org
            local_start = sub.billing_start.astimezone(org.zone).date()
            bill_day = min(local_start.day, 28)
            step = 12 if sub.interval == "year" else 1
            end = sub.canceled_at or self.anchor
            k = 0
            while True:
                period_day = _add_months(local_start, k * step, bill_day)
                issued = self._local(period_day, org.billing_hour, rng.randint(0, 59), org.zone)
                if issued >= end or issued >= self.anchor:
                    break
                next_day = _add_months(local_start, (k + 1) * step, bill_day)
                period_end = self._local(next_day, 0, 0, org.zone)
                if issued >= self.window_start:
                    drafts.append(self._subscription_invoice(sub, issued, period_end, k == 0))
                    if sub.metered and step == 1 and k > 0:
                        prev = self._local(
                            _add_months(local_start, k - 1, bill_day), 0, 0, org.zone
                        )
                        drafts.append(self._usage_invoice(sub, issued, prev))
                    if rng.random() < 0.2:
                        drafts.append(self._one_time_invoice(sub, issued, period_end))
                k += 1
        # Usage and one-time invoices are placed after the period start; drop any that
        # would fall after the anchor or after the subscription was canceled.
        drafts = [
            d for d in drafts if d.issued_at < min(self.anchor, d.sub.canceled_at or self.anchor)
        ]
        drafts.sort(key=lambda inv: (inv.issued_at, inv.order))
        for n, inv in enumerate(drafts, start=1):
            inv.id = n
            inv.sub.invoices.append(inv)
        return drafts

    def _draft(self, sub: _Sub, issued: datetime, lines: list[_Line]) -> _Invoice:
        return _Invoice(sub, issued, lines, order=self.rng.getrandbits(32))

    def _subscription_invoice(
        self, sub: _Sub, issued: datetime, period_end: datetime, first: bool
    ) -> _Invoice:
        rng = self.rng
        months = 12 if sub.interval == "year" else 1
        base = sub.plan.price * sub.seats * months
        if months == 12:
            base = base * 85 // 100  # yearly discount
        label = "yearly" if months == 12 else "monthly"
        lines = [
            _Line(
                "subscription",
                f"{sub.plan.name_on(issued)} plan, {label}, {sub.seats} seats",
                Decimal(sub.seats),
                base,
                issued,
                period_end,
            )
        ]
        if first and rng.random() < 0.3:
            name, cents = rng.choice(_ONE_TIME)
            lines.append(
                _Line("one_time", name, Decimal(1), self._local_price(sub, cents), None, None)
            )
        if not first and rng.random() < 0.06:
            removed = max(1, sub.seats // rng.randint(4, 10))
            credit = -(sub.plan.price * removed * rng.randint(20, 80) // 100)
            lines.append(
                _Line(
                    "proration",
                    f"Unused time on {removed} removed seats",
                    Decimal(removed),
                    credit,
                    issued - timedelta(days=rng.randint(5, 25)),
                    issued,
                )
            )
        return self._draft(sub, issued, lines)

    def _usage_invoice(self, sub: _Sub, issued: datetime, period_start: datetime) -> _Invoice:
        rng = self.rng
        issued = issued + timedelta(minutes=rng.randint(30, 180))
        lines = []
        for description, unit_cents in rng.sample(_METERS, rng.randint(1, 3)):
            qty = Decimal(rng.randint(10, 400) * sub.seats // 10 + 1)
            amount = self._local_price(sub, int(qty * unit_cents))
            lines.append(_Line("usage", description, qty, amount, period_start, issued))
        return self._draft(sub, issued, lines)

    def _one_time_invoice(self, sub: _Sub, issued: datetime, period_end: datetime) -> _Invoice:
        name, cents = self.rng.choice(_ONE_TIME)
        at = self._between(issued + timedelta(days=1), period_end - timedelta(hours=1))
        line = _Line("one_time", name, Decimal(1), self._local_price(sub, cents), None, None)
        return self._draft(sub, at, [line])

    def _local_price(self, sub: _Sub, usd_cents: int) -> int:
        """Scale a USD price to the subscription's currency, using the tier table's ratio."""
        ratio = _PRICES[sub.plan.currency][0] / _PRICES["USD"][0]
        return max(1, round(usd_cents * ratio))

    def _payments(self, invoices: list[_Invoice]) -> None:
        rng = self.rng
        org_numbers: dict[uuid.UUID, int] = {}
        for inv in invoices:
            sub, org = inv.sub, inv.sub.org
            number = org_numbers.get(org.id, 0) + 1
            org_numbers[org.id] = number
            due = inv.issued_at + timedelta(days=org.net_days)
            void = rng.random() < 0.015
            first = inv.issued_at + timedelta(minutes=rng.randint(1, 45))
            failed = 0
            last_at = first
            for n, days in enumerate(_RETRY_AFTER_DAYS, start=1):
                at = first + timedelta(days=days, minutes=rng.randint(0, 120) if n > 1 else 0)
                if at >= self.anchor or (void and (n > 1 or rng.random() < 0.6)):
                    break
                last_at = at
                attempt_id = self._next("attempt")
                if self.anchor - at < timedelta(minutes=15):  # still in flight
                    self._attempt(attempt_id, inv.id, n, "pending", at, None, None)
                    break
                ended = at + timedelta(seconds=rng.randint(1, 25))
                p_success = min(0.98, (0.6 if n == 1 else 0.55) * org.reliability)
                if not void and rng.random() < p_success:
                    self._attempt(attempt_id, inv.id, n, "succeeded", at, ended, None)
                    inv.status, inv.paid_at, inv.paid_attempt_id = "paid", ended, attempt_id
                    break
                code, message, _ = rng.choices(_FAILURES, [f[2] for f in _FAILURES])[0]
                summary = json.dumps({"code": code, "message": message}, sort_keys=True)
                self._attempt(attempt_id, inv.id, n, "failed", at, ended, summary)
                failed += 1
            if void:
                inv.status = "void"
            elif (
                inv.status == "open"
                and failed == len(_RETRY_AFTER_DAYS)
                and last_at + timedelta(days=30) < self.anchor
                and rng.random() < 0.8
            ):
                inv.status = "uncollectible"
            self.tables["invoice"].append(
                (
                    inv.id, org.id, sub.id, f"INV-{number:06d}", inv.amount, org.currency,
                    inv.status, inv.issued_at, due, inv.paid_at,
                )
            )  # fmt: skip
            for line in inv.lines:
                self.tables["invoice_line_item"].append(
                    (
                        self._next("line"), inv.id, line.kind, line.description, line.quantity,
                        line.amount, line.period_start, line.period_end,
                    )
                )  # fmt: skip

    def _attempt(
        self,
        attempt_id: int,
        invoice_id: int,
        number: int,
        status: str,
        at: datetime,
        ended: datetime | None,
        summary: str | None,
    ) -> None:
        self.tables["payment_attempt"].append(
            (attempt_id, invoice_id, number, status, at, ended, summary)
        )

    def _adjustments(self, invoices: list[_Invoice]) -> None:
        rng = self.rng
        for inv in invoices:
            currency = inv.sub.org.currency
            if inv.status != "void" and rng.random() < 0.02:
                at = inv.issued_at + timedelta(hours=rng.randint(2, 20 * 24))
                if at < self.anchor:
                    amount = max(1, inv.amount * rng.randint(5, 50) // 100)
                    self.tables["credit_note"].append(
                        (self._next("credit"), inv.id, amount, currency,
                         rng.choice(_CREDIT_REASONS), at)
                    )  # fmt: skip
            if inv.status != "paid" or inv.paid_at is None:
                continue
            roll = rng.random()
            if roll < 0.015:
                at = inv.paid_at + timedelta(hours=rng.randint(1, 30 * 24))
                if at >= self.anchor:
                    continue
                full = rng.random() < 0.5
                amount = inv.amount if full else max(1, inv.amount * rng.randint(10, 90) // 100)
                if self.anchor - at < timedelta(days=2) and rng.random() < 0.3:
                    status = "pending"
                else:
                    status = "failed" if rng.random() < 0.06 else "succeeded"
                self.tables["refund"].append(
                    (self._next("refund"), inv.id, inv.paid_attempt_id, amount, currency, status,
                     rng.choice(_REFUND_REASONS), at)
                )  # fmt: skip
            elif roll < 0.019:
                opened = inv.paid_at + timedelta(days=rng.randint(5, 60), hours=rng.randint(0, 23))
                if opened >= self.anchor:
                    continue
                closed: datetime | None = opened + timedelta(days=rng.randint(20, 75))
                if closed is not None and closed >= self.anchor:
                    closed, status = None, "open"
                else:
                    status = "won" if rng.random() < 0.55 else "lost"
                self.tables["dispute"].append(
                    (self._next("dispute"), inv.id, inv.paid_attempt_id, inv.amount, currency,
                     status, rng.choice(_DISPUTE_REASONS), opened, closed)
                )  # fmt: skip

    def _finish_subscriptions(self, subs: list[_Sub]) -> None:
        for sub in subs:
            overdue = any(
                inv.status == "open"
                and inv.issued_at + timedelta(days=sub.org.net_days) < self.anchor
                for inv in sub.invoices
            )
            if sub.canceled_at is not None:
                status = "canceled"
            elif sub.billing_start > self.anchor:
                status = "trialing"
            elif overdue:
                status = "past_due"
            else:
                status = "active"
            self.tables["subscription"].append(
                (sub.id, sub.org.id, sub.plan.id, status, sub.interval, sub.seats,
                 sub.started_at, sub.canceled_at)
            )  # fmt: skip
            first = sub.org.created_at
            if first is None or sub.started_at < first:
                sub.org.created_at = sub.started_at
        if self.legacy is not None:
            self.facts["retired_plan"] = {
                "plan_id": str(self.legacy.id),
                "name": self.legacy.name,
                "subscriptions": sum(1 for sub in subs if sub.plan is self.legacy),
            }

    def _finish_organizations(self, orgs: list[_Org]) -> None:
        for org in orgs:
            first = org.created_at or self.window_start
            created = first - timedelta(days=self.rng.randint(10, 200))
            self.tables["organization"].append(
                (org.id, org.name, org.zone.key, org.currency, created)
            )

    def _fx_rates(self) -> None:
        day = self.window_start.date() - timedelta(days=7)
        rates = dict(_FX_START)
        while day <= self.anchor.date():
            for currency, rate in rates.items():
                rates[currency] = rate * (1 + self.rng.gauss(0, 0.003))
                value = Decimal(str(round(rates[currency], 8)))
                self.tables["fx_rate"].append((currency, day, value))
            day += timedelta(days=1)

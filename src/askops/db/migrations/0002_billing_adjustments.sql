-- Line items, adjustments and exchange rates (doc section 26, hard cases 1, 2, 3 and 6).

-- One invoice has many lines: summing invoice.amount_cents after joining to lines
-- counts each invoice once per line (hard case 2, fan-out).
CREATE TABLE ops_data.invoice_line_item (
  id bigint PRIMARY KEY,
  invoice_id bigint NOT NULL REFERENCES ops_data.invoice(id),
  kind text NOT NULL CHECK (kind IN ('subscription', 'usage', 'proration', 'one_time')),
  description text NOT NULL,
  quantity numeric(12, 2) NOT NULL DEFAULT 1,
  amount_cents bigint NOT NULL,            -- negative for a proration credit
  period_start timestamptz,
  period_end timestamptz
);

-- Reduces what is owed on an invoice; no money moves.
CREATE TABLE ops_data.credit_note (
  id bigint PRIMARY KEY,
  invoice_id bigint NOT NULL REFERENCES ops_data.invoice(id),
  amount_cents bigint NOT NULL CHECK (amount_cents > 0),
  currency text NOT NULL DEFAULT 'USD',
  reason text,
  issued_at timestamptz NOT NULL
);

-- Money returned after a payment: a paid invoice can be refunded later (hard case 6).
CREATE TABLE ops_data.refund (
  id bigint PRIMARY KEY,
  invoice_id bigint NOT NULL REFERENCES ops_data.invoice(id),
  payment_attempt_id bigint REFERENCES ops_data.payment_attempt(id),
  amount_cents bigint NOT NULL CHECK (amount_cents > 0),
  currency text NOT NULL DEFAULT 'USD',
  status text NOT NULL CHECK (status IN ('pending', 'succeeded', 'failed')),
  reason text,
  created_at timestamptz NOT NULL
);

-- A chargeback the customer opened with their bank; money is lost only if the dispute is lost.
CREATE TABLE ops_data.dispute (
  id bigint PRIMARY KEY,
  invoice_id bigint NOT NULL REFERENCES ops_data.invoice(id),
  payment_attempt_id bigint REFERENCES ops_data.payment_attempt(id),
  amount_cents bigint NOT NULL CHECK (amount_cents > 0),
  currency text NOT NULL DEFAULT 'USD',
  status text NOT NULL CHECK (status IN ('open', 'won', 'lost')),
  reason text,
  opened_at timestamptz NOT NULL,
  closed_at timestamptz
);

-- Value of one unit of `currency` in USD on `day` (hard case 3).
CREATE TABLE ops_data.fx_rate (
  currency text NOT NULL,
  day date NOT NULL,
  rate_to_usd numeric(18, 8) NOT NULL CHECK (rate_to_usd > 0),
  PRIMARY KEY (currency, day)
);

CREATE INDEX ON ops_data.invoice_line_item (invoice_id);
CREATE INDEX ON ops_data.credit_note (invoice_id);
CREATE INDEX ON ops_data.refund (invoice_id);
CREATE INDEX ON ops_data.dispute (invoice_id);

-- Converts an amount using the latest rate on or before `on_day`.
-- USD is the base currency, so its rate is always 1 and needs no rows.
-- Returns NULL when a rate is missing, so a gap shows up instead of a silent wrong sum.
CREATE FUNCTION ops_data.fx_convert(amount bigint, from_currency text, to_currency text, on_day date)
RETURNS numeric
LANGUAGE sql STABLE
AS $$
  SELECT CASE
    WHEN from_currency = to_currency THEN amount::numeric
    ELSE amount
         * (CASE WHEN from_currency = 'USD' THEN 1 ELSE
              (SELECT r.rate_to_usd FROM ops_data.fx_rate r
               WHERE r.currency = from_currency AND r.day <= on_day
               ORDER BY r.day DESC LIMIT 1) END)
         / (CASE WHEN to_currency = 'USD' THEN 1 ELSE
              (SELECT r.rate_to_usd FROM ops_data.fx_rate r
               WHERE r.currency = to_currency AND r.day <= on_day
               ORDER BY r.day DESC LIMIT 1) END)
  END
$$;

-- Core tables of the made-up subscription-billing product (doc section 10).
-- Invented for this project; nothing here comes from a real company.
-- Additions from section 26: organization.reporting_currency, subscription.billing_interval.

CREATE SCHEMA ops_data;
CREATE SCHEMA askops;

CREATE TABLE ops_data.organization (
  id uuid PRIMARY KEY,
  name text NOT NULL,                      -- similar names on purpose ("Orchid Labs", "Orchid Labs EU")
  timezone text NOT NULL DEFAULT 'UTC',    -- IANA name; "last night" depends on it
  reporting_currency text NOT NULL DEFAULT 'USD',
  created_at timestamptz NOT NULL
);

CREATE TABLE ops_data.plan (
  id uuid PRIMARY KEY,
  name text NOT NULL,                      -- renamed part-way through on purpose
  monthly_price_cents int NOT NULL,
  currency text NOT NULL DEFAULT 'USD',
  retired boolean NOT NULL DEFAULT false
);

CREATE TABLE ops_data.subscription (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES ops_data.organization(id),
  plan_id uuid NOT NULL REFERENCES ops_data.plan(id),
  status text NOT NULL CHECK (status IN ('trialing', 'active', 'past_due', 'canceled')),
  billing_interval text NOT NULL DEFAULT 'month' CHECK (billing_interval IN ('month', 'year')),
  seats int NOT NULL,
  started_at timestamptz NOT NULL,
  canceled_at timestamptz
);

CREATE TABLE ops_data.invoice (
  id bigint PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES ops_data.organization(id),
  subscription_id uuid NOT NULL REFERENCES ops_data.subscription(id),
  number text NOT NULL,                    -- repeats across organisations on purpose
  amount_cents bigint NOT NULL,            -- equals the sum of its line items
  currency text NOT NULL DEFAULT 'USD',
  status text NOT NULL CHECK (status IN ('open', 'paid', 'void', 'uncollectible')),
  issued_at timestamptz NOT NULL,
  due_at timestamptz NOT NULL,
  paid_at timestamptz
);

CREATE TABLE ops_data.payment_attempt (
  id bigint PRIMARY KEY,
  invoice_id bigint NOT NULL REFERENCES ops_data.invoice(id),
  attempt_number int NOT NULL,
  status text NOT NULL CHECK (status IN ('succeeded', 'failed', 'pending')),
  created_at timestamptz NOT NULL,
  ended_at timestamptz,
  failure_summary jsonb,                   -- {"code": ..., "message": ...}; nested, missing or very long on purpose
  UNIQUE (invoice_id, attempt_number)
);

CREATE INDEX ON ops_data.subscription (organization_id);
CREATE INDEX ON ops_data.invoice (organization_id, issued_at);
CREATE INDEX ON ops_data.invoice (subscription_id);
CREATE INDEX ON ops_data.payment_attempt (invoice_id);

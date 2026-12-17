-- The only objects the model may query (doc sections 10 and 26).
-- Every view carries organization_id, so the scope rewrite (F13) can filter each one.
-- Grants to the read-only role are added in F04.

-- One row per invoice, with its payment-attempt summary.
CREATE VIEW ops_data.v_invoices AS
SELECT i.id AS invoice_id, o.id AS organization_id, o.name AS organization,
       s.id AS subscription_id, p.name AS plan_name, i.number AS invoice_number,
       i.amount_cents, i.currency, i.status AS invoice_status,
       i.issued_at, i.due_at, i.paid_at,
       COALESCE(a.attempt_count, 0) AS attempt_count,
       a.last_failure_message
FROM ops_data.invoice i
JOIN ops_data.organization o ON o.id = i.organization_id
JOIN ops_data.subscription s ON s.id = i.subscription_id
JOIN ops_data.plan p ON p.id = s.plan_id
LEFT JOIN LATERAL (
  SELECT count(*) AS attempt_count,
         (array_agg(pa.failure_summary ->> 'message' ORDER BY pa.attempt_number DESC)
            FILTER (WHERE pa.status = 'failed'))[1] AS last_failure_message
  FROM ops_data.payment_attempt pa
  WHERE pa.invoice_id = i.id
) a ON true;

-- One row per subscription. "Overdue" is relative to now(), so the data generator
-- must place dates relative to the day it runs.
CREATE VIEW ops_data.v_subscription_health AS
SELECT s.id AS subscription_id, s.organization_id, o.name AS organization,
       p.name AS plan_name, s.status AS subscription_status, s.billing_interval, s.seats,
       s.started_at, s.canceled_at,
       max(v.paid_at) AS last_paid_at,
       count(v.invoice_id) FILTER (WHERE v.invoice_status IN ('open', 'uncollectible')
                                   AND v.due_at < now()) AS overdue_invoices,
       COALESCE(sum(v.amount_cents) FILTER (WHERE v.invoice_status IN ('open', 'uncollectible')
                                            AND v.due_at < now()), 0) AS overdue_amount_cents
FROM ops_data.subscription s
JOIN ops_data.organization o ON o.id = s.organization_id
JOIN ops_data.plan p ON p.id = s.plan_id
LEFT JOIN ops_data.v_invoices v ON v.subscription_id = s.id
GROUP BY s.id, s.organization_id, o.name, p.name, s.status, s.billing_interval, s.seats,
         s.started_at, s.canceled_at;

-- One row per payment attempt.
CREATE VIEW ops_data.v_payment_attempts AS
SELECT pa.id AS attempt_id, pa.invoice_id, i.organization_id, pa.attempt_number,
       pa.status AS attempt_status,
       pa.failure_summary ->> 'code' AS failure_code,
       pa.failure_summary ->> 'message' AS failure_message,
       pa.created_at, pa.ended_at
FROM ops_data.payment_attempt pa
JOIN ops_data.invoice i ON i.id = pa.invoice_id;

-- One row per invoice line. Grain is the line, not the invoice: summing
-- invoice amounts here would count each invoice once per line.
CREATE VIEW ops_data.v_invoice_lines AS
SELECT li.id AS line_id, li.invoice_id, i.organization_id, i.number AS invoice_number,
       li.kind AS line_kind, li.description, li.quantity, li.amount_cents, i.currency,
       li.period_start, li.period_end
FROM ops_data.invoice_line_item li
JOIN ops_data.invoice i ON i.id = li.invoice_id;

-- Credit notes, refunds and disputes in one list, one row per adjustment.
-- adjustment_id is only unique together with adjustment_kind.
CREATE VIEW ops_data.v_adjustments AS
SELECT 'credit_note'::text AS adjustment_kind, cn.id AS adjustment_id, cn.invoice_id,
       i.organization_id, cn.amount_cents, cn.currency, 'issued'::text AS adjustment_status,
       cn.reason, cn.issued_at AS occurred_at
FROM ops_data.credit_note cn
JOIN ops_data.invoice i ON i.id = cn.invoice_id
UNION ALL
SELECT 'refund', r.id, r.invoice_id, i.organization_id, r.amount_cents, r.currency,
       r.status, r.reason, r.created_at
FROM ops_data.refund r
JOIN ops_data.invoice i ON i.id = r.invoice_id
UNION ALL
SELECT 'dispute', d.id, d.invoice_id, i.organization_id, d.amount_cents, d.currency,
       d.status, d.reason, COALESCE(d.closed_at, d.opened_at)
FROM ops_data.dispute d
JOIN ops_data.invoice i ON i.id = d.invoice_id;

-- The certified revenue metric (hard case 1): one row per organisation and month,
-- months in the organisation's own time zone, amounts in its reporting currency.
--   billed          invoices issued in the month, void excluded
--   credited        credit notes issued in the month
--   collected       invoices paid in the month
--   refunded        succeeded refunds plus lost disputes in the month
--   net_collected   collected minus refunded
-- unconverted_events counts amounts that had no exchange rate and were left out.
CREATE VIEW ops_data.v_revenue_monthly AS
WITH events AS (
  SELECT i.organization_id, 'billed'::text AS kind, i.issued_at AS at, i.amount_cents, i.currency
  FROM ops_data.invoice i WHERE i.status <> 'void'
  UNION ALL
  SELECT i.organization_id, 'collected', i.paid_at, i.amount_cents, i.currency
  FROM ops_data.invoice i WHERE i.status = 'paid' AND i.paid_at IS NOT NULL
  UNION ALL
  SELECT i.organization_id, 'credited', cn.issued_at, cn.amount_cents, cn.currency
  FROM ops_data.credit_note cn JOIN ops_data.invoice i ON i.id = cn.invoice_id
  UNION ALL
  SELECT i.organization_id, 'refunded', r.created_at, r.amount_cents, r.currency
  FROM ops_data.refund r JOIN ops_data.invoice i ON i.id = r.invoice_id
  WHERE r.status = 'succeeded'
  UNION ALL
  SELECT i.organization_id, 'refunded', d.closed_at, d.amount_cents, d.currency
  FROM ops_data.dispute d JOIN ops_data.invoice i ON i.id = d.invoice_id
  WHERE d.status = 'lost' AND d.closed_at IS NOT NULL
),
local_events AS (
  SELECT e.organization_id, o.name AS organization, o.reporting_currency, e.kind,
         (e.at AT TIME ZONE o.timezone)::date AS local_day,
         ops_data.fx_convert(e.amount_cents, e.currency, o.reporting_currency,
                             (e.at AT TIME ZONE o.timezone)::date) AS amount
  FROM events e
  JOIN ops_data.organization o ON o.id = e.organization_id
)
SELECT organization_id, organization,
       date_trunc('month', local_day)::date AS month,
       reporting_currency,
       round(COALESCE(sum(amount) FILTER (WHERE kind = 'billed'), 0))::bigint AS billed_cents,
       round(COALESCE(sum(amount) FILTER (WHERE kind = 'credited'), 0))::bigint AS credited_cents,
       round(COALESCE(sum(amount) FILTER (WHERE kind = 'collected'), 0))::bigint AS collected_cents,
       round(COALESCE(sum(amount) FILTER (WHERE kind = 'refunded'), 0))::bigint AS refunded_cents,
       round(COALESCE(sum(amount) FILTER (WHERE kind = 'collected'), 0)
             - COALESCE(sum(amount) FILTER (WHERE kind = 'refunded'), 0))::bigint
         AS net_collected_cents,
       count(*) FILTER (WHERE amount IS NULL) AS unconverted_events
FROM local_events
GROUP BY organization_id, organization, date_trunc('month', local_day), reporting_currency;

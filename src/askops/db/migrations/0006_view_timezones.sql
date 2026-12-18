-- Add each organisation's time zone to the time-sensitive views (task F05), so questions
-- like "last night" or "last month" can be answered in the organisation's local time.
-- CREATE OR REPLACE VIEW may only append columns; grants are kept.

CREATE OR REPLACE VIEW ops_data.v_invoices AS
SELECT i.id AS invoice_id, o.id AS organization_id, o.name AS organization,
       s.id AS subscription_id, p.name AS plan_name, i.number AS invoice_number,
       i.amount_cents, i.currency, i.status AS invoice_status,
       i.issued_at, i.due_at, i.paid_at,
       COALESCE(a.attempt_count, 0) AS attempt_count,
       a.last_failure_message,
       o.timezone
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

CREATE OR REPLACE VIEW ops_data.v_payment_attempts AS
SELECT pa.id AS attempt_id, pa.invoice_id, i.organization_id, pa.attempt_number,
       pa.status AS attempt_status,
       pa.failure_summary ->> 'code' AS failure_code,
       pa.failure_summary ->> 'message' AS failure_message,
       pa.created_at, pa.ended_at,
       o.timezone
FROM ops_data.payment_attempt pa
JOIN ops_data.invoice i ON i.id = pa.invoice_id
JOIN ops_data.organization o ON o.id = i.organization_id;

CREATE OR REPLACE VIEW ops_data.v_adjustments AS
SELECT 'credit_note'::text AS adjustment_kind, cn.id AS adjustment_id, cn.invoice_id,
       i.organization_id, cn.amount_cents, cn.currency, 'issued'::text AS adjustment_status,
       cn.reason, cn.issued_at AS occurred_at, o.timezone
FROM ops_data.credit_note cn
JOIN ops_data.invoice i ON i.id = cn.invoice_id
JOIN ops_data.organization o ON o.id = i.organization_id
UNION ALL
SELECT 'refund', r.id, r.invoice_id, i.organization_id, r.amount_cents, r.currency,
       r.status, r.reason, r.created_at, o.timezone
FROM ops_data.refund r
JOIN ops_data.invoice i ON i.id = r.invoice_id
JOIN ops_data.organization o ON o.id = i.organization_id
UNION ALL
SELECT 'dispute', d.id, d.invoice_id, i.organization_id, d.amount_cents, d.currency,
       d.status, d.reason, COALESCE(d.closed_at, d.opened_at), o.timezone
FROM ops_data.dispute d
JOIN ops_data.invoice i ON i.id = d.invoice_id
JOIN ops_data.organization o ON o.id = i.organization_id;

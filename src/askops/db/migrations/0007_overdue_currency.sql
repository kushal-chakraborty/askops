-- Overdue amounts come in each organisation's own currency, so ranking organisations by
-- raw cents compares rupees with dollars. Add the currency and a USD-converted amount to
-- v_subscription_health (found while writing the mini eval, 2026-12-19).

-- fx_convert reads ops_data.fx_rate, which the read-only role may not read. As SECURITY
-- DEFINER it reads the rates with its owner's rights; callers still see only the result.
ALTER FUNCTION ops_data.fx_convert(bigint, text, text, date)
  SECURITY DEFINER SET search_path = pg_catalog, pg_temp;
REVOKE EXECUTE ON FUNCTION ops_data.fx_convert(bigint, text, text, date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ops_data.fx_convert(bigint, text, text, date) TO askops_readonly;

CREATE OR REPLACE VIEW ops_data.v_subscription_health AS
SELECT s.id AS subscription_id, s.organization_id, o.name AS organization,
       p.name AS plan_name, s.status AS subscription_status, s.billing_interval, s.seats,
       s.started_at, s.canceled_at,
       max(v.paid_at) AS last_paid_at,
       count(v.invoice_id) FILTER (WHERE v.invoice_status IN ('open', 'uncollectible')
                                   AND v.due_at < now()) AS overdue_invoices,
       COALESCE(sum(v.amount_cents) FILTER (WHERE v.invoice_status IN ('open', 'uncollectible')
                                            AND v.due_at < now()), 0) AS overdue_amount_cents,
       p.currency,
       round(COALESCE(sum(ops_data.fx_convert(v.amount_cents, v.currency, 'USD', current_date))
                        FILTER (WHERE v.invoice_status IN ('open', 'uncollectible')
                                AND v.due_at < now()), 0))::bigint AS overdue_amount_usd_cents
FROM ops_data.subscription s
JOIN ops_data.organization o ON o.id = s.organization_id
JOIN ops_data.plan p ON p.id = s.plan_id
LEFT JOIN ops_data.v_invoices v ON v.subscription_id = s.id
GROUP BY s.id, s.organization_id, o.name, p.name, s.status, s.billing_interval, s.seats,
         s.started_at, s.canceled_at, p.currency;

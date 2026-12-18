-- The model's queries run as a member of askops_readonly (task F04), which may read the six
-- views and nothing else. The role is created by askops.db.setup, because creating roles
-- needs an admin; this file only grants.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'askops_readonly') THEN
    RAISE EXCEPTION 'role askops_readonly is missing: run python -m askops.db.setup first';
  END IF;
END
$$;

REVOKE ALL ON SCHEMA ops_data FROM PUBLIC;
REVOKE ALL ON SCHEMA askops FROM PUBLIC;
GRANT USAGE ON SCHEMA ops_data TO askops_readonly;

GRANT SELECT ON
  ops_data.v_invoices,
  ops_data.v_subscription_health,
  ops_data.v_payment_attempts,
  ops_data.v_invoice_lines,
  ops_data.v_adjustments,
  ops_data.v_revenue_monthly
TO askops_readonly;

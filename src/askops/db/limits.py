"""Limits for queries the model writes (task F04). One place, so every layer agrees.

The database enforces the timeout and read-only mode on the reader role. It cannot cap rows,
so ROW_CAP is applied by safe execution (F08, fetch at most this many) and by the scope
rewrite (F13, adds LIMIT).
"""

READONLY_GROUP = "askops_readonly"  # NOLOGIN role that holds the grants on the six views
STATEMENT_TIMEOUT = "5s"
IDLE_IN_TRANSACTION_TIMEOUT = "30s"
ROW_CAP = 200

MODEL_VIEWS = (
    "v_invoices",
    "v_subscription_health",
    "v_payment_attempts",
    "v_invoice_lines",
    "v_adjustments",
    "v_revenue_monthly",
)

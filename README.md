# AskOps

**All data in this project is synthetic.** The tables describe a made-up subscription-billing product; nothing comes from a real company.

AskOps answers plain-English questions about billing ("which payments failed for Orchid Labs this week?") by writing a read-only SQL query, checking it in code, running it, and showing the answer with the SQL and the rows behind it.

Status: stage 1 in progress. Accuracy numbers will appear here once they are measured, together with what still fails.

## Develop

Needs [uv](https://docs.astral.sh/uv/).

```sh
uv sync                    # create .venv and install pinned dependencies
uv run ruff check .        # lint
uv run ruff format .       # format
uv run mypy                # type check
uv run pytest              # tests
```

CI runs the same checks on every push and pull request, with a Postgres 16 service for the database tests.

## Database

Needs PostgreSQL 16. Copy `.env.example` to `.env` and fill in the URLs, then:

```sh
uv run python -m askops.db.setup     # create the askops role and database (once)
uv run python -m askops.db.migrate   # apply new files in src/askops/db/migrations
```

Migrations are numbered SQL files, each applied once and recorded with a checksum in
`public.schema_migration`. An applied file is never edited; a change goes in a new file.

The model only ever queries six views in `ops_data`: `v_invoices`, `v_subscription_health`,
`v_payment_attempts`, `v_invoice_lines`, `v_adjustments` and `v_revenue_monthly`. Every view
carries `organization_id`, so each query can be limited to the asker's organisation.

Database tests create and drop a throwaway database through `ASKOPS_TEST_ADMIN_URL`; without it
they are skipped locally, and CI fails if they cannot run.

## Licence

MIT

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

### Synthetic data

```sh
uv run python -m askops.datagen            # 12 months up to this hour; replaces ops_data
uv run python -m askops.datagen --small    # 4 organisations, for a quick look
uv run python -m askops.datagen --dry-run  # generate and print counts only
```

The generator is seeded (`--seed`, default 42): the same seed and the same `--anchor` time
give exactly the same rows, and the run prints a digest of them. Dates are placed relative to
the anchor, so "overdue" and "last 24 hours" mean something whenever the data is loaded. The
default size is 40 organisations, 3,000 subscriptions, about 57,000 invoices and 96,000
payment attempts, loaded with `COPY` in one transaction in about 10 seconds.

The data is messy on purpose, and each run writes `data/facts.json`, which records where every
planted case is, so tests and evals know the right answer without guessing:

- refunds, credit notes and lost disputes, so billed, collected and net collected differ
- invoices with several lines, so a careless join counts money twice
- invoices just before a local midnight at month end, which fall in the other month in UTC
- payments that fail and are retried, then succeed
- look-alike organisations ("Orchid Labs" and "Orchid Labs EU") and invoice numbers that repeat
  across organisations
- 8 failure messages containing instructions aimed at the model (synthetic attack text for the
  injection tests)
- attempts stuck in pending, "paid" invoices with a zero amount, a renamed plan, a retired plan
  still in use, and failure messages that are nested, missing, very long or stack traces

The model's queries run as `askops_reader` (`READER_DATABASE_URL`), a member of the
`askops_readonly` group, which may read only those six views. Its sessions are read-only by
default and stop any statement after 5 seconds; answers are capped at 200 rows
(`askops.db.limits`).

What each view and column means is written down in `src/askops/knowledge/cards.toml`, and
what business words mean ("failed payment", "net revenue", "last month") in `glossary.toml`.
A test fails if a card and its view disagree. `uv run python -m askops.knowledge` copies both
into the database for search.

Database tests create and drop a throwaway database through `ASKOPS_TEST_ADMIN_URL`; without it
they are skipped locally, and CI fails if they cannot run.

## Licence

MIT

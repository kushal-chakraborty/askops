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

CI runs the same checks on every push and pull request.

## Licence

MIT

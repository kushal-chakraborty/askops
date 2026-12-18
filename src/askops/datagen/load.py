"""Replace the ops_data tables with a generated dataset, in one transaction."""

from __future__ import annotations

import psycopg
from psycopg import sql

from askops.datagen.generate import TABLES, Dataset


def _table(name: str) -> sql.Composable:
    return sql.Identifier("ops_data", name)


def load(database_url: str, dataset: Dataset) -> dict[str, int]:
    """Empty every ops_data table and bulk-load the dataset with COPY.

    Runs in a single transaction, so a failed load leaves the previous data in place.
    Returns the row count of each table.
    """
    children = [name for name in TABLES if name != "organization"]
    with psycopg.connect(database_url) as conn:
        with conn.transaction():
            # TRUNCATE is fast but refuses tables referenced from outside the list.
            # organization is also referenced by askops.user_organization, so it is
            # emptied with DELETE (40 rows), which fails clearly if users still link to it.
            conn.execute(
                sql.SQL("TRUNCATE {}").format(sql.SQL(", ").join(_table(n) for n in children))
            )
            conn.execute(sql.SQL("DELETE FROM {}").format(_table("organization")))
            with conn.cursor() as cur:
                for name, columns in TABLES.items():
                    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
                        _table(name), sql.SQL(", ").join(sql.Identifier(c) for c in columns)
                    )
                    with cur.copy(statement) as copy:
                        for row in dataset.tables[name]:
                            copy.write_row(row)
        # Fresh statistics, so the planner sees the new volumes straight away.
        conn.execute("ANALYZE")
    return dataset.counts()

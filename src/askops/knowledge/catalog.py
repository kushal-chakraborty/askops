"""Schema cards and glossary (task F05): load them, render them for a prompt, seed them.

The TOML files next to this module are the source of truth. The database copies in
askops.schema_card and askops.glossary exist for search in later stages.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

import psycopg


@dataclass(frozen=True)
class ViewCard:
    name: str
    grain: str
    description: str
    columns: tuple[tuple[str, str], ...]
    traps: tuple[str, ...]


@dataclass(frozen=True)
class Term:
    term: str
    definition: str
    sql_hint: str | None


def _read(name: str) -> dict[str, Any]:
    return tomllib.loads((files("askops.knowledge") / name).read_text(encoding="utf-8"))


def load_cards() -> tuple[ViewCard, ...]:
    return tuple(
        ViewCard(
            name=v["name"],
            grain=v["grain"],
            description=v["description"],
            columns=tuple(v["columns"].items()),
            traps=tuple(v.get("traps", ())),
        )
        for v in _read("cards.toml")["view"]
    )


def load_glossary() -> tuple[Term, ...]:
    return tuple(
        Term(t["term"], t["definition"], t.get("sql_hint")) for t in _read("glossary.toml")["term"]
    )


def render_cards(cards: tuple[ViewCard, ...] | None = None) -> str:
    """Compact text of every card, for the model's prompt."""
    out = []
    for c in cards or load_cards():
        out.append(f"ops_data.{c.name}: {c.grain}. {c.description}")
        out.extend(f"  {col}: {text}" for col, text in c.columns)
        out.extend(f"  ! {trap}" for trap in c.traps)
    return "\n".join(out)


def render_glossary(terms: tuple[Term, ...] | None = None) -> str:
    out = []
    for t in terms or load_glossary():
        hint = f" [SQL: {t.sql_hint}]" if t.sql_hint else ""
        out.append(f"- {t.term}: {t.definition}{hint}")
    return "\n".join(out)


def seed(database_url: str) -> tuple[int, int]:
    """Replace the database copies of cards and glossary. Returns (cards, terms) written."""
    cards, terms = load_cards(), load_glossary()
    rows: list[tuple[str, str | None, str]] = []
    for c in cards:
        rows.append((c.name, None, " ".join([c.grain + ".", c.description, *c.traps])))
        rows.extend((c.name, col, text) for col, text in c.columns)
    with psycopg.connect(database_url) as conn, conn.transaction():
        conn.execute("DELETE FROM askops.schema_card")
        conn.execute("DELETE FROM askops.glossary")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO askops.schema_card (object_name, column_name, description, tsv) "
                "VALUES (%s, %s, %s, to_tsvector('english', "
                "concat_ws(' ', %s::text, replace(coalesce(%s::text, ''), '_', ' '), %s::text)))",
                [(o, col, d, o, col, d) for o, col, d in rows],
            )
            cur.executemany(
                "INSERT INTO askops.glossary (term, definition, sql_hint) VALUES (%s, %s, %s)",
                [(t.term, t.definition, t.sql_hint) for t in terms],
            )
    return len(rows), len(terms)

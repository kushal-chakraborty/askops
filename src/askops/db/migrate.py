"""Apply the SQL files in ``migrations/`` in order, each exactly once.

Every applied file is recorded in ``public.schema_migration`` with a checksum.
A file that was applied and then edited is an error: changes go in a new file.

Run: ``uv run python -m askops.db.migrate`` (uses ``DATABASE_URL``).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from importlib import resources

import psycopg

_FILE_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")

# Any fixed number works; it only has to be the same for every runner.
_LOCK_ID = 7_301_001

_BOOKKEEPING = """
CREATE TABLE IF NOT EXISTS public.schema_migration (
  version text PRIMARY KEY,
  name text NOT NULL,
  checksum text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
)
"""


class MigrationError(Exception):
    """The migration files or the recorded history are not in a usable state."""


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def load_migrations() -> list[Migration]:
    """Read the packaged migration files, sorted by version."""
    folder = resources.files("askops.db") / "migrations"
    found: list[Migration] = []
    for entry in folder.iterdir():
        if not entry.name.endswith(".sql"):
            continue
        match = _FILE_NAME.match(entry.name)
        if match is None:
            raise MigrationError(f"bad migration file name: {entry.name}")
        # Normalise line endings so the checksum is the same on Windows and Linux.
        sql = entry.read_text(encoding="utf-8").replace("\r\n", "\n")
        found.append(Migration(version=match.group(1), name=entry.name, sql=sql))
    found.sort(key=lambda m: m.version)
    versions = [m.version for m in found]
    if len(set(versions)) != len(versions):
        raise MigrationError(f"duplicate migration versions: {versions}")
    return found


def migrate(database_url: str) -> list[str]:
    """Apply pending migrations. Returns the names of the files applied."""
    migrations = load_migrations()
    applied_now: list[str] = []
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(_BOOKKEEPING)
        rows = conn.execute("SELECT version, checksum FROM public.schema_migration").fetchall()
        recorded = {version: checksum for version, checksum in rows}

        known = {m.version for m in migrations}
        unknown = sorted(set(recorded) - known)
        if unknown:
            raise MigrationError(f"database has migrations this code does not know: {unknown}")

        for m in migrations:
            if m.version in recorded:
                if recorded[m.version] != m.checksum:
                    raise MigrationError(
                        f"{m.name} was changed after it was applied; add a new migration instead"
                    )
                continue
            # One transaction per file: it applies completely or not at all.
            # The lock makes a second runner wait, and the re-check below
            # stops it from applying the same file twice.
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_ID,))
                already = conn.execute(
                    "SELECT 1 FROM public.schema_migration WHERE version = %s", (m.version,)
                ).fetchone()
                if already:
                    continue
                conn.execute(m.sql.encode("utf-8"))
                conn.execute(
                    "INSERT INTO public.schema_migration (version, name, checksum)"
                    " VALUES (%s, %s, %s)",
                    (m.version, m.name, m.checksum),
                )
            applied_now.append(m.name)
    return applied_now


def main() -> None:
    from askops.settings import require_env

    applied = migrate(require_env("DATABASE_URL"))
    if applied:
        for name in applied:
            print(f"applied {name}")
    else:
        print("database is up to date")


if __name__ == "__main__":
    main()

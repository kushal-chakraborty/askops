"""Create the application's database and owner role. Safe to run more than once.

Connects with ``ADMIN_DATABASE_URL`` (a superuser on a local or CI server) and
creates the role and database named in ``DATABASE_URL``.

Run: ``uv run python -m askops.db.setup``
"""

from __future__ import annotations

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict


def create_database(admin_url: str, database_url: str) -> None:
    target = conninfo_to_dict(database_url)
    role = str(target.get("user") or "")
    password = str(target.get("password") or "")
    dbname = str(target.get("dbname") or "")
    if not (role and password and dbname):
        raise SystemExit("DATABASE_URL must name a user, a password and a database")

    with psycopg.connect(admin_url, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        if not exists:
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(password)
                )
            )
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone()
        if not exists:
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(dbname), sql.Identifier(role)
                )
            )


def main() -> None:
    from askops.settings import require_env

    create_database(require_env("ADMIN_DATABASE_URL"), require_env("DATABASE_URL"))
    print("database and role are ready")


if __name__ == "__main__":
    main()

"""Create the application's database and owner role. Safe to run more than once.

Connects with ``ADMIN_DATABASE_URL`` (a superuser on a local or CI server) and
creates the role and database named in ``DATABASE_URL``. If ``READER_DATABASE_URL`` is set,
it also creates the read-only role the model's queries run as (task F04).

Run: ``uv run python -m askops.db.setup``
"""

from __future__ import annotations

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from askops.db.limits import IDLE_IN_TRANSACTION_TIMEOUT, READONLY_GROUP, STATEMENT_TIMEOUT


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


def create_readonly_roles(admin_url: str, reader_url: str | None = None) -> None:
    """Create the NOLOGIN group that holds the view grants, and optionally a login member.

    The login role is read-only by default and has a statement timeout. These are role
    settings, so they apply to every session it opens, whatever the client does.
    """
    with psycopg.connect(admin_url, autocommit=True) as conn:
        group = sql.Identifier(READONLY_GROUP)
        if not conn.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (READONLY_GROUP,)
        ).fetchone():
            conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(group))
        if reader_url is None:
            return
        target = conninfo_to_dict(reader_url)
        name, password = str(target.get("user") or ""), str(target.get("password") or "")
        if not (name and password):
            raise SystemExit("READER_DATABASE_URL must name a user and a password")
        role = sql.Identifier(name)
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone():
            conn.execute(
                sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(password))
            )
        else:
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(password))
            )
        conn.execute(sql.SQL("GRANT {} TO {}").format(group, role))
        for setting, value in (
            ("default_transaction_read_only", "on"),
            ("statement_timeout", STATEMENT_TIMEOUT),
            ("idle_in_transaction_session_timeout", IDLE_IN_TRANSACTION_TIMEOUT),
        ):
            conn.execute(
                sql.SQL("ALTER ROLE {} SET {} = {}").format(
                    role, sql.Identifier(setting), sql.Literal(value)
                )
            )


def main() -> None:
    import os

    from askops.settings import require_env

    admin_url = require_env("ADMIN_DATABASE_URL")
    create_database(admin_url, require_env("DATABASE_URL"))
    create_readonly_roles(admin_url, os.environ.get("READER_DATABASE_URL", "").strip() or None)
    print("database and roles are ready")


if __name__ == "__main__":
    main()

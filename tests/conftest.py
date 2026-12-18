"""Shared fixtures. Database tests need ``ASKOPS_TEST_ADMIN_URL``, a superuser URL.

Locally they are skipped when it is not set. CI sets ``ASKOPS_REQUIRE_DB=1`` so a
missing database fails the run instead of skipping it quietly.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

import askops.settings  # noqa: F401  (loads a local .env, if there is one)
from askops.db.migrate import migrate
from askops.db.setup import create_readonly_roles

TEST_READER = ("askops_test_reader", "askops_test_reader")  # throwaway local/CI role


def _admin_url() -> str:
    url = os.environ.get("ASKOPS_TEST_ADMIN_URL", "").strip()
    if not url:
        if os.environ.get("ASKOPS_REQUIRE_DB") == "1":
            pytest.fail("ASKOPS_TEST_ADMIN_URL is not set but ASKOPS_REQUIRE_DB=1")
        pytest.skip("ASKOPS_TEST_ADMIN_URL is not set")
    return url


@pytest.fixture
def empty_db() -> Iterator[str]:
    """A brand-new empty database, dropped after the test."""
    admin_url = _admin_url()
    name = f"askops_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    params = conninfo_to_dict(admin_url)
    params["dbname"] = name
    try:
        yield make_conninfo(**params)  # type: ignore[arg-type]
    finally:
        with psycopg.connect(admin_url, autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )


@pytest.fixture
def migrated_db(empty_db: str) -> str:
    """A new database with every migration applied."""
    create_readonly_roles(_admin_url())  # roles are server-wide; the grants need the group
    migrate(empty_db)
    return empty_db


@pytest.fixture
def reader_url(migrated_db: str) -> str:
    """The migrated database, as the read-only role the model's queries use."""
    user, password = TEST_READER
    params = conninfo_to_dict(_admin_url())
    create_readonly_roles(
        _admin_url(),
        make_conninfo(**{**params, "user": user, "password": password}),  # type: ignore[arg-type]
    )
    params = conninfo_to_dict(migrated_db)
    params.update(user=user, password=password)
    return make_conninfo(**params)  # type: ignore[arg-type]

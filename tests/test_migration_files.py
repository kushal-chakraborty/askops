"""Checks on the migration files themselves; no database needed."""

from askops.db.migrate import load_migrations


def test_versions_are_numbered_without_gaps() -> None:
    versions = [m.version for m in load_migrations()]
    assert versions == [f"{n:04d}" for n in range(1, len(versions) + 1)]


def test_first_four_files_are_present() -> None:
    names = [m.name for m in load_migrations()][:4]
    assert names == [
        "0001_billing_core.sql",
        "0002_billing_adjustments.sql",
        "0003_views.sql",
        "0004_app_tables.sql",
    ]


def test_line_endings_are_normalised() -> None:
    # A Windows checkout and CI must compute the same checksums.
    assert all("\r" not in m.sql for m in load_migrations())


def test_stage_1_has_no_pgvector() -> None:
    sql = "\n".join(m.sql for m in load_migrations()).lower()
    assert "vector(" not in sql
    assert "create extension" not in sql

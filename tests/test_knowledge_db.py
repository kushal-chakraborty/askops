"""The cards match the real views, and seeding fills the search tables."""

import psycopg

from askops.knowledge.catalog import load_cards, load_glossary, seed


def test_cards_describe_exactly_the_view_columns(migrated_db: str) -> None:
    with psycopg.connect(migrated_db) as conn:
        for card in load_cards():
            rows = conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'ops_data' AND table_name = %s ORDER BY ordinal_position",
                (card.name,),
            ).fetchall()
            assert [r[0] for r in rows] == [col for col, _ in card.columns], card.name


def test_seed_is_repeatable_and_searchable(migrated_db: str) -> None:
    seed(migrated_db)
    counts = seed(migrated_db)
    with psycopg.connect(migrated_db) as conn:
        n_cards = conn.execute("SELECT count(*) FROM askops.schema_card").fetchone()
        n_terms = conn.execute("SELECT count(*) FROM askops.glossary").fetchone()
        assert (n_cards, n_terms) == ((counts[0],), (len(load_glossary()),))
        hits = conn.execute(
            "SELECT DISTINCT object_name FROM askops.schema_card "
            "WHERE tsv @@ plainto_tsquery('english', 'failure message')"
        ).fetchall()
        assert ("v_payment_attempts",) in hits

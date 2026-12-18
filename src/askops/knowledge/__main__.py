"""Seed the cards and glossary into the database: ``python -m askops.knowledge``."""

from askops.knowledge.catalog import seed
from askops.settings import require_env

if __name__ == "__main__":
    cards, terms = seed(require_env("DATABASE_URL"))
    print(f"seeded {cards} schema cards and {terms} glossary terms")

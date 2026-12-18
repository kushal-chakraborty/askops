"""Cards and glossary parse, cover the six views, and render for the prompt."""

from askops.db.limits import MODEL_VIEWS
from askops.knowledge.catalog import load_cards, load_glossary, render_cards, render_glossary


def test_one_card_per_model_view_in_order() -> None:
    assert tuple(c.name for c in load_cards()) == MODEL_VIEWS


def test_every_card_is_filled_in() -> None:
    for c in load_cards():
        assert c.grain.startswith("one row per") and c.description, c.name
        assert all(text.strip() for _, text in c.columns), c.name


def test_terms_are_unique_and_have_hints() -> None:
    terms = load_glossary()
    names = [t.term for t in terms]
    assert len(names) == len(set(names))
    assert all(t.definition and t.sql_hint for t in terms)


def test_ambiguous_terms_say_so() -> None:
    defs = {t.term: t.definition for t in load_glossary()}
    assert "Two meanings" in defs["failed payment"]
    assert "Ambiguous" in defs["revenue"]


def test_hints_only_name_model_views() -> None:
    for t in load_glossary():
        for word in (t.sql_hint or "").replace(",", " ").replace(".", " ").split():
            if word.startswith("v_"):
                assert word in MODEL_VIEWS, (t.term, word)


def test_rendered_prompt_text_is_compact() -> None:
    cards, glossary = render_cards(), render_glossary()
    assert all(f"ops_data.{v}:" in cards for v in MODEL_VIEWS)
    assert "failed payment" in glossary
    assert len(cards) + len(glossary) < 16_000  # about 4k tokens: fits in every prompt

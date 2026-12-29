"""Historic deterministic scenarios for payments, turn order and replay audit tests."""

from pathlib import Path
from unittest.mock import patch

from game import decks
from game.review_data import load_review


FIXTURES = Path(__file__).resolve().parent


def load_deck(alias):
    return decks.load_deck(FIXTURES / "decks" / f"{alias}.json")


def review_fixture(name):
    # Scope historic aliases to the replay verifier only. The same champion
    # can now appear in a substantially different tournament list.
    with patch("game.env.load_deck", load_deck):
        return load_review(FIXTURES / f"{name}.jsonl")

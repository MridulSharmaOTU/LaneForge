"""Construction and support checks for the supplied Origins catalog."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.card_catalog import CATALOG_PATH, Supertype, load_cards
from game.decks import CARDS, DECK_DIR, SUPPORTED, load_deck, validate_deck


class DeckTests(unittest.TestCase):
    def setUp(self):
        self.deck = load_deck()

    def test_catalog_accepts_optional_supertype_and_rejects_typos(self):
        self.assertEqual(CARDS[self.deck.champion].supertype, Supertype.CHAMPION)
        self.assertEqual(CARDS["Fury Rune"].supertype, Supertype.BASIC)
        entry = json.loads(CATALOG_PATH.read_text(encoding="utf-8-sig"))["cards"][0]
        entry.pop("supertype", None)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "cards.json"
            path.write_text(json.dumps({"cards": [entry]}))
            self.assertEqual(load_cards(path)[0].supertype, Supertype.NONE)
            entry["supertype"] = "Invalid"
            path.write_text(json.dumps({"cards": [entry]}))
            with self.assertRaisesRegex(ValueError, r"cards\[0\]"):
                load_cards(path)

    def test_all_lists_are_legal_and_in_the_supported_pool(self):
        for alias in ("darius", "kaisa", "leesin"):
            with self.subTest(deck=alias):
                deck = load_deck(alias)
                self.assertEqual(deck, load_deck(DECK_DIR / f"{alias}.json"))
                self.assertEqual(len(deck.main), 39)
                self.assertEqual(len(deck.runes), 12)
                self.assertEqual(len(set(deck.battlefields)), 3)
                names = {deck.legend, deck.champion, *deck.main, *deck.runes, *deck.battlefields}
                self.assertTrue(names <= SUPPORTED)
        self.assertTrue(SUPPORTED <= CARDS.keys())

    def test_champion_counts_in_minimum_and_copy_limit(self):
        deck = load_deck("kaisa")
        self.assertEqual(deck.main.count(deck.champion), 2)
        with self.assertRaisesRegex(ValueError, "copies"):
            validate_deck(replace(deck, main=deck.main + (deck.champion,)))
        with self.assertRaisesRegex(ValueError, "at least 40"):
            validate_deck(replace(deck, main=deck.main[:-1]))
        # CR 103.3 allows a list larger than 40.
        validate_deck(replace(deck, main=deck.main + ("Cleave",)))

    def test_identity_types_and_champion_tag(self):
        deck = self.deck
        for changes, reason in (
            ({"legend": "Shen, Kinkou"}, "Leader"),
            ({"champion": "Kai'Sa, Survivor"}, "legend's tag"),
            ({"champion": "Captain Farron"}, "champion unit"),
            ({"main": deck.main + ("Watchful Sentry",)}, "domain identity"),
            ({"main": deck.main + ("Fury Rune",)}, "Expected Unit"),
            ({"runes": ("Mind Rune",) * 12}, "domain identity"),
            ({"runes": ("Cleave",) * 12}, "Expected Rune"),
            ({"runes": deck.runes[:-1]}, "12 runes"),
            ({"battlefields": deck.battlefields[:-1]}, "three battlefields"),
            ({"battlefields": ("Void Gate",) * 3}, "different names"),
            ({"battlefields": ("Cleave",) + deck.battlefields[1:]}, "Expected Battlefield"),
        ):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError, reason):
                    validate_deck(replace(deck, **changes))

    def test_fail_closed_for_unknown_and_unimplemented_effects(self):
        for name, reason in (("Missing", "Unknown"), ("Disintegrate", "Unsupported")):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, reason):
                    validate_deck(replace(self.deck, main=self.deck.main + (name,)))

    def test_reject_bad_deck_files_before_expanding(self):
        data = json.loads((DECK_DIR / "darius.json").read_text())
        with TemporaryDirectory() as directory:
            path = Path(directory) / "deck.json"
            for value in (False, True, 0, -1, 2.5, "2", 4, 10**20):
                data["main"]["Cleave"] = value
                path.write_text(json.dumps(data))
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, "quantity"):
                    load_deck(path)
            path.write_text('{"main": {"Cleave": 3, "Cleave": 2}}')
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                load_deck(path)


if __name__ == "__main__":
    unittest.main()

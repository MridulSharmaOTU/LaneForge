"""Construction and support checks for the supplied Origins catalog."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.card_catalog import CATALOG_PATH, Supertype, load_cards
from game.decks import CARDS, DECK_ALIASES, DECK_DIR, SUPPORTED, load_deck, validate_deck
from game.engine import Duel


# Printed names from the six submissions. The two copies of Aspirant's
# Climb are independent fields, even when they are in play together.
LISTS = {
    "annie": ("Annie, Dark Child", "Annie, Stubborn", "The Arena's Greatest",
              {"Fury": 6, "Chaos": 6}),
    "kaisa": ("Kai'Sa, Daughter of the Void", "Kai'Sa, Survivor", "Reaver's Row",
              {"Fury": 6, "Mind": 6}),
    "masteryi": ("Master Yi, Wuju Bladesman", "Master Yi, Honed", "Aspirant's Climb",
                 {"Calm": 6, "Body": 6}),
    "missfortune": ("Miss Fortune, Bounty Hunter", "Miss Fortune, Captain", "Aspirant's Climb",
                    {"Body": 7, "Chaos": 5}),
    "sett": ("Sett, The Boss", "Sett, Kingpin", "Grove of the God-Willow",
             {"Body": 7, "Order": 5}),
    "yasuo": ("Yasuo, Unforgiven", "Yasuo, Remorseful", "Targon's Peak",
              {"Calm": 6, "Chaos": 6}),
}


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
        self.assertCountEqual(DECK_ALIASES, LISTS)
        self.assertCountEqual((file.stem for file in DECK_DIR.glob("*.json")), LISTS)
        for alias, (legend, champion, field, runes) in LISTS.items():
            with self.subTest(deck=alias):
                deck = load_deck(alias)
                self.assertEqual(deck, load_deck(DECK_DIR / f"{alias}.json"))
                self.assertTrue(deck.fixed)
                self.assertEqual((deck.legend, deck.champion, deck.battlefields[0]),
                                 (legend, champion, field))
                self.assertEqual(len(deck.main), 39)
                self.assertEqual(len(deck.runes), 12)
                self.assertCountEqual(deck.runes, [f"{r} Rune" for r, n in runes.items()
                                                   for _ in range(n)])
                self.assertEqual(len(set(deck.battlefields)), 3)
                names = {deck.legend, deck.champion, *deck.main, *deck.runes, deck.battlefields[0]}
                self.assertTrue(names <= SUPPORTED)
        self.assertTrue(SUPPORTED <= CARDS.keys())

    def test_fixed_opening_and_separate_shuffles_for_each_ordered_pairing(self):
        for first in LISTS:
            for second in LISTS:
                if first == second:
                    continue
                with self.subTest(pair=(first, second)):
                    decks = load_deck(first), load_deck(second)
                    fields = [d.battlefields[0] for d in decks]
                    games = [Duel(decks, seed=seed) for seed in range(5)]
                    for game in games:
                        self.assertEqual((game.actor, game.turn_player), (0, 0))
                        self.assertEqual([f.name for f in game.fields], fields)
                        self.assertIsNot(game.fields[0], game.fields[1])
                        self.assertEqual(game.goal, 8 + fields.count("Aspirant's Climb"))
                        for player, deck in zip(game.players, decks, strict=True):
                            self.assertEqual(len(player.hand), 4)
                            self.assertEqual(player.champion, deck.champion)
                            self.assertCountEqual(player.deck + player.hand, deck.main)
                            self.assertCountEqual(player.rune_deck, deck.runes)
                    for seat in (0, 1):
                        self.assertEqual(len({tuple(g.players[seat].deck) for g in games}), 5)
                        self.assertGreater(len({tuple(g.players[seat].rune_deck) for g in games}), 1)

    def test_unimplemented_reserve_battlefields_cannot_be_selected(self):
        deck = load_deck("annie")
        validate_deck(replace(deck, fixed=False))
        validate_deck(replace(deck, battlefields=deck.battlefields[::-1]))
        deck = replace(deck, battlefields=deck.battlefields[:2] + ("Altar to Unity",))
        validate_deck(deck)
        with self.assertRaisesRegex(ValueError, "boolean"):
            validate_deck(replace(deck, fixed=1))
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            validate_deck(replace(deck, fixed=False))
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            validate_deck(replace(deck, battlefields=deck.battlefields[::-1]))
        with self.assertRaisesRegex(ValueError, "Expected Battlefield"):
            validate_deck(replace(deck, battlefields=deck.battlefields[:2] + ("Cleave",)))

    def test_champion_counts_in_minimum_and_copy_limit(self):
        deck = load_deck("kaisa")
        self.assertNotIn(deck.champion, deck.main)
        deck = replace(deck, main=deck.main[:-2] + (deck.champion,) * 2)
        validate_deck(deck)
        with self.assertRaisesRegex(ValueError, "copies"):
            validate_deck(replace(deck, main=deck.main + (deck.champion,)))
        with self.assertRaisesRegex(ValueError, "at least 40"):
            validate_deck(replace(deck, main=deck.main[:-1]))
        # CR 103.3 allows a list larger than 40.
        validate_deck(replace(deck, main=deck.main + ("Watchful Sentry",)))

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
        data = json.loads((DECK_DIR / "annie.json").read_text())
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

"""Only synthetic annotations and simulator traces are used in these tests."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.decks import load_deck
from game.demonstrations import choices_for_position, inspect_demonstrations, load_demonstrations
from game.env import RiftboundEnv


def clip():
    return {
        "origin": "synthetic", "event": "Fixture", "source": "scripted test",
        "players": ["A", "B"], "match_id": "fixture-1", "game_id": "1",
        "decks": ["kaisa", "yasuo"], "split": "train",
        "positions": [
            {"at": "frame-1", "turn": 1, "player": 0, "seats": [
                {"points": 0, "runes": [["Fury", True], ["Mind", True]],
                 "hand": ["Ravenbloom Student", "Pouty Poro", "Cleave", "Noxus Hopeful", "Hextech Ray"]},
                {"points": 0, "runes": [], "hand_size": 4}],
             "action": {"kind": "play", "card": "Pouty Poro", "destination": -1}},
            {"at": "frame-2", "skip": "hand off camera"},
        ],
    }


def trace():
    row = clip()
    del row["positions"]
    env = RiftboundEnv(tuple(row["decks"]))
    obs = env.reset(4)
    row["orders"] = [dict(main=p.hand + p.deck[::-1], runes=p.rune_deck[::-1])
                     for p in env.game.players]
    row["actions"] = []
    while obs["actions"]:
        step = len(row["actions"])
        # Two different mulligan cards, then keep. End turns through Burn Out.
        idx = next(i for i, a in enumerate(obs["actions"]) if len(set(a["cards"])) == 2) if step == 0 else 0
        row["actions"].append(dict(player=obs["player"], action=obs["actions"][idx]))
        obs, _, _, _, info = env.step(idx)
        if step == 0:
            row["shuffles"] = [env.game.players[0].deck[:2][::-1]]
    row["winner"] = info["winner"]
    return row


class DemonstrationsTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "annotations.jsonl"

    def write(self, *rows):
        self.path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return self.path

    def read(self, *rows, split="train"):
        return list(load_demonstrations(self.write(*rows), split=split, include_synthetic=True))

    def test_private_view_and_indices(self):
        row = clip()
        self.assertEqual([], list(load_demonstrations(self.write(row))))
        [(obs, index)] = self.read(row)
        self.assertEqual(obs["actions"][index]["card"], "Pouty Poro")
        self.assertEqual(len(obs["actions"]), len(obs["features"]))
        self.assertIsNone(obs["state"]["players"][1]["hand"])
        self.assertEqual(obs["state"]["players"][1]["hand_size"], 4)
        self.assertNotIn("source", obs)
        position = row["positions"][0]
        del position["action"]
        self.assertEqual(choices_for_position(row["decks"], position), obs["actions"])
        report = inspect_demonstrations(self.path)
        self.assertEqual(report["pro_samples"]["train"], 0)
        self.assertEqual(report["games"][0]["skipped"], 1)
        self.assertNotIn("Pouty Poro", str(report))

    def test_showdown_target_and_focus(self):
        row = clip()
        row["positions"] = [{
            "at": "frame-3", "turn": 5, "player": 1,
            "seats": [
                {"points": 1, "runes": [["Mind", True]], "hand_size": 3,
                 "units": [{"name": "Ravenbloom Student", "id": 1, "location": 0, "ready": False}]},
                {"points": 1, "runes": [["Calm", True], ["Chaos", True]], "hand": ["Discipline"],
                 "units": [{"name": "Stalwart Poro", "id": 2, "location": 0, "ready": False}]}],
            "showdown": {"field": 0, "attacker": 0, "passes": 1},
            "action": {"kind": "play", "card": "Discipline", "target": 2},
        }]
        [(obs, index)] = self.read(row)
        self.assertEqual(obs["player"], 1)
        self.assertEqual(obs["actions"][index]["target"], 2)
        self.assertTrue(obs["state"]["showdown"]["combat"])
        self.assertEqual(obs["state"]["fields"][0]["controller"], 1)
        self.assertIsNone(obs["state"]["players"][0]["hand"])
        del row["positions"][0]["action"]["target"]
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.read(row)

    def test_forced_decisions_excluded(self):
        row = clip()
        pos = row["positions"][0]
        pos["seats"][0]["runes"] = [["Fury", False], ["Mind", False]]
        pos["action"] = {"kind": "end"}
        self.assertEqual([], self.read(row))
        self.assertEqual(inspect_demonstrations(self.path)["games"][0]["forced"], 1)

    def test_opposing_hidden_card_keeps_only_public_turn(self):
        row = clip()
        pos = row["positions"][0]
        pos["turn"] = 5
        pos["seats"][1].update(
            units=[dict(id=1, name="Stalwart Poro", ready=False, location=1)],
            hidden=[dict(field=1, turn=4)],
        )
        [(obs, _)] = self.read(row)
        self.assertEqual(obs["state"]["fields"][1]["hidden"], ((None, 4),))
        self.assertEqual(obs["state"]["players"][1]["deck_size"], 33)
        pos["seats"][1]["hidden"][0]["name"] = "Tideturner"
        with self.assertRaisesRegex(ValueError, "unknown keys"):
            self.read(row)

    def test_split_integrity_checked_before_training(self):
        a, b = clip(), clip()
        b.update(game_id="2", split="test", players=["B", "A"])
        with self.assertRaisesRegex(ValueError, "match changed split"):
            next(load_demonstrations(self.write(a, b), include_synthetic=True))
        b["match_id"] = "fixture-2"
        self.assertEqual(len(self.read(a, b)), 1)
        self.assertEqual(len(self.read(a, b, split="test")), 1)
        with self.assertRaisesRegex(ValueError, "duplicate game"):
            self.read(a, a)

    def test_illegal_ambiguous_and_private_data_rejected(self):
        for mutation, expected in [
            (lambda r: r.update(decks=["/etc/passwd", "yasuo"]), "unknown deck alias"),
            (lambda r: r.update(origin="self_play"), "invalid origin"),
            (lambda r: r["positions"][0].update(action={"kind": "play"}), "ambiguous"),
            (lambda r: r["positions"][0]["action"].update(destination=False), "illegal action"),
            (lambda r: r["positions"][0].update(action=1), "action object"),
            (lambda r: r["positions"][0].update(player=True), "integer out of range"),
            (lambda r: r["positions"][0]["seats"][1].update(hand=[]), "unknown keys"),
            (lambda r: r["positions"][0]["seats"][0].update(hand=["Defy"]), "unavailable card"),
            (lambda r: r["positions"][0]["seats"][0].update(runes=[["Chaos", True]]), "unavailable rune"),
        ]:
            row = clip()
            mutation(row)
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, expected):
                self.read(row)
        self.path.write_text('{"event": "A", "event": "B"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            inspect_demonstrations(self.path)

    def test_ordered_game_reproduces_seeded_observations(self):
        row = trace()
        exact = self.read(row)
        del row["orders"], row["shuffles"]
        row["seed"] = 4
        self.assertGreater(len(exact), 4)
        self.assertEqual(exact, self.read(row))
        self.assertEqual(exact[0][0]["player"], 0)
        self.assertEqual(exact[1][0]["player"], 1)
        for obs, index in exact:
            self.assertIsNone(obs["state"]["players"][1 - obs["player"]]["hand"])
            self.assertLess(index, len(obs["actions"]))

    def test_unsupported_or_incomplete_trace_rejected(self):
        row = trace()
        for mutation, expected in [
            (lambda r: r["orders"][1]["main"].pop(), "differs from deck"),
            (lambda r: r.update(shuffles=[]), "missing shuffle"),
            (lambda r: r.update(shuffles=[["Defy"]]), "wrong cards"),
            (lambda r: r["actions"][0].update(player=1), "wrong player"),
            (lambda r: r["actions"].pop(), "incomplete game"),
            (lambda r: r.update(winner=1 - r["winner"]), "recorded winner differs"),
        ]:
            broken = json.loads(json.dumps(row))
            mutation(broken)
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, expected):
                self.read(broken)

    def test_inline_list_does_not_disclose_undealt_cards(self):
        row = clip()
        expected = self.read(row)
        deck = load_deck("yasuo")
        row["decks"][1] = dict(legend=deck.legend, champion=deck.champion, main=deck.main[::-1],
                               runes=deck.runes[::-1], battlefields=deck.battlefields)
        self.assertEqual(expected, self.read(row))


if __name__ == "__main__":
    unittest.main()

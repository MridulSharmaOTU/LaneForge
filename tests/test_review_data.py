"""The offline review must reproduce what each seat could do and what happened."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.env import RiftboundEnv
from game.review_data import load_review
from game.train import run_games
from tests.fixtures import FIXTURES, load_deck, review_fixture


SHOWCASE = FIXTURES / "showcase.jsonl"


class ReviewDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = review_fixture("showcase")

    def test_serialized_frames_align_with_trace_decisions(self):
        data = json.loads(json.dumps(self.review, allow_nan=False))
        header, *records, result = map(json.loads, SHOWCASE.read_text().splitlines())
        frames = data["frames"]
        self.assertEqual(data["seed"], header["seed"])
        self.assertEqual(data["decks"], header["decks"])
        self.assertEqual(data["winner"], result["winner"])
        self.assertFalse(data["truncated"])
        self.assertEqual(len(frames), len(records) + 1)
        self.assertIsNone(frames[-1]["player"])
        self.assertEqual(frames[-1]["events"][-1]["kind"], "victory")
        for before, after, row in zip(frames[:-1], frames[1:], records, strict=True):
            self.assertEqual(before["turn"], row["turn"])
            self.assertEqual(before["player"], after["actor"])
            self.assertEqual(after["actor"], row["player"])
            self.assertEqual(after["index"], row["index"])
            self.assertEqual(len(after["legal"]), row["legal_count"])
            self.assertEqual(after["legal"][row["index"]], row["action"])
            self.assertEqual(after["action"], row["action"])

    def test_snapshot_reveals_both_hands_and_top_first_decks_only_for_review(self):
        opening, first, second = self.review["frames"][:3]
        for key in ("actor", "action", "index"):
            self.assertIsNone(opening[key])
        self.assertEqual(opening["legal"], [])
        self.assertEqual([e["kind"] for e in opening["events"]], ["setup", "draw"] * 2)
        for p in opening["state"]["players"]:
            self.assertEqual((len(p["hand"]), len(p["deck"]), len(p["rune_deck"])), (4, 35, 12))
        seat = first["actor"]
        p = opening["state"]["players"][seat]
        q = first["state"]["players"][seat]
        r = second["state"]["players"][seat]
        n = len(first["action"]["cards"])
        self.assertGreater(n, 0)
        self.assertEqual(q["deck"][:-n], p["deck"][n:])
        self.assertCountEqual(q["deck"][-n:], first["action"]["cards"])
        self.assertEqual(r["hand"][-1], q["deck"][0])
        self.assertEqual([d + " Rune" for d, _ in r["runes"]], p["rune_deck"][:2])
        self.assertEqual(r["rune_deck"], p["rune_deck"][2:])

        env = RiftboundEnv(decks=tuple(map(load_deck, self.review["decks"])))
        obs = env.reset(self.review["seed"])
        saw_hidden = False
        for frame in self.review["frames"][1:]:
            self.assertEqual(frame["legal"], list(obs["actions"]))
            obs, _, _, _, info = env.step(frame["index"])
            self.assertEqual(frame["events"], list(info["events"]))
            if obs["player"] is None:
                continue
            opponent = 1 - obs["player"]
            self.assertIsNone(obs["state"]["players"][opponent]["hand"])
            for i, field in enumerate(obs["state"]["fields"]):
                if field["controller"] == opponent and field["hidden"]:
                    self.assertIsNone(field["hidden"][0][0])
                    self.assertTrue(frame["state"]["fields"][i]["hidden"][0][0])
                    saw_hidden = True
        self.assertTrue(saw_hidden)

    def test_truncation_stable_identity_and_tamper_detection(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "short.jsonl"
            with path.open("w", encoding="utf-8") as stream:
                print(json.dumps(dict(decks=["annie", "kaisa"], seed=3, max_steps=1)), file=stream)
                run_games(RiftboundEnv(("annie", "kaisa"), max_steps=1), games=1, seed=3, trace=stream)
            short = load_review(path)
            self.assertTrue(short["truncated"])
            self.assertIsNone(short["winner"])
            self.assertIsNone(short["frames"][-1]["player"])
            self.assertEqual(len(short["frames"]), 2)
            self.assertNotEqual(short["id"], self.review["id"])
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            path.write_text("\n".join(json.dumps(row, sort_keys=True) for row in rows))
            self.assertEqual(load_review(path)["id"], short["id"])
            rows[1]["action"] = {"kind": "end"}
            path.write_text("\n".join(map(json.dumps, rows)))
            with self.assertRaisesRegex(ValueError, "mismatched action"):
                load_review(path)

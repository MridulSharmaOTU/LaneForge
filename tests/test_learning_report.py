"""The reported comparisons must describe the released, self-play-only runs."""

import json
from pathlib import Path
import unittest

from game.learning_report import GROUPS, build


EXPERIMENT = Path(__file__).resolve().parents[1] / "learning"


def load(path):
    return json.loads((EXPERIMENT / path).read_text(encoding="utf-8"))


class ResultsTests(unittest.TestCase):
    def test_controls_and_held_out_schedule(self):
        for name in ("economy", "tempered", "outcome"):
            record = load(f"{name}/train.json")
            self.assertIsNone(record["imitation"])
            self.assertIsNone(record["initial_checkpoint"])
            self.assertEqual(record["weights"], load(f"{name}/rewards.json"))
            self.assertEqual((record["first_seed"], record["last_seed"]), (10000, 11799))
            self.assertEqual(record["totals"]["finished"], 1800)
            self.assertEqual(record["totals"]["truncated"], 0)
            self.assertEqual(record["totals"]["choices"], sum(r["choices"] for r in record["rounds"]))
        html = build(EXPERIMENT)
        self.assertNotIn("{{", html)
        self.assertNotIn("<script", html)
        self.assertEqual(html.count("<article>"), 4)
        for key in GROUPS:
            r = load(f"vs-{key}.json")
            self.assertEqual(r["seed"], 30000)
            self.assertEqual(r["games"], 2 * r["deals"])
            self.assertEqual(r["wins"] + r["losses"] + r["truncated"] + r["draws"], r["games"])
            self.assertIn(f"{r['wins']} of {r['games']} wins", html)
            self.assertEqual({deck["games"] for deck in r["by_deck"].values()}, {100})
            self.assertEqual({seat["games"] for seat in r["by_seat"].values()}, {300})

    def test_branch_rows_include_every_legal_option_and_match_policy(self):
        positions = load("economy/positions.json")
        for name in ("yi_win", "bullet_time", "yasuo_attack"):
            position = positions[name]
            analysis = load(f"economy/branches-{position['decision']}.json")
            options = analysis["options"]
            self.assertEqual(len(options), position["legal_count"])
            self.assertAlmostEqual(sum(o["policy_probability"] for o in options), 1.)
            best = max(options, key=lambda x: x["policy_probability"])
            self.assertEqual(best["action"], position["top_action"])
            self.assertEqual(options[analysis["recorded"]]["action"], position["recorded_action"])
            self.assertTrue(all(o["completed"] == analysis["samples_per_action"] for o in options))

"""Training logs can have repeated rounds, incomplete writes and abandoned branches."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.search_progress import describe, summary, WINDOW


def check(n, score=.2, decisions=100):
    return dict(round=n, matches=30, truncated=0, decisions=decisions,
                game=dict(brier=score, reference_brier=.25),
                match=dict(brier=score/2, reference_brier=.21))


class ProgressTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run = Path(folder.name)
        self.state = dict(round=100, totals=dict(matches=3000, finished=2999, truncated=1, games=7500))

    def write(self, *rows):
        with (self.run / "progress.jsonl").open("wb") as f:
            for row in rows:
                if isinstance(row, bytes):
                    f.write(row + b"\n")
                elif "game" in row:
                    f.write(json.dumps(dict(round=row["round"], validation=row)).encode() + b"\n")
                else:
                    f.write(json.dumps(row).encode() + b"\n")

    def test_absent_or_single_check(self):
        result = summary(self.run, self.state)
        self.assertIsNone(result["recent"])
        self.assertEqual(result["matches"], 2999)
        self.assertTrue(result["partial_history"])
        self.assertIn("No complete validation", describe(self.run, self.state))
        self.state["validation"] = check(75)
        self.assertIsNone(summary(self.run, self.state)["previous"])
        self.assertIn("Only one validation", describe(self.run, self.state))

    def test_weighted_scores_and_duplicate_rounds(self):
        self.write(check(1, .4), check(25, .2, 300), check(50, .3), check(50, .1),
                   check(75, .2), check(75, .2), check(125, .9))
        result = summary(self.run, self.state)
        self.assertEqual(result["recent"]["matches"], 60)
        self.assertAlmostEqual(result["previous"]["game"]["brier"], .25)
        self.assertAlmostEqual(result["recent"]["match"]["reference_brier"], .21)
        self.assertAlmostEqual(result["brier_change"]["match"], -.05)
        self.assertFalse(result["partial_history"])
        self.assertIn("game -0.1000", describe(self.run, self.state))

    def test_resume_and_checkpoint_precedence(self):
        self.write(check(1), check(10), check(50), check(75), dict(round=11, stage="training"),
                   check(60), check(80, .99), check(90))
        self.state["validation"] = check(80, .4)
        result = summary(self.run, self.state)
        self.assertEqual(result["previous"]["last_round"], 10)
        self.assertEqual(result["recent"]["first_round"], 60)
        self.assertEqual(result["recent"]["last_round"], 80)
        self.assertAlmostEqual(result["recent"]["game"]["brier"], .3)

    def test_bad_writes_and_truncations(self):
        self.write(check(1), check(25, float("nan")), check(50, .2, 0),
                   dict(check(75), truncated=1), b'{"round":90,"validation":', b"\xff")
        result = summary(self.run, self.state)
        self.assertTrue(result["partial_history"])
        self.assertEqual(result["recent"]["last_round"], 1)
        json.dumps(result, allow_nan=False)

    def test_bounded_windows(self):
        self.write(*(check(n) for n in range(1, 101)))
        result = summary(self.run, self.state)
        self.assertEqual(result["recent"]["checks"], WINDOW)
        self.assertEqual(result["previous"]["first_round"], 101 - 2 * WINDOW)

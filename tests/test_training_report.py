"""Report aggregation uses completed checks, per-decision weighting and disjoint windows."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.training_report import render, summarize, write_report


def check(n, brier=.2, decisions=10, prediction=.55, outcome=.6):
    head = dict(brier=brier, reference_brier=.25,
                calibration=[dict(count=decisions, predicted=prediction, observed=outcome)])
    v = dict(round=n, matches=30, decisions=decisions, game=head, match=head)
    return dict(round=n, stage="validated", validation=v,
                totals=dict(finished=n*30, matches=n*30, games=n*75, plays=n*150,
                            moves=n*75, choices=n*225, swaps=n*90, chose_second=n*15,
                            sweeps=n*15, truncated=0))


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run = Path(tmp.name)

    def save(self, status, *history):
        (self.run/"status.json").write_text(json.dumps(status))
        if history:
            (self.run/"progress.jsonl").write_bytes(b"".join(
                (json.dumps(row).encode() if isinstance(row, dict) else row) + b"\n"
                for row in history))

    def test_decision_weights_empty_bands_and_activity(self):
        rows = [check(1), check(2), check(3, .15, 10, .18, .4), check(4, .1, 30, .87, .8)]
        self.save(dict(rows[-1], best={"round": 4}), *rows, rows[-1])
        data = summarize(self.run)
        previous, latest = data["windows"]
        self.assertEqual((previous["checks"], latest["matches"]), (2,60))
        self.assertAlmostEqual(latest["game"]["brier"], .1125)
        self.assertEqual(data["saved"]["window"]["match"]["brier"], latest["match"]["brier"])
        self.assertEqual(data["saved"]["brier"], .1)
        self.assertEqual([b["band"] for b in data["calibration"]["match"]["bands"]], [1,8])
        self.assertAlmostEqual(data["calibration"]["game"]["gap"], (.22 + .07*3)/4)
        self.assertEqual(latest["activity"],
                         dict(matches=60, plays=2, moves=1, choices=3, second=.2, swaps=1, sweeps=.5))

    def test_resumed_training_branch_truncation_and_final_status(self):
        self.save(check(6, .3), check(1), check(3), check(5),
                  dict(round=2, stage="training"), check(4), b"{", check(5, .4),
                  dict(check(6), validation=dict(check(6)["validation"], truncated=1)), check(8))
        data = summarize(self.run, window=1)
        self.assertTrue(data["partial"])
        self.assertEqual([w["last_round"] for w in data["windows"]], [1,4,5,6])
        self.assertAlmostEqual(data["windows"][-1]["match"]["brier"], .3)

    def test_group_gap_is_absolute_after_pooling(self):
        one = check(3, prediction=.55, outcome=.2)
        two = check(4, prediction=.55, outcome=.9)
        self.save(two, check(1), check(2), one)
        self.assertAlmostEqual(summarize(self.run)["calibration"]["match"]["gap"], 0.)

    def test_report_offline_and_omits_metadata(self):
        status = dict(check(5), initial_policy="personal.bin", device="<script>path</script>")
        status["validation"]["match"].pop("calibration")
        self.save(status)
        out = self.run / "sub" / "report.html"
        write_report(self.run, out)
        html = out.read_text(encoding="utf-8")
        self.assertIn("Incomplete calibration", html)
        self.assertIn("150", html)
        self.assertNotIn("personal", html)
        self.assertNotIn("script>", html)
        self.assertNotIn("https://", html)

    def test_missing_validations(self):
        self.save(dict(round=5, totals={}), b"bad")
        with self.assertRaisesRegex(ValueError, "No completed"):
            summarize(self.run)
        with self.assertRaisesRegex(ValueError, "positive"):
            summarize(self.run, window=0)

    def test_checkpoint_comparison_counts_the_opposite_seat(self):
        self.save(dict(check(5), learn_fields=False))
        data = summarize(self.run)
        values = dict(decisions=10, squared_errors=dict(candidate=[1.,2.], opponent=[1.5,2.5],
                                                      reference=[2.5,2.5]))
        trial = dict(decks=["annie","kaisa"], deal=77, results=[
            dict(seat=0, win=True, values=values), dict(seat=1, win=False, values=values)])
        test = dict(mode="checkpoints", round=5, against_round=2, learn_fields=False, trials=[trial])
        html = render(data, test)
        self.assertIn("Annie</td><td>1</td><td>100.0%</td><td>100.0%", html)
        self.assertIn("Game</td><td>0.10000</td><td>0.15000", html)
        self.assertIn("20 non-forced decisions", html)
        with self.assertRaisesRegex(ValueError, "round"):
            render(data, dict(test, round=4))
        with self.assertRaisesRegex(ValueError, "distinct"):
            render(data, dict(test, trials=[trial,trial]))

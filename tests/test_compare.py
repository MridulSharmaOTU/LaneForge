import io
import json
import unittest
from collections import Counter
from contextlib import redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from game.benchmark import PAIRS
from game.env import RiftboundEnv
from game.policy import Policy

if find_spec("numpy"):
    from game.compare import _trial, compare, main
    from game.deep import DeepPolicy


@unittest.skipUnless(find_spec("numpy"), "Requires the learning dependencies")
class CompareTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.model = Path(folder.name) / "test.npz"
        DeepPolicy().save(self.model)

    def test_same_policy_has_exactly_one_win_per_completed_deal(self):
        # Cover all six decks in three real deals, with the full schedule below.
        out = self.model.with_name("test.json")
        with patch("game.compare.PAIRS", PAIRS[::12]), redirect_stdout(io.StringIO()):
            main(["--model", str(self.model), "--against", "initial", "--out", str(out),
                  "--seed", "30000", "--rounds", "1"])
            duplicate = compare(self.model, self.model, seed=30000, rounds=1)
        report = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(report, duplicate | {"against": "initial"})
        self.assertEqual(report["deals"], 3)
        self.assertEqual(report["games"], 6)
        self.assertEqual(report["wins"], 3)
        self.assertEqual(report["ci95"], [.5, .5])
        self.assertEqual(report["truncated"], 0)
        self.assertGreater(report["committed_moves"], 0)
        self.assertGreater(report["card_plays"], 0)
        self.assertTrue(0 < report["activity_rate"] <= 1)

    def test_all_ordered_pairs_fixed_per_deal_with_independent_seat_streams(self):
        seen = []

        def episode(env, policies, seed, *, rngs):
            # The first 15 deals have two model wins, the rest zero.
            seat = next(s for s in (0, 1) if isinstance(policies[s], DeepPolicy))
            self.assertIsInstance(policies[1 - seat], Policy)
            seen.append((seed, seat, env.decks, [rng.random() for rng in rngs]))
            seats = Counter(), Counter()
            seats[seat if seed < 415 else 1 - seat]["win"] = 1
            return seats, "battlefield_win", 10

        with patch("game.compare._episode", side_effect=episode):
            report = compare(self.model, "legacy", seed=400, rounds=1)
        self.assertEqual(len(seen), 60)
        self.assertEqual(len({v for *_, uniforms in seen for v in uniforms}), 60)
        for i, pair in enumerate(PAIRS):
            a, b = seen[2*i:2*i + 2]
            self.assertEqual((a[:2], b[:2]), ((400 + i, 0), (400 + i, 1)))
            self.assertEqual(a[2:], b[2:])
            self.assertEqual(a[2], RiftboundEnv(pair).decks)
        self.assertEqual(report["win_rate"], .5)
        self.assertAlmostEqual(report["ci95"][0], .5 - 1.96 * .5 / 29**.5)
        for group, size in (("by_deck", 10), ("by_seat", 30)):
            self.assertEqual(sum(b["wins"] for b in report[group].values()), report["wins"])
            self.assertTrue(all(b["games"] == size for b in report[group].values()))

    def test_inactivity_burn_out_and_truncation_are_counted(self):
        env = RiftboundEnv(PAIRS[0])
        result = _trial(env, (None, None), 10, 0)
        self.assertTrue(result["burn_out_games"])
        self.assertEqual(result["burn_out_wins"] + result["burn_out_losses"], 1)
        self.assertFalse(result["active_games"])
        self.assertTrue(result["no_play_despite_offer"])
        cutoff = _trial(RiftboundEnv(PAIRS[0], max_steps=1), (None, None), 10, 1)
        self.assertTrue(cutoff["truncated"])
        self.assertEqual(cutoff["wins"] + cutoff["losses"] + cutoff["draws"], 0)
        with self.assertRaisesRegex(ValueError, "Rounds"):
            compare(self.model, "initial", rounds=0)

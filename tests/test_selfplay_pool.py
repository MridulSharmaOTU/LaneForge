"""Check deterministic collection, fresh model weights and paired evaluation."""

from collections import Counter
from importlib.util import find_spec
import unittest
from unittest.mock import patch

from game.benchmark import PAIRS
from game.env import EconomyEnv, RiftboundEnv

if find_spec("numpy"):
    import numpy as np

    from game.compare import _trial
    from game.deep import DeepPolicy
    from game.learn import rollout
    from game.selfplay_pool import SelfPlayPool, _pack, _unpack


@unittest.skipUnless(find_spec("numpy"), "Requires the learning dependencies")
class PoolTests(unittest.TestCase):
    def assert_same(self, expected, actual):
        xs, stats = expected
        ys, counts = actual
        self.assertEqual(stats, counts)
        self.assertEqual(len(xs), len(ys))
        for x, y in zip(xs, ys):
            self.assertEqual((x.choice, x.probability, x.value, x.advantage, x.target),
                             (y.choice, y.probability, y.value, y.advantage, y.target))
            for name in ("state", "actions", "prior"):
                self.assertTrue(np.array_equal(getattr(x.menu, name), getattr(y.menu, name)))

    def test_round_order_seeds_and_both_assignments(self):
        model = DeepPolicy()
        opponent = DeepPolicy(2)
        rollouts = []
        trials = []

        def play(env, policy, seed):
            rollouts.append((env.decks, policy, seed))
            return [seed], Counter(games=1)

        def test(env, policies, seed, seat):
            self.assertIs(policies[seat], model)
            self.assertIs(policies[1 - seat], opponent)
            trials.append((env.decks, seed, seat))
            return Counter(games=1, wins=(seat == 0))

        with SelfPlayPool(1, None) as pool, patch("game.selfplay_pool.rollout", play), \
                patch("game.selfplay_pool._trial", test):
            samples, stats = pool.collect(model, 123)
            self.assertEqual(samples, list(range(123, 153)))
            self.assertEqual(stats["games"], 30)
            self.assertEqual(pool.evaluate(model, opponent, 800, 2), Counter(games=120, wins=60))
        decks = [RiftboundEnv(pair).decks for pair in PAIRS]
        self.assertEqual(rollouts, [(d, model, 123 + i) for i, d in enumerate(decks)])
        self.assertEqual(trials, [(d, 800 + i, seat) for i, d in enumerate(decks * 2)
                                  for seat in (0, 1)])

    def test_spawn_matches_reference_and_refreshes_reused_workers(self):
        pairs = PAIRS[::12]
        model = DeepPolicy(17)
        weights = {"combat": 3.25, "power": 0.4}
        seed = 65000
        with patch("game.selfplay_pool.PAIRS", pairs), SelfPlayPool(2, weights) as parallel, \
                SelfPlayPool(1, weights) as local:
            expected, stats = [], Counter()
            for i, pair in enumerate(pairs):
                samples, counts = rollout(EconomyEnv(pair, config=weights), model, seed + i)
                expected.extend(samples)
                stats.update(counts)
            self.assert_same((expected, stats), parallel.collect(model, seed))
            model.params["valueb"][0] = 1.75
            model.params["logit"][:] = .2
            updated = parallel.collect(model, seed)
            self.assertNotEqual(updated[0][0].value, expected[0].value)
            self.assert_same(local.collect(model, seed), updated)
            baseline = DeepPolicy(2)
            totals = Counter()
            for i, pair in enumerate(pairs):
                for seat in (0, 1):
                    policies = (model, baseline) if seat == 0 else (baseline, model)
                    totals.update(_trial(RiftboundEnv(pair), policies, 600 + i, seat))
            self.assertEqual(parallel.evaluate(model, baseline, 600), totals)
        with self.assertRaises(RuntimeError):
            parallel.collect(model, seed)

    def test_invalid_counts_and_empty_samples(self):
        self.assertEqual(list(_unpack(_pack([]))), [])
        for invalid in (0, -1, 2.5, True):
            with self.assertRaises(ValueError):
                SelfPlayPool(invalid, None)
            with SelfPlayPool(1, None) as pool, self.assertRaises(ValueError):
                pool.evaluate(None, None, 55, invalid)

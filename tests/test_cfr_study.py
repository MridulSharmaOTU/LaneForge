"""Ground-truth and privacy checks for the optional restricted showdown study."""

from importlib.util import find_spec
import unittest

if find_spec("numpy"):
    import numpy as np

    from game.cfr_study import (DEFER, EMPTY, ARMED, PROTECT, REPLY, EQUILIBRIUM,
                                Memory, _traverse, combat, game_tree, measure, train, value)


@unittest.skipUnless(find_spec("numpy"), "CFR study requires NumPy")
class CFRStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = game_tree()

    def test_legal_lines_and_restricted_menus(self):
        weak, challenged, strong, duel = self.tree
        self.assertEqual(weak.yes, strong.yes)
        self.assertEqual(weak.yes, 1.)
        self.assertEqual(challenged.yes.yes, -.6)
        self.assertEqual(duel.yes.yes.no, -.6)
        self.assertEqual(duel.yes.yes.yes, 1.2)
        with self.assertRaises(ValueError):
            combat(False, True, True, True)
        with self.assertRaises(ValueError):
            combat(True, False, True, False)

    def test_defender_never_sees_the_attackers_hand(self):
        weak, challenged, strong, duel = self.tree
        self.assertEqual((weak.info, challenged.info), (EMPTY, EMPTY))
        self.assertEqual((strong.info, duel.info), (ARMED, ARMED))
        self.assertEqual(challenged.yes.info, PROTECT)
        self.assertEqual(duel.yes.info, PROTECT)
        self.assertEqual(duel.yes.yes.info, REPLY)
        # Declining against En Garde and protecting only against the weak hand
        # would be a clairvoyant best response. A legal defender must pool both.
        self.assertAlmostEqual(measure(self.tree, EQUILIBRIUM)["exploitability"], 0.)
        self.assertAlmostEqual(value(self.tree, EQUILIBRIUM), .7375)
        self.assertAlmostEqual(measure(self.tree, [.5]*4)["exploitability"], .20625)

    def test_counterfactual_reach_excludes_own_actions(self):
        advantage, average = Memory(), Memory()
        # Both hands always decline. A reply is still evaluated when computing
        # attacker regrets, but receives zero weight in the average strategy.
        policy = (0., 0., .75, 1.)
        for root in self.tree:
            self.assertEqual(_traverse(root, 0, policy, advantage, average, 1., None), DEFER)
            _traverse(root, 1, policy, advantage, average, 1., None)
        self.assertEqual(advantage.weight[REPLY], .75)
        self.assertEqual(average.weight[REPLY], 0.)
        self.assertEqual(advantage.weight[PROTECT], 0.)
        self.assertEqual(average.weight[PROTECT], 2.)

    def test_tabular_convergence_and_repeatability(self):
        result = train(self.tree, 512)
        self.assertLess(result["exploitability"], .01)
        self.assertAlmostEqual(result["utility"], .7375, places=2)
        sampled = train(self.tree, 64, 64, seed=3)
        self.assertEqual(sampled, train(self.tree, 64, 64, seed=3))
        self.assertLess(sampled["exploitability"], .05)
        with self.assertRaises(ValueError):
            train(self.tree, 0)
        with self.assertRaises(ValueError):
            measure(self.tree, (np.nan, 1., 1., 1.))

    @unittest.skipUnless(find_spec("torch"), "Optional CPU PyTorch study")
    def test_deep_fit_is_finite_and_preserves_rng(self):
        import torch
        original = torch.get_rng_state()
        self.addCleanup(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)
        result = train(self.tree, 3, samples=16, seed=7, steps=4)
        self.assertTrue(torch.equal(original, torch.get_rng_state()))
        for run in (result, result["empirical"]):
            self.assertTrue(0 <= run["exploitability"] <= 1.2)
            self.assertTrue(all(0 <= p <= 1 for p in run["policy"].values()))

"""Numerical equivalence, legal menus and safe fallback for the optional learner."""

from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
import unittest
from unittest.mock import patch

if find_spec("numpy"):
    import numpy as np

    from game import torch_ppo
    from game.deep import Adam, DeepPolicy
    from game.env import EconomyEnv
    from game.learn import rollout


@unittest.skipUnless(find_spec("numpy") and find_spec("torch"), "Optional PyTorch backend")
class TorchUpdates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import torch

        cls.addClassCleanup(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)
        cls.has_cuda = torch.cuda.is_available()

    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "learning/economy/policy.npz"
        model = DeepPolicy.load(path)
        self.samples, _ = rollout(EconomyEnv(("yasuo", "sett")), model, 987)
        self.opt = Adam(model, .001, 34)

    def assert_matches(self, ref, opt, tolerance):
        self.assertEqual(opt.rng.bit_generator.state, ref.rng.bit_generator.state)
        self.assertEqual(opt.t, ref.t)
        np.testing.assert_array_equal(opt.model.prior, ref.model.prior)
        for group, expected in ((opt.model.params, ref.model.params), (opt.m, ref.m), (opt.v, ref.v)):
            self.assertEqual(group.keys(), expected.keys())
            for k in expected:
                self.assertEqual(group[k].dtype, expected[k].dtype)
                np.testing.assert_allclose(group[k], expected[k], rtol=0, atol=tolerance)

    def compare_updates(self, device):
        self.assertGreater(len({len(x.menu.prior) for x in self.samples}), 1)
        # Include both directions of PPO clipping and carry non-zero Adam
        # moments and shuffle state between calls, with a partial minibatch.
        self.samples[0].probability *= .1
        self.samples[0].advantage = 3.
        low = next(x for x in self.samples[1:] if x.probability < .5)
        low.probability *= 2
        low.advantage = -2.
        ref = deepcopy(self.opt)
        for batch_size in (17, 31):
            expected = ref.train(self.samples, epochs=2, batch_size=batch_size)
            actual = torch_ppo.train(self.opt, self.samples, epochs=2,
                                     batch_size=batch_size, device=device)
            self.assertAlmostEqual(actual, expected, delta=1.e-5)
            self.assert_matches(ref, self.opt, 2.e-5)

    def test_torch_cpu_matches_numpy(self):
        self.compare_updates("cpu")

    def test_cuda_matches_numpy(self):
        if not self.has_cuda:
            self.skipTest("Requires a CUDA device")
        self.compare_updates("cuda")

    def test_failure_after_update_preserves_rng_moments_and_weights(self):
        ref = deepcopy(self.opt)
        loss = torch_ppo._loss
        calls = []

        def interrupted(*args):
            if calls:
                raise RuntimeError("Simulated device failure")
            calls.append(True)
            return loss(*args)

        with patch.object(torch_ppo, "_loss", interrupted):
            with self.assertRaisesRegex(RuntimeError, "Simulated device"):
                torch_ppo.train(self.opt, self.samples, epochs=2, batch_size=4, device="cpu")
        self.assert_matches(ref, self.opt, 0)

    def test_nonfinite_gradient_and_out_of_menu_action_are_rejected(self):
        ref = deepcopy(self.opt)
        self.samples[0].target = float("nan")
        with self.assertRaises(ArithmeticError):
            torch_ppo.train(self.opt, self.samples, epochs=1, batch_size=128, device="cpu")
        self.assert_matches(ref, self.opt, 0)
        self.samples[0].choice = len(self.samples[0].menu.prior)
        with self.assertRaisesRegex(ValueError, "menu"):
            torch_ppo.train(self.opt, self.samples, epochs=1, batch_size=128, device="cpu")
        self.assert_matches(ref, self.opt, 0)

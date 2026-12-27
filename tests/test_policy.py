import io
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from game.policy import Policy
from game.train import run_games


class ThreeChoices:
    """Orthogonal features make each seat's return independently measurable."""

    def __init__(self, truncate=False):
        self.truncate = truncate

    def reset(self, *, seed):
        self.choices = []
        return self.observe()

    def observe(self):
        i = len(self.choices)
        return {
            "turn": 1,
            "player": (1, 1, 0)[i],
            "actions": ({"kind": "A"}, {"kind": "B"}),
            "features": (tuple(float(i == k) for k in range(3)), (0.0, 0.0, 0.0)),
        }

    def step(self, choice):
        self.choices.append(choice)
        if len(self.choices) < 3:
            rewards = (0.25, 0.25) if len(self.choices) == 1 else (0.0, 0.0)
            return self.observe(), rewards, False, False, {}
        info = {"winner": None if self.truncate else 0}
        return {}, (1.0, -1.0), not self.truncate, self.truncate, info


class PolicyTests(unittest.TestCase):
    def test_softmax_is_stable_and_scoped_to_current_actions(self):
        obs = ThreeChoices().reset(seed=1)
        policy = Policy([1000, -1000, 0])
        self.assertEqual(policy.probabilities(obs), [1.0, 0.0])
        self.assertEqual(policy.choose(obs, Random(4)), 0)
        only = {"actions": obs["actions"][1:], "features": obs["features"][1:]}
        self.assertEqual(policy.probabilities(only), [1.0])
        for malformed in (
            {"actions": (), "features": ()},
            {"actions": (1,), "features": ((0,),)},
            {"actions": (1,), "features": obs["features"]},
        ):
            with self.assertRaises(ValueError):
                policy.choose(malformed, Random(4))

    def test_training_uses_own_future_rewards_only(self):
        env = ThreeChoices()
        policy, stats = run_games(env, games=1, seed=6, learning_rate=1)
        self.assertEqual(stats["wins"], [1, 0])
        self.assertEqual(stats["decisions"], 3)
        for weight, choice, gain in zip(policy.weights, env.choices, (-0.75, -1, 1)):
            self.assertAlmostEqual(weight, gain * (0.5 if choice == 0 else -0.5))

    def test_truncations_do_not_count_as_draws_or_update_weights(self):
        policy, stats = run_games(ThreeChoices(True), games=2, seed=2, learning_rate=1)
        self.assertEqual(policy.weights, [0.0] * 3)
        self.assertEqual(stats["truncated"], 2)
        self.assertEqual(stats["terminated"], 0)
        self.assertEqual(stats["draws"], 0)

    def test_checkpoint_replay_and_frozen_evaluation(self):
        policy, _ = run_games(ThreeChoices(), games=5, seed=13, learning_rate=0.1)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "runs" / "policy.json"
            policy.save(path)
            restored = Policy.load(path)
            path.write_text('{"format":"unknown"}')
            with self.assertRaises(ValueError):
                Policy.load(path)
        weights = policy.weights.copy()
        first, second = io.StringIO(), io.StringIO()
        for model, trace in ((policy, first), (restored, second)):
            run_games(ThreeChoices(), games=3, seed=8, policy=model, trace=trace)
            self.assertEqual(model.weights, weights)
        self.assertEqual(first.getvalue(), second.getvalue())
        records = [json.loads(line) for line in first.getvalue().splitlines()]
        self.assertEqual([row["player"] for row in records[:-1]], [1, 1, 0])
        self.assertEqual(records[-1]["winner"], 0)

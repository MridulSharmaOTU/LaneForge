import json
import unittest
from unittest.mock import Mock

from game.decisions import evaluate_positions
from game.env import FEATURE_NAMES
from game.policy import Policy


class DecisionTests(unittest.TestCase):
    def test_uniform_policy_counts_verified_lines_and_follow_ups(self):
        results = evaluate_positions(Policy([0.] * len(FEATURE_NAMES)))
        json.dumps(results, allow_nan=False)
        yi = results["yi_win"]
        self.assertEqual(yi["recorded_action"]["destination"], 1)
        self.assertEqual(yi["preferred_actions"], [{"kind": "move", "target": 17, "destination": 0}])
        self.assertAlmostEqual(yi["preferred_probability"], 1/5)
        self.assertAlmostEqual(yi["full_line_probability"], 1/5 * 1/2)
        # The first two Kai'Sa moves can add units to the group. The last cannot.
        kaisa = results["kaisa_win"]
        self.assertAlmostEqual(kaisa["preferred_probability"], 3/8)
        self.assertAlmostEqual(kaisa["full_line_probability"], (1/3 + 1/2 + 1)/8)
        self.assertAlmostEqual(results["yasuo_win"]["preferred_probability"], 2/25)
        attack = results["yasuo_attack"]
        self.assertEqual([a["target"] for a in attack["preferred_actions"]], [9])
        self.assertEqual(attack["recorded_action"]["target"], 6)
        self.assertAlmostEqual(attack["preferred_probability"], 1/4)
        bullet = results["bullet_time"]
        self.assertEqual([a["cost"]["any_power"] for a in bullet["preferred_actions"]], [10, 11, 12])
        self.assertEqual(bullet["minimum_power"], 10)
        self.assertAlmostEqual(bullet["minimum_power_probability"], 1/13)
        self.assertAlmostEqual(bullet["preferred_probability"], 3/13)
        self.assertAlmostEqual(results["empty_bullet_time"]["preferred_probability"], 1/3)

    def test_improvement_is_measured_against_original_models(self):
        policy = Policy([0.] * len(FEATURE_NAMES))
        for name, weight in (("attack_open_field", 10.), ("commit", 20.), ("pass", 10.)):
            policy.weights[FEATURE_NAMES.index(name)] = weight
        for name, row in evaluate_positions(policy).items():
            self.assertAlmostEqual(row["delta"], row["preferred_probability"] - row["baseline_probability"])
            if name.endswith("_win"):
                self.assertTrue(row["top_is_preferred"])
                self.assertGreater(row["delta"], 0)
                self.assertGreater(row["full_line_probability"], row["baseline_full_line_probability"])
                self.assertGreater(row["full_line_probability"], .99)

    def test_only_actor_observations_are_passed_and_cached_examples_stay_pristine(self):
        def inspect(obs):
            self.assertEqual(set(obs), {"state", "turn", "player", "features", "actions"})
            actor = obs["player"]
            for seat, player in enumerate(obs["state"]["players"]):
                self.assertEqual(player["hand"] is None, seat != actor)
                self.assertNotIn("deck", player)
                self.assertNotIn("rune_deck", player)
            for field in obs["state"]["fields"]:
                if field["controller"] != actor:
                    self.assertTrue(all(card is None for card, _ in field["hidden"]))
            obs["actions"][0].clear()
            return [1.] + [0.] * (len(obs["actions"]) - 1)

        policy = Mock()
        policy.probabilities.side_effect = inspect
        results = evaluate_positions(policy)
        self.assertGreater(policy.probabilities.call_count, len(results))
        self.assertEqual(results["yi_win"]["top_action"], {"kind": "end"})
        results["yi_win"]["top_action"].clear()
        self.assertEqual(evaluate_positions(policy)["yi_win"]["top_action"], {"kind": "end"})

    def test_invalid_distributions_are_rejected(self):
        policy = Mock()
        for bad in ([1.], [0.] * 5, [float("nan")] * 5, [1.1, -.1, 0, 0, 0]):
            policy.probabilities.return_value = bad
            with self.assertRaisesRegex(ValueError, "probability"):
                evaluate_positions(policy)

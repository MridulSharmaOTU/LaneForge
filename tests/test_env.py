"""End-to-end contracts seen by a policy, without accessing simulator internals."""

from copy import deepcopy
from dataclasses import replace
import io
import json
import math
import unittest

from tests.fixtures import load_deck
from game.env import FEATURE_NAMES, RiftboundEnv
from game.train import run_games


class EnvironmentTests(unittest.TestCase):
    def assert_private_view(self, obs):
        seat = obs["player"]
        self.assertIn(seat, (0, 1))
        players = obs["state"]["players"]
        self.assertIsInstance(players[seat]["hand"], tuple)
        self.assertEqual(len(players[seat]["hand"]), players[seat]["hand_size"])
        self.assertIsNone(players[1 - seat]["hand"])
        for player in players:
            self.assertNotIn("deck", player)
            self.assertNotIn("rune_deck", player)
            self.assertGreaterEqual(player["deck_size"], 0)

    def assert_done(self, env, obs):
        self.assertIsNone(obs["player"])
        self.assertEqual(obs["actions"], ())
        self.assertEqual(obs["features"], ())
        self.assertEqual(env.action_mask(3), (False, False, False))
        self.assertEqual(env.observe(), obs)
        with self.assertRaises(RuntimeError):
            env.step(0)

    def test_seeded_reset_and_observations_are_independent_copies(self):
        env = RiftboundEnv()
        obs = env.reset(seed=11)
        pristine = deepcopy(obs)
        other = RiftboundEnv()
        self.assertEqual(other.reset(seed=11), pristine)
        obs["state"]["players"][obs["player"]]["hand"] = ("invented",)
        obs["actions"][0]["kind"] = "end"
        obs["actions"][0]["cards"] = ("invented",)
        obs["features"] = ()
        self.assertEqual(env.observe(), pristine)
        self.assertEqual(env.step(0), other.step(0))
        self.assertEqual(env.reset(seed=11), pristine)

    def test_private_cards_cannot_affect_menu_or_features(self):
        decks = (load_deck("darius"), load_deck("kaisa"))
        env = RiftboundEnv(decks=decks)
        first = env.reset(seed=22)
        self.assert_private_view(first)
        actor = first["player"]
        hand = first["state"]["players"][actor]["hand"]
        self.assertEqual(len(hand), 4)

        # Reorder cards before the same seeded shuffle. Leave every copy of
        # the acting seat's opening cards in place so their hand is unchanged.
        variants = []
        for seat, deck in enumerate(decks):
            visible = set(hand) if seat == actor else set()
            unseen = iter(c for c in reversed(deck.main) if c not in visible)
            main = tuple(c if c in visible else next(unseen) for c in deck.main)
            self.assertNotEqual(main, deck.main)
            variants.append(replace(deck, main=main, runes=deck.runes[::-1]))
        other = RiftboundEnv(decks=tuple(variants))
        self.assertEqual(first, other.reset(seed=22))

        # The opponent really has a different hand, visible only on their turn.
        second = env.step(0)[0]
        alternate = other.step(0)[0]
        self.assert_private_view(second)
        self.assertEqual(second["player"], 1 - actor)
        self.assertNotEqual(
            second["state"]["players"][1 - actor]["hand"],
            alternate["state"]["players"][1 - actor]["hand"],
        )

    def test_facedown_card_visible_to_controller_only(self):
        env = RiftboundEnv(decks=(load_deck("kaisa"),) * 2, debug=True)
        obs = env.reset(seed=1)
        owner = obs["player"]
        # Play the champion, move to a battlefield, pass through the showdown
        # and Conquer trigger, then hide a card. The other seat passes.
        for _ in range(32):
            index = 0
            if obs["player"] == owner:
                index = next((
                    i for i, a in enumerate(obs["actions"])
                    if a["kind"] in ("hide", "move") or a.get("source") == "champion"
                ), 0)
            action = obs["actions"][index]
            obs = env.step(index)[0]
            if action["kind"] == "hide":
                break
        self.assertEqual(action["kind"], "hide")
        field, turn = action["destination"], obs["turn"]
        self.assertEqual(obs["state"]["fields"][field]["hidden"], ((action["card"], turn),))
        self.assertFalse(any(a.get("source") == "hidden" for a in obs["actions"]))
        opponent = env.step(0)[0]
        self.assertEqual(opponent["player"], 1 - owner)
        self.assertEqual(opponent["state"]["fields"][field]["hidden"], ((None, turn),))
        later = env.step(0)[0]
        self.assertEqual(later["player"], owner)
        self.assertTrue(any(a.get("source") == "hidden" for a in later["actions"]))

    def test_padded_mask_never_drops_legal_actions(self):
        env = RiftboundEnv()
        with self.assertRaises(RuntimeError):
            env.step(0)
        obs = env.reset(seed=9)
        count = len(obs["actions"])
        self.assertEqual(env.action_mask(count + 2), (True,) * count + (False, False))
        with self.assertRaises(ValueError):
            env.action_mask(count - 1)
        with self.assertRaises(ValueError):
            env.step(count)

    def test_rejected_indices_change_neither_state_nor_step_budget(self):
        env, control = RiftboundEnv(max_steps=3), RiftboundEnv(max_steps=3)
        expected = control.reset(seed=6)
        env.reset(seed=6)
        for bad in (-1, len(expected["actions"]), 10**12, False, True, 0.0, 0.5, "0", None):
            with self.subTest(index=bad):
                with self.assertRaises(ValueError):
                    env.step(bad)
                self.assertEqual(env.observe(), expected)
        for _ in range(3):
            self.assertEqual(env.step(0), control.step(0))

    def test_time_limit_is_not_a_win(self):
        env = RiftboundEnv(max_steps=1)
        first = env.reset(seed=33)
        obs, rewards, terminated, truncated, info = env.step(0)
        self.assertFalse(terminated)
        self.assertTrue(truncated)
        self.assertEqual(rewards, (0, 0))
        self.assertIsNone(info["winner"])
        self.assert_done(env, obs)
        self.assertEqual(first, env.reset(seed=33))

    def test_keep_hands_and_end_every_turn_until_burn_out(self):
        env = RiftboundEnv((load_deck("darius"), load_deck("kaisa")), max_steps=256)
        obs = env.reset(seed=5)
        for decision in range(256):
            self.assertEqual(obs["actions"][0]["kind"], "mulligan" if decision < 2 else "end")
            obs, rewards, terminated, truncated, info = env.step(0)
            self.assertFalse(truncated)
            if terminated:
                break
            self.assertEqual(rewards, (0, 0))
        self.assertTrue(terminated)
        winner = info["winner"]
        self.assertIn(winner, (0, 1))
        self.assertEqual(rewards[winner], 1)
        self.assertEqual(rewards[1 - winner], -1)
        self.assert_done(env, obs)

    def test_train_evaluate_and_replay_legal_decisions(self):
        env = RiftboundEnv(max_steps=3000, debug=True)
        policy, training = run_games(env, games=2, seed=17, learning_rate=0.05)
        self.assertEqual(training["terminated"], 2)
        self.assertTrue(any(policy.weights))
        self.assertEqual(len(policy.weights), len(FEATURE_NAMES))
        trace = io.StringIO()
        _, evaluation = run_games(env, games=1, seed=42, policy=policy, trace=trace)
        self.assertEqual(evaluation["terminated"], 1)
        records = [json.loads(line) for line in trace.getvalue().splitlines()]
        result = records.pop()
        self.assertEqual(len(records), evaluation["decisions"])

        obs = env.reset(seed=42)
        for record in records:
            self.assert_private_view(obs)
            self.assertEqual(obs["turn"], record["turn"])
            self.assertEqual(obs["player"], record["player"])
            self.assertEqual(len(obs["actions"]), record["legal_count"])
            self.assertEqual(len(obs["features"]), record["legal_count"])
            for row in obs["features"]:
                self.assertEqual(len(row), len(policy.weights))
                self.assertTrue(all(map(math.isfinite, row)))
            index = record["index"]
            self.assertIn(index, range(record["legal_count"]))
            self.assertEqual(json.loads(json.dumps(obs["actions"][index])), record["action"])
            obs, _, terminated, truncated, info = env.step(index)
        self.assertEqual(
            result, dict(terminated=terminated, truncated=truncated, winner=info["winner"])
        )
        self.assert_done(env, obs)

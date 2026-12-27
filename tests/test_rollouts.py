"""Check the shipped checkpoint, sample trace and randomized legal games."""

import io
from itertools import product
import json
from pathlib import Path
from random import Random
import unittest

from game.decks import SUPPORTED, load_deck
from game.env import FEATURE_NAMES, RiftboundEnv
from game.policy import Policy
from game.replay import replay
from game.train import run_games


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class RolloutTests(unittest.TestCase):
    def test_example_policy_and_trace(self):
        policy = Policy.load(EXAMPLES / "policy.json")
        self.assertEqual(len(policy.weights), len(FEATURE_NAMES))
        self.assertTrue(any(policy.weights))
        for name in ("duel", "showcase"):
            with self.subTest(name=name):
                raw = (EXAMPLES / f"{name}.jsonl").read_text(encoding="utf8")
                header, expected = raw.split("\n", 1)
                config = json.loads(header)
                env = RiftboundEnv(decks=config["decks"], max_steps=config["max_steps"], debug=True)
                trace = io.StringIO()
                run_games(env, games=1, seed=config["seed"], policy=policy, trace=trace)
                self.assertEqual(trace.getvalue(), expected)
                log = replay(io.StringIO(raw), detailed=name == "showcase")
                self.assertEqual(log + "\n", (EXAMPLES / f"{name}.txt").read_text(encoding="utf8"))

    def test_all_deck_pairings_and_payment_modes(self):
        decks = (load_deck("darius"), load_deck("kaisa"), load_deck("leesin"))
        pool = {c for d in decks for c in
                (d.legend, d.champion, *d.main, *d.runes, *d.battlefields)}
        self.assertEqual(pool, SUPPORTED)
        for seed, (a, b, manual) in enumerate(product(decks, decks, (False, True))):
            with self.subTest(seed=seed):
                env = RiftboundEnv(decks=(a, b), manual_add=manual, debug=True)
                obs = env.reset(seed=seed)
                rng = Random(seed)
                while True:
                    actions = obs["actions"]
                    self.assertTrue(actions)
                    self.assertEqual(len(set(map(str, actions))), len(actions))
                    self.assertTrue(all(len(row) == len(FEATURE_NAMES) for row in obs["features"]))
                    obs, rewards, done, limit, info = env.step(rng.randrange(len(actions)))
                    self.assertFalse(limit)
                    self.assertEqual(sum(rewards), 0)
                    if done:
                        winner = info["winner"]
                        self.assertGreaterEqual(info["points"][winner], obs["state"]["goal"])
                        self.assertGreater(info["points"][winner], info["points"][1 - winner])
                        break

"""Exercise randomized legal games, including automatic and manual payments."""

from itertools import product
from random import Random
import unittest

from game.decks import DECK_ALIASES, SUPPORTED, load_deck
from game.env import FEATURE_NAMES, RiftboundEnv
from game.match import registration
from tests.fixtures import load_deck as fixture


class RolloutTests(unittest.TestCase):
    def test_all_deck_pairings_and_payment_modes(self):
        decks = [load_deck(alias) for alias in DECK_ALIASES]
        archived = [fixture(alias) for alias in ("darius", "kaisa", "leesin")]
        pool = {c for d in decks + archived for c in
                (d.legend, d.champion, *d.main, *d.runes,
                 *(d.battlefields[:1] if d.fixed else d.battlefields))}
        for alias in DECK_ALIASES:
            pool.update(registration(alias).plan)
            pool.update(registration(alias).reserve)
        self.assertEqual(pool, SUPPORTED)
        for group in (archived, decks):
            for seed, (a, b, manual) in enumerate(product(group, group, (False, True))):
                with self.subTest(decks=(a.legend, b.legend), seed=seed, manual=manual):
                    env = RiftboundEnv(decks=(a, b), manual_add=manual, debug=True)
                    self.check_game(env, seed)

    def check_game(self, env, seed):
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

"""Regenerate every shipped economy trace from the frozen, deck-conditioned policy."""

from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
import unittest

from game.benchmark import PAIRS
from game.env import RiftboundEnv
from game.train import run_games


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "learning/economy"


@unittest.skipUnless(find_spec("numpy"), "Requires the learning dependencies")
class ReproducibilityTests(unittest.TestCase):
    def test_frozen_examples(self):
        from game.deep import DeepPolicy

        policy = DeepPolicy.load(EXAMPLE / "policy.npz")
        manifest = json.loads((EXAMPLE / "manifest.json").read_text())["replays"]
        self.assertEqual([tuple(item["decks"]) for item in manifest], list(PAIRS))
        old_seeds = set()
        for item in manifest:
            with self.subTest(pair=item["decks"]):
                seed = item["seed"]
                self.assertNotIn(seed, old_seeds)
                self.assertGreaterEqual(seed, 40000)
                old_seeds.add(seed)
                self.assertGreaterEqual(min(item["plays"]), 2)
                self.assertGreaterEqual(min(item["moves"]), 1)
                env = RiftboundEnv(item["decks"], debug=True)
                trace = StringIO()
                print(json.dumps(dict(decks=item["decks"], seed=seed, max_steps=env.max_steps)),
                      file=trace)
                _, stats = run_games(env, games=1, seed=seed, policy=policy, trace=trace)
                self.assertEqual(stats["terminated"], 1)
                self.assertEqual(stats["decisions"], item["decisions"])
                self.assertEqual(env.game.winner, item["winner"])
                self.assertEqual([p.points for p in env.game.players], item["scores"])
                self.assertEqual((EXAMPLE / "replays" / item["file"]).read_text(), trace.getvalue())

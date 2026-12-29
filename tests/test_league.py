"""Cross-check distribution, player order, saved policies and every published action."""

from io import StringIO
from itertools import permutations
import json
from pathlib import Path
import unittest

from game.benchmark import PRIOR
from game.decks import DECK_ALIASES, load_deck
from game.env import FEATURE_NAMES, RiftboundEnv
from game.policy import Policy
from game.train import run_games


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class LeagueTests(unittest.TestCase):
    def test_models_and_balanced_schedule(self):
        stats = json.loads((EXAMPLES / "train.json").read_text())
        self.assertEqual(stats["features"], list(FEATURE_NAMES))
        self.assertEqual(stats["initial_weights"], PRIOR)
        pairs = {tuple(r["decks"]) for r in stats["matchups"]}
        self.assertEqual(pairs, set(permutations(DECK_ALIASES, 2)))
        self.assertEqual(len(stats["matchups"]), len(pairs))
        self.assertEqual({r["games"] for r in stats["matchups"]}, {stats["games"] // 30})
        self.assertTrue(all(r["terminated"] == r["games"] and sum(r["wins"]) == r["games"]
                            for r in stats["matchups"]))
        models = [Policy.load(EXAMPLES / "models" / f"{d}.json") for d in DECK_ALIASES]
        initial = tuple(PRIOR.get(name, 0) for name in FEATURE_NAMES)
        unique = {tuple(model.weights) for model in models}
        self.assertNotIn(initial, unique)
        self.assertEqual(len(unique), 6)
        for alias in DECK_ALIASES:
            for seat in (0, 1):
                games = sum(r["games"] for r in stats["matchups"] if r["decks"][seat] == alias)
                self.assertEqual(games, stats["games_per_model"] // 2)

    def test_recreate_each_game_with_both_frozen_models(self):
        manifest = json.loads((EXAMPLES / "manifest.json").read_text())["replays"]
        first = json.loads((EXAMPLES / "train.json").read_text())["first_seed"]
        n = json.loads((EXAMPLES / "train.json").read_text())["games"]
        used = set(range(first, first + n))
        evaluation = json.loads((EXAMPLES / "evaluation.json").read_text())
        for report in evaluation["matchups"]:
            start = report["first_seed"]
            seeds = set(range(start, start + report["games_per_cohort"]))
            self.assertFalse(seeds & used)
            used.update(seeds)
        self.assertEqual(sorted(tuple(r["decks"]) for r in manifest),
                         sorted(permutations(DECK_ALIASES, 2)))
        self.assertEqual({r["file"] for r in manifest},
                         {f.name for f in (EXAMPLES / "replays").glob("*.jsonl")})
        seen = set()
        for record in manifest:
            decks = record["decks"]
            with self.subTest(decks=decks):
                raw = (EXAMPLES / "replays" / record["file"]).read_text()
                header, trace = raw.split("\n", 1)
                config = json.loads(header)
                self.assertEqual(config["decks"], decks)
                self.assertEqual(config["seed"], record["seed"])
                self.assertNotIn(record["seed"], used)
                used.add(record["seed"])
                env = RiftboundEnv(decks, max_steps=config["max_steps"], debug=True)
                agents = [Policy.load(EXAMPLES / "models" / f"{d}.json") for d in decks]
                generated = StringIO()
                _, stats = run_games(env, games=1, seed=record["seed"], policy=agents[0],
                                     opponent=agents[1], trace=generated)
                self.assertEqual(trace, generated.getvalue())
                self.assertEqual(stats["decisions"], record["decisions"])
                self.assertEqual(stats["terminated"], 1)
                self.assertEqual(env.game.winner, record["winner"])
                self.assertEqual([p.points for p in env.game.players], record["scores"])
                self.assertEqual([f.name for f in env.game.fields], record["battlefields"])
                self.assertEqual(record["battlefields"], [load_deck(d).battlefields[0] for d in decks])
                rows = [json.loads(line) for line in trace.splitlines()[:-1]]
                self.assertEqual(rows[0]["player"], 0)
                self.assertEqual(next(r["player"] for r in rows if r["turn"] == 1), 0)
                for seat in range(2):
                    choices = [r["action"] for r in rows if r["player"] == seat]
                    plays = [a["card"] for a in choices if a["kind"] == "play"]
                    seen.update(plays)
                    self.assertEqual(len(plays), record["plays"][seat])
                    self.assertGreaterEqual(len(plays), 2)
                    moves = sum(a["kind"] == "move" for a in choices)
                    self.assertEqual(moves, record["moves"][seat])
                    self.assertGreaterEqual(moves, 1)
                    self.assertTrue(any(a["kind"] == "assign" for a in choices))
        self.assertEqual(seen, {name for d in map(load_deck, DECK_ALIASES)
                                for name in (d.champion, *d.main)})

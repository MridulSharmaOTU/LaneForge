"""Search annotations must refer to the exact menu the acting player saw."""

from copy import deepcopy
from importlib.util import find_spec
import json
from pathlib import Path
import unittest

from game.match import Match
from game.review_html import build_games
from tests.test_review_html import payload

if find_spec("numpy"):
    from game.match_review import verify


def annotated_trace():
    """Add deliberately unequal visits to one of the historical pilot traces."""
    pilot = Path(__file__).resolve().parents[1] / "learning/phase2-pilot/matches.jsonl"
    with pilot.open(encoding="utf-8") as f:
        trace = json.loads(next(f))
    match = Match(trace["players"], learn_fields=trace["learn_fields"])
    obs = match.reset(trace["seed"])
    for row in trace["steps"]:
        legal = obs["actions"]
        if row["phase"] == "play" and len(legal) > 1:
            # Sorting by visits in the UI must not change the chosen move.
            chosen = row["index"]
            top = (chosen + 1) % len(legal)
            results = []
            for i, action in enumerate(legal):
                visits = 7 if i == top else 1 if i == chosen else 0
                value = .625 if i == top else .75 if i == chosen else None
                results.append(dict(action=action, visits=visits, value=value, prior=1/len(legal)))
            row["search"] = dict(simulations=8, turns=3, max_depth=15, actions=results)
        obs = match.step(row["index"])[0]
        if match.number > 1:
            break
    return json.loads(json.dumps(trace))


@unittest.skipUnless(find_spec("numpy"), "Phase 3 requires NumPy")
class SearchViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = annotated_trace()
        cls.first = next(i for i, row in enumerate(cls.trace["steps"]) if "search" in row)

    def test_comparisons_follow_decisions_across_mixed_games(self):
        first, second = payload(build_games(verify(self.trace)))["games"]
        wanted = [row["search"] for row in self.trace["steps"] if "search" in row]
        frames = [f for f in first["frames"] if "search" in f]
        self.assertGreater(len(wanted), 1)
        self.assertFalse(any("search" in f for f in second["frames"]))
        self.assertEqual(first["frames"][1]["action"]["kind"], "mulligan")
        self.assertNotIn("search", first["frames"][0])
        self.assertTrue(any(a["value"] is None for a in frames[0]["search"]["actions"]))
        self.assertEqual([frame["search"] for frame in frames], wanted)
        self.assertEqual({frame["actor"] for frame in frames}, {0, 1})
        for frame in frames:
            options = frame["search"]["actions"]
            self.assertEqual([item["action"] for item in options], frame["legal"])
            self.assertEqual(options[frame["index"]]["visits"], 1)
            self.assertEqual(options[frame["index"]]["action"], frame["action"])

    def test_invalid_annotations_fail_before_export(self):
        search = self.trace["steps"][self.first]["search"]
        mutations = [
            {"turns": 0}, {"max_depth": False}, {"simulations": 12}, {"simulations": 8.0},
            {"actions": search["actions"][:-1]}, {"actions": search["actions"][::-1]},
            {"hidden_hand": ["Pouty Poro"]},
        ]
        chosen = self.trace["steps"][self.first]["index"]
        unvisited = next(i for i, item in enumerate(search["actions"]) if not item["visits"])
        for i, edit in [(chosen, {"prior": 0.95}), (chosen, {"prior": True}),
                        (chosen, {"visits": -1}), (chosen, {"visits": True}),
                        (chosen, {"value": None}), (chosen, {"value": 1.2}),
                        (chosen, {"sampled_draws": []}), (unvisited, {"value": .5})]:
            options = deepcopy(search["actions"])
            options[i].update(edit)
            mutations.append({"actions": options})
        for change in mutations:
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                bad = deepcopy(self.trace)
                bad["steps"][self.first]["search"].update(change)
                verify(bad)
        bad = deepcopy(self.trace)
        bad["steps"][0]["search"] = search
        with self.assertRaisesRegex(ValueError, "in-game"):
            verify(bad)

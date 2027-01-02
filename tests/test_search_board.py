"""No actual enemy setup or private hand may reach the sideboard model."""

from random import Random
from types import SimpleNamespace
import unittest

from game.search_board import condition
from game.search_world import Position, Knowledge
from tests.test_match import choose, opening, finish
from tests.test_search_world import Secret


class BoardTests(unittest.TestCase):
    def test_policy_receives_only_historical_public_information(self):
        for first in (0, 1):
            match = opening()
            finish(match,1)
            for action in ("second" if first else "first", "board_done", "board_done", "battlefield", "battlefield"):
                choose(match,action)
            self.assertEqual(match.starter,first)
            enemy = 1-first
            match.ins[enemy] = match.outs[enemy] = Secret()
            match.duel.game.players[1].hand = Secret()
            pos = Position(match,Knowledge(0))
            seen = []

            def predict(obs):
                self.assertEqual(obs["player"],enemy)
                self.assertIsNone(obs["duel"])
                self.assertEqual(obs["fields"], (None,None))
                self.assertEqual(obs["reveals"], ())
                self.assertEqual(obs["seen"],pos.obs["prior_seen"])
                self.assertEqual(obs["history"],pos.obs["history"])
                seen.append(obs["phase"])
                # One legal exchange proposed by the opponent policy.
                idx = 1 if not obs["added"] else 0
                return SimpleNamespace(probabilities=[i==idx for i in range(len(obs["actions"]))])

            cache = {}
            condition(pos,SimpleNamespace(predict=predict),cache)
            self.assertEqual(seen,["board_in","board_out","board_in"])
            self.assertEqual(len(pos.options[1][0].plans),48)
            self.assertTrue(all(p.incoming.total()==p.outgoing.total()==1 for p in cache[2,enemy]))
            for seed in range(12):
                sample = pos.sample(Random(seed),debug=True)
                self.assertEqual(sample.observe(),pos.obs)
                self.assertEqual(sample.ins[enemy].total(),sample.outs[enemy].total())

    def test_evidence_rules_out_incompatible_proposals(self):
        match = opening()
        finish(match,1)
        for a in ("first","board_done","board_done","battlefield","battlefield"):
            choose(match,a)
        k = Knowledge(0)
        k.minimum[1]["Time Warp"] = 1
        pos = Position(match,k)
        model = SimpleNamespace(predict=lambda obs: SimpleNamespace(
            probabilities=[int(a["kind"]=="board_done") for a in obs["actions"]]))
        condition(pos,model,{})
        self.assertFalse(pos.options[1][0].plans)
        for seed in range(5):
            self.assertIn("Time Warp",pos.sample(Random(seed),debug=True).duel.game.decks[1].main)

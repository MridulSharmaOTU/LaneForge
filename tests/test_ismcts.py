"""Test information boundaries, tree reuse and real future sequences."""

from copy import deepcopy
from importlib.util import find_spec
import json
from pathlib import Path
from random import Random
from types import SimpleNamespace
import unittest

from game.ismcts import Budget, search
from game.search_play import from_prefix
from game.search_world import Position, Knowledge
from tests.test_match import opening, choose
from tests.test_search_world import active, take

ROOT = Path(__file__).resolve().parents[1]


class Weights(list):
    def tolist(self):
        return list(self)


class Passive:
    """A test opponent with no access to any world object."""

    def __init__(self, test):
        self.test = test
        self.seats = set()

    def predict(self, obs):
        self.test.assertFalse({"seed", "decks", "deal", "match"} & obs.keys())
        if obs["duel"]:
            d = obs["duel"]
            s = d["player"]
            self.test.assertEqual(obs["player"], s ^ obs["starter"])
            self.seats.add(s)
            self.test.assertIsNone(d["state"]["players"][1-s]["hand"])
            for p in d["state"]["players"]:
                self.test.assertFalse({"deck","rune_deck"} & p.keys())
            for f in d["state"]["fields"]:
                if f["controller"] != s:
                    self.test.assertTrue(all(n is None for n,t in f["hidden"]))
        idx = next((i for i,a in enumerate(obs["actions"]) if a["kind"] in ("end","pass")),0)
        return SimpleNamespace(probabilities=Weights(int(i==idx) for i in range(len(obs["actions"]))),
                               win=(.5,.5))


class SearchTests(unittest.TestCase):
    def test_multiturn_hold_in_decider_from_both_match_seats(self):
        for first in (0,1):
            m = opening(starter=first)
            choose(m,"mulligan")
            choose(m,"mulligan")
            m.wins = [1,1]
            g = m.duel.game
            p = g.players[0]
            p.deck.extend(p.hand)
            p.hand.clear()
            take(p,"Pouty Poro")
            g.enter("Pouty Poro",0,0,False)
            g.fields[0].controller = 0
            p.points = g.goal-1
            m.current = m.duel.observe()
            before = deepcopy(m.observe())
            model = Passive(self)
            r = search(Position(m, Knowledge(0)), model, seed=40,
                       budget=Budget(8,3,50,noise=0), debug=True)
            ending = next(a for a in r.summary["actions"] if a["action"]["kind"]=="end")
            self.assertEqual(ending["value"],1.)
            self.assertGreaterEqual(r.stats["furthest_turn"],2)
            self.assertGreater(r.stats["match_ends"],0)
            self.assertEqual(before,m.observe())
            self.assertEqual(model.seats,{0,1})

    def test_losing_hold_and_reversed_player_identity(self):
        m = opening(starter=1)
        choose(m,"mulligan")
        choose(m,"mulligan")
        m.wins = [1,1]
        g = m.duel.game
        take(g.players[1],"Pouty Poro")
        g.enter("Pouty Poro",1,0,False)
        g.fields[0].controller = 1
        g.players[1].points = g.goal-1
        m.current = m.duel.observe()
        r = search(Position(m,Knowledge(0)), Passive(self),seed=4,budget=Budget(3,2,12))
        self.assertEqual(next(a["value"] for a in r.summary["actions"] if a["action"]["kind"]=="end"),0.)

    def test_group_movement_can_reuse_information_set_across_different_deals(self):
        m = active()
        g = m.duel.game
        for _ in range(2):
            take(g.players[0],"Pouty Poro")
            g.enter("Pouty Poro",0,-1,True)
        m.current = m.duel.observe()
        pos = Position(m,Knowledge(0))
        r = search(pos,Passive(self),seed=3,budget=Budget(36,1,8,noise=0),debug=True,balanced=True)
        self.assertGreater(r.stats["revisited"],0)
        self.assertGreater(r.stats["event_control"],0)
        self.assertGreater(r.stats["move"],0)
        self.assertGreater(r.stats["commit"],0)
        self.assertTrue(r.stats["event_score"])
        self.assertEqual(len({x["visits"] for x in r.summary["actions"]}),1)
        self.assertEqual([x["action"] for x in r.summary["actions"]], list(m.current["actions"]))

    def test_assignments_counterplay_and_no_live_mutations(self):
        m = active()
        g = m.duel.game
        take(g.players[0],"Pouty Poro")
        u = g.enter("Pouty Poro",0,-1,True)
        for name in ("Stalwart Poro","Traveling Merchant"):
            take(g.players[1],name)
            g.enter(name,1,0,False)
        g.fields[0].controller = 1
        m.current = m.duel.observe()
        i = next(i for i,a in enumerate(m.current["actions"]) if a["kind"]=="move" and
                 a.get("destination")==0 and a["target"]==u.id)
        m.step(i)
        while g.phase != "assign":
            choose(m,"pass")
        pos = Position(m, Knowledge(g.actor))
        r = search(pos, Passive(self), seed=22,budget=Budget(2,1,18),debug=True)
        self.assertGreater(r.stats["assign"],0)
        self.assertGreater(r.stats["event_combat_result"],0)
        self.assertEqual(g.phase,"assign")
        self.assertFalse(g.showdown.assigned)

    def test_cannot_use_future_actions_or_later_winner(self):
        t = json.loads((ROOT/"examples/phase3/openings.jsonl").read_text().splitlines()[0])
        pos = from_prefix(t,1,3)
        t["winner"] = 0
        t["steps"].append({"index":"deliberate poison", "future":42})
        b = from_prefix(t,1,3)
        self.assertEqual(pos.obs,b.obs)
        choices = {a.get("card") for a in pos.obs["actions"]}
        self.assertEqual(choices,{None, "Pouty Poro", "Traveling Merchant"})
        with self.assertRaises(ValueError):
            from_prefix(t,1,4)
        with self.assertRaises(ValueError):
            from_prefix(t,1,0)
        with self.assertRaises(TypeError):
            search(opening(),Passive(self),seed=1)

    @unittest.skipUnless(find_spec("numpy"),"Phase 2 model")
    def test_identical_search_after_perturbing_real_secrets(self):
        from game.phase_model import Model
        from game.phase2 import PILOT
        m = opening(starter=0)
        g = m.duel.game
        model = Model.load(PILOT)
        params = dict(seed=52,budget=Budget(18,3,100),debug=True)
        a = search(Position(m, Knowledge(0)),model,**params)
        m.seed = m.deal = 5
        g.rng = Random(5)
        for p in g.players:
            p.rune_deck.reverse()
            p.deck.reverse()
        q = g.players[1]
        q.hand[:], q.deck[:4] = q.deck[:4], q.hand[:]
        m.current = m.duel.observe()
        b = search(Position(m, Knowledge(0)),model,**params)
        self.assertEqual(a,b)
        self.assertGreater(a.stats["enemy_responses"],0)
        self.assertGreater(a.stats["event_draw"],0)
        self.assertTrue(all(x["visits"]>0 for x in a.summary["actions"]))
        self.assertEqual(sum(x["visits"] for x in a.summary["actions"]),18)
        self.assertTrue(all(0 <= x["value"] <= 1 for x in a.summary["actions"]))

    def test_bad_budgets_and_no_omitted_root_moves(self):
        for args in [(0,), (50,0), (1,2,0), (True,)]:
            with self.assertRaises(ValueError):
                Budget(*args)
        m = opening()
        pos = Position(m, Knowledge(0))
        r = search(pos, Passive(self),seed=42,budget=Budget(1,1,1))
        self.assertEqual(r.summary["simulations"],len(pos.obs["actions"]))
        self.assertEqual(r.summary["max_depth"],1)

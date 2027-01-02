"""The planner's input must be invariant to a different secret deal."""

from collections import Counter
from random import Random
import unittest

from game.match import Match
from game.search_world import Observers, InconsistentKnowledge, Knowledge, Position
from tests.test_match import choose, finish, opening


class Secret:
    def __getattribute__(self, name):
        raise AssertionError("Touched live secret " + name)

    def __iter__(self):
        raise AssertionError("Iterated a live secret")

    def __len__(self):
        raise AssertionError("Read a live secret size")


def active():
    m = Match(("annie","yasuo"), debug=True)
    m.reset(10)
    for kind in ("battlefield", "battlefield", "first", "mulligan", "mulligan"):
        choose(m, kind)
    return m


def take(p, name):
    zone = p.hand if name in p.hand else p.deck
    zone.remove(name)


class WorldTests(unittest.TestCase):
    def test_no_copy_of_actual_secrets_or_prng(self):
        m = opening()
        o = m.observe()
        g = m.duel.game
        before = Position(m, Knowledge(0))
        m.seed = m.deal = g.rng = g.decks = m.duel.decks = Secret()
        m.ins[1] = m.outs[1] = g.players[1].hand = Secret()
        for p in g.players:
            p.rune_deck = p.deck = Secret()
        after = Position(m, Knowledge(0))
        a, b = [pos.sample(Random(7), debug=True) for pos in (before, after)]
        self.assertEqual(a.duel.game.players, b.duel.game.players)
        self.assertEqual(a.observe(), o)
        self.assertEqual(b.observe(), o)
        self.assertFalse(hasattr(after.public, "rng"))
        self.assertFalse(hasattr(after.public, "decks"))
        self.assertFalse(any(p.hand or p.deck or p.rune_deck for p in after.public.players))

    def test_known_self_and_unknown_hands_runes_and_draws(self):
        m = opening(starter=1)
        o = m.observe()
        pos = Position(m, Knowledge(0))
        views, hands, draws, runes = [], set(), set(), set()
        for i in range(24):
            sim = pos.sample(Random(i), debug=True)
            views.append(sim.observe())
            me, other = sim.duel.game.players
            self.assertEqual(me.hand, m.duel.game.players[0].hand)
            hands.add(tuple(sorted(other.hand)))
            draws.add(me.deck[-1])
            runes.add(tuple(other.rune_deck))
        self.assertTrue(all(v == o for v in views))
        self.assertTrue(all(len(z)>1 for z in (hands, draws, runes)))
        self.assertEqual(m.observe(), o)
        with self.assertRaises(ValueError):
            Position(m, Knowledge(1))

    def test_revealed_hand_fixed_and_private_mulligan_recycles(self):
        m = opening()
        history = Observers()
        o = m.observe()
        i = next(i for i,a in enumerate(o["actions"]) if len(a["cards"]) == 2)
        bottom = Counter(o["actions"][i]["cards"])
        o = history.step(m, o, i)[0]
        self.assertEqual(history.current(o).bottom[0], [None,None])
        o = history.step(m, o, 0)[0]
        k = history.current(o)
        hand = list(m.duel.game.players[1].hand)
        k.update(o["duel"]["state"],None,o["duel"]["state"],
                 [dict(kind="reveal", zone="hand", player=1, cards=tuple(sorted(hand)))])
        for seed in range(10):
            a, b = Position(m,k).sample(Random(seed),debug=True).duel.game.players
            self.assertEqual(Counter(a.deck[:2]), bottom)
            self.assertCountEqual(b.hand,hand)

    def test_hidden_slot_must_use_an_eligible_unexposed_copy(self):
        m = active()
        g = m.duel.game
        p = g.players[1]
        take(p, "Stalwart Poro")
        g.enter("Stalwart Poro",1,0,False)
        g.fields[0].controller = 1
        take(p, "Tideturner")
        g.fields[0].hidden.append(("Tideturner",1))
        m.current = m.duel.observe()
        pos = Position(m, Knowledge(0))
        self.assertEqual(pos.public.fields[0].hidden, [(None,1)])
        possible = {pos.sample(Random(i),debug=True).duel.game.fields[0].hidden[0][0]
                    for i in range(50)}
        self.assertEqual(possible, {"Tideturner","Fight or Flight","Zhonya's Hourglass"})
        # Change the secret identity, keep the observation and random tapes.
        take(p, "Fight or Flight")
        p.deck.append("Tideturner")
        g.fields[0].hidden[0] = ("Fight or Flight",1)
        # Keep the same number of cards in each zone if we removed it from hand.
        while len(p.hand) < pos.state["players"][1]["hand_size"]:
            p.hand.append(p.deck.pop())
        m.current = m.duel.observe()
        other = Position(m, Knowledge(0))
        self.assertEqual(pos.obs, other.obs)
        self.assertEqual(pos.sample(Random(18)).duel.game.fields, other.sample(Random(18)).duel.game.fields)

    def test_legal_unknown_sideboards_do_not_copy_actual_exchanges(self):
        m = opening()
        finish(m,1)
        for kind in ("first","board_done","board_done","battlefield","battlefield"):
            choose(m,kind)
        o = m.observe()
        k = Knowledge(0)
        k.minimum[1]["Time Warp"] = 1
        pos = Position(m,k)
        samples = set()
        for i in range(40):
            w = pos.sample(Random(i),debug=True)
            self.assertEqual(w.observe(),o)
            self.assertEqual(w.ins[1].total(),w.outs[1].total())
            self.assertIn("Time Warp",w.duel.game.decks[1].main)
            samples.add(w.duel.game.decks[1].main)
        self.assertGreater(len(samples),1)
        self.assertFalse(m.ins[1])
        k.minimum[1]["Time Warp"] = 2
        with self.assertRaises(InconsistentKnowledge):
            Position(m,k)

    def test_far_side_observation_remains_filtered_after_step(self):
        m = opening(starter=1)
        sim = Position(m,Knowledge(0)).sample(Random(99))
        obs = sim.step(0)[0]
        self.assertEqual(obs["player"],0)
        other = obs["duel"]["state"]["players"][0]
        self.assertIsNone(other["hand"])
        self.assertNotIn("deck",other)
        self.assertNotIn("rune_deck",other)
        self.assertNotIn("seed",obs)
        self.assertEqual(obs["main"],sim.reg[0].deck.main)

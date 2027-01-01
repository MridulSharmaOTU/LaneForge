"""Best-of-three setup, hidden information and the stable player boundary."""

from collections import Counter
from dataclasses import replace
from random import Random
import unittest

from game.decks import DECK_ALIASES
from game.match import Match, registration


def choose(m, kind, card=None):
    i = next(i for i, a in enumerate(m.observe()["actions"])
             if a["kind"] == kind and (card is None or a.get("card") == card))
    return m.step(i)


def opening(seed=10, starter=0, **options):
    m = Match(("annie", "kaisa"), debug=True, **options)
    m.reset(seed)
    m.step(0)
    m.step(0)
    choose(m, "first" if m.actor == starter else "second")
    return m


def finish(m, player):
    # Place a game at its victory check. Natural full games are covered below.
    choose(m, "mulligan")
    choose(m, "mulligan")
    while m.duel.game.chain:
        choose(m, "pass")
    game = m.duel.game
    game.players[player ^ m.starter].points = game.goal
    return choose(m, "end")


class RegistrationTests(unittest.TestCase):
    def test_all_eight_in_and_all_eight_out(self):
        for alias in DECK_ALIASES:
            r = registration(alias)
            self.assertEqual((len(r.deck.main), len(r.reserve), len(r.deck.runes)), (39, 8, 12))
            cuts = [n for n in r.deck.main if n not in r.reserve][:8]
            for field in r.plan:
                d = r.prepare(field, r.reserve, cuts)
                self.assertEqual(d.battlefields[0], field)
                self.assertEqual(Counter(d.main), Counter(r.deck.main)-Counter(cuts)+Counter(r.reserve))
                self.assertEqual((d.legend, d.champion, d.runes), (r.deck.legend, r.deck.champion, r.deck.runes))
                self.assertEqual(d, r.prepare(field, reversed(r.reserve), reversed(cuts)))

    def test_registration_multiplicity_and_exchange_rejections(self):
        r = registration("annie")
        for bad in [replace(r, reserve=r.reserve[:7]), replace(r, reserve=("Cleave",)*8),
                    replace(r, plan=r.plan[:2]), replace(r, reserve=("Defy",) + r.reserve[1:])]:
            with self.assertRaises(ValueError):
                bad.validate()
        for add, cut in [(["Gust"], []), ([], ["Cleave"]), (["Gust"], ["Gust"]),
                         (["Gust"]*2, ["Cleave"]*2), (["Gust"], [r.deck.champion]),
                         (["Gust"], ["Fury Rune"]), (["Defy"], ["Cleave"]),
                         ({"Gust": True}, ["Cleave"]), ({"Gust": -1}, []),
                         ({"Gust": 0}, []), ({"Gust": 1.0}, ["Cleave"])]:
            with self.assertRaises(ValueError):
                r.prepare(r.plan[0], add, cut)
        with self.assertRaises(ValueError):
            r.prepare("Sigil of the Storm")
        with self.assertRaises(ValueError):
            registration("unknown")

    def test_chosen_copy_and_other_copies_are_separate(self):
        r = registration("kaisa")
        with self.assertRaises(ValueError):
            r.prepare(r.plan[0], ["Time Warp"], [r.deck.champion])
        d = r.prepare(r.plan[0], [r.deck.champion], ["Cleave"])
        self.assertEqual(d.main.count(d.champion), 1)
        self.assertEqual(d.champion, r.deck.champion)


class MatchTests(unittest.TestCase):
    def test_simultaneous_fields_and_no_early_deal(self):
        a = Match(("masteryi","missfortune"), learn_fields=True)
        b = Match(a.names, learn_fields=True)
        rolls = {z: set() for z in range(2)}
        for seed in range(30):
            first = a.reset(seed)
            self.assertEqual(first, b.reset(seed))
            self.assertNotIn("seed", first)
            self.assertEqual(len(first["actions"]), 3)
            self.assertEqual(a.step(0)[0], b.step(2)[0])
            self.assertIsNone(a.duel)
            o = a.step(0)[0]
            b.step(0)
            self.assertEqual(o["fields"], ("Sigil of the Storm",)*2)
            self.assertEqual(a.chooser, b.chooser)
            self.assertIsNone(o["duel"])
            self.assertEqual(o["player"], o["chooser"])
            self.assertEqual([q["kind"] for q in o["actions"]], ["first","second"])
            rolls[a.chooser].add(seed)
        self.assertTrue(all(rolls.values()))

    def test_hidden_swaps_do_not_change_opponent_observation(self):
        a, b = opening(), opening()
        for m in (a, b):
            finish(m, 0)
            choose(m, "second")
        for _ in range(2):
            choose(a, "board_in", "Draven, Showboat")
            self.assertEqual({q["kind"] for q in a.observe()["actions"]}, {"board_out"})
            choose(a, "board_out", "Cleave")
        self.assertNotIn("Draven, Showboat", [q.get("card") for q in a.observe()["actions"]])
        choose(a, "board_in", "Gust")
        self.assertNotIn("Gust", [q.get("card") for q in a.observe()["actions"]])
        choose(a, "board_out", "Rebuke")
        self.assertNotIn("Rebuke", [q.get("card") for q in a.observe()["actions"]])
        self.assertEqual(choose(a, "board_done")[0], choose(b, "board_done")[0])
        for m in (a, b):
            choose(m, "board_done")
            choose(m, "battlefield")
        self.assertEqual(a.observe(), b.observe())
        for m in (a, b):
            choose(m, "battlefield")
            choose(m, "mulligan")
        self.assertEqual(a.observe(), b.observe())
        self.assertNotEqual(a.duel.game.decks[0], b.duel.game.decks[0])

    def test_three_game_match_choose_second_and_revert_swaps(self):
        m = opening(starter=1)
        self.assertEqual(m.fields, ["Zaun Warrens", "The Candlelit Sanctum"])
        deals = {m.deal}
        o, reward, done, cut, info = finish(m, 1)
        self.assertEqual((reward, done, cut), ((0.,0.), False, False))
        self.assertEqual(info, {"game_winner": 1, "winner": None})
        self.assertEqual((o["player"], o["phase"], o["score"]), (0, "start", (0,1)))
        choose(m, "second")
        self.assertEqual(m.starter, 1)
        for _ in range(8):
            m.step(1)  # add a copy
            m.step(0)  # remove a different one
        self.assertEqual(m.observe()["actions"], ({"kind": "board_done"},))
        for k in ("board_done", "board_done", "battlefield", "battlefield"):
            choose(m, k)
        self.assertEqual(m.fields, ["The Dreaming Tree", "Reaver's Row"])
        self.assertEqual(len(m.observe()["added"]), 0)  # actor is stable seat one
        self.assertEqual(m.outs[0].total(), 8)
        deals.add(m.deal)
        o = finish(m, 0)[0]
        self.assertEqual((o["player"],o["score"]), (1,(1,1)))
        choose(m, "first")
        self.assertEqual(m.observe()["added"], ())
        for k in ("board_done", "board_done", "battlefield", "battlefield"):
            choose(m, k)
        self.assertEqual(m.fields, ["The Arena's Greatest", "Zaun Warrens"])
        self.assertCountEqual(m.duel.game.decks[1].main, m.reg[0].deck.main)
        self.assertEqual(len(deals | {m.deal}), 3)
        o, reward, done, cut, _ = finish(m, 0)
        self.assertEqual((o["score"], reward, done, cut), ((2,1), (1.,-1.), True, False))
        self.assertEqual(m.available, [[], []])
        with self.assertRaises(RuntimeError):
            m.step(0)

    def test_fresh_setup_both_local_orders_and_sweep(self):
        for first in (0,1):
            m = opening(starter=first)
            for n in range(2):
                o = m.observe()
                self.assertEqual(o["player"], first ^ n)
                st = o["duel"]["state"]
                self.assertEqual(st["turn_player"], 0)
                self.assertIsNone(st["players"][1]["hand"])
                for s, pl in enumerate(st["players"]):
                    self.assertEqual((pl["hand_size"], pl["deck_size"], pl["rune_deck_size"]), (4,35,12))
                    self.assertEqual(pl["champion"], m.reg[o["player"] ^ s].deck.champion)
                self.assertEqual({len(a["cards"]) for a in o["actions"]}, {0,1,2})
                after = finish(m, 1)
                if n == 0:
                    choose(m, "second" if not first else "first")
                    for k in ("board_done", "board_done", "battlefield", "battlefield"):
                        choose(m, k)
            self.assertEqual((m.wins, len(m.history), m.winner), ([0,2], 2, 1))
            self.assertEqual(after[1:4], ((-1.,1.), True, False))

    def test_public_disclosures_are_stable_and_private_cards_stay_private(self):
        for first in (0,1):
            m = opening(starter=first)
            g = m.duel.game
            g.events.clear()
            hidden = tuple(g.players[1].hand)
            g.recycle(0, [])
            m._remember(g.events, m.current["state"])
            self.assertEqual(m.observe()["seen"], ((), ()))
            g.events.clear()
            g.reveal_hand(1)
            m._remember(g.events, m.current["state"])
            side = 1 - first
            self.assertEqual(m.observe()["last_hand_reveals"][side], (0, tuple(sorted(hidden))))
            self.assertCountEqual([n for _, p, _, n in m.observe()["reveals"] if p == side], hidden)
            o = finish(m, first)[0]
            self.assertEqual(o["last_hand_reveals"], (None,None))
            self.assertEqual(o["reveals"], ())
            self.assertTrue(set(hidden) <= set(o["prior_seen"][side]))
            self.assertEqual([n for _, p, k, n in o["history"][0].reveals
                              if k=="reveal_hand" and p==side], sorted(hidden))
            self.assertFalse(set(hidden) & set(o["prior_seen"][first]))

    def test_truncation_is_neither_win_nor_draw(self):
        m = opening(max_steps=1)
        for bad in (-1, True, len(m.observe()["actions"]), .5):
            with self.assertRaises(ValueError):
                m.step(bad)
        o, payoff, done, cut, info = m.step(0)
        self.assertEqual((payoff, done, cut, info), ((0.,0.), False, True, {"winner": None}))
        self.assertFalse(m.history or o["actions"] or m.winner is not None)
        with self.assertRaises(RuntimeError):
            m.step(0)

    def test_natural_games_reach_victory(self):
        m = Match(("masteryi","sett"), learn_fields=True, debug=True)
        rng = Random(333)
        for seed in (390, 391):
            o = m.reset(seed)
            while o["actions"]:
                o, _, done, cut, _ = m.step(rng.randrange(len(o["actions"])))
            self.assertTrue(done and not cut)
            self.assertEqual(max(m.wins), 2)
            for s in (0,1):
                self.assertEqual(len(set(g.fields[s] for g in m.history)), len(m.history))
            for g, h in zip(m.history, m.history[1:]):
                self.assertEqual(g.winner, 1-h.chooser)

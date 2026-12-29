"""Turn scheduling, scoring and draw regressions from the supplied RUP5 rules."""

from collections import Counter
import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.state import BASE, Action, Permanent


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.game = Duel((load_deck("kaisa"), load_deck("kaisa")), seed=38)
        self.seat = self.game.actor
        self.first = self.game.players[self.seat]
        self.last = self.game.players[1 - self.seat]
        self.game.fields[0].name = "Windswept Hillock"
        self.game.fields[1].name = "Bandle Tree"

    def take(self, kind, **params):
        self.game.apply(Action(kind, **params))

    def start(self):
        self.take("mulligan")
        self.take("mulligan")

    def unit(self, name="Legion Rearguard", field=BASE):
        uid = self.game.next_id
        self.game.next_id += 1
        u = Permanent(uid, name, self.seat, field, ready=True)
        self.game.units[uid] = u
        if field != BASE:
            self.game.fields[field].controller = self.seat
        return u

    def close(self):
        self.take("pass")
        self.take("pass")

    def test_setup_mulligan_and_channel(self):
        g = self.game
        self.assertEqual(g.turn, 0)
        for p in g.players:
            self.assertEqual((len(p.deck), len(p.hand), len(p.rune_deck)), (35, 4, 12))
        returned = tuple(sorted(self.first.hand[:2]))
        expected = self.first.hand[2:] + self.first.deck[-2:][::-1]
        with self.assertRaises(ValueError):
            self.take("mulligan", cards=tuple(self.first.hand[:3]))
        self.take("mulligan", cards=returned)
        self.assertEqual(self.first.hand, expected)
        self.assertCountEqual(self.first.deck[:2], returned)
        self.assertNotEqual(self.seat, g.actor)
        self.take("mulligan")
        self.assertEqual(g.turn, 1)
        self.assertEqual((len(self.first.hand), len(self.first.runes)), (5, 2))
        self.assertTrue(all(r.ready for r in self.first.runes))
        self.assertEqual((len(self.last.hand), len(self.last.runes)), (4, 0))
        self.take("end")
        self.assertEqual((len(self.last.hand), len(self.last.runes)), (5, 3))
        self.take("end")
        self.assertEqual((len(self.first.hand), len(self.first.runes)), (6, 4))
        for _ in range(12):
            self.take("end")
        self.assertEqual([len(p.runes) for p in g.players], [12, 12])
        g.check_invariants()

    def test_all_pools_and_modifiers_expire_but_only_turn_player_readies(self):
        self.start()
        u = self.unit()
        u.damage, u.modifier, u.assault, u.buff, u.ready = 1, 4, 3, True, False
        for p in self.game.players:
            p.energy = p.played = 1
            p.power["Fury"] = 1
            p.legend_ready = False
        self.take("end")
        self.assertEqual((u.damage, u.modifier, u.assault, u.buff), (0, 0, 0, True))
        self.assertFalse(u.ready or self.first.legend_ready)
        self.assertTrue(self.last.legend_ready)
        for p in self.game.players:
            self.assertEqual((p.energy, p.played, p.power.total()), (0, 0, 0))
        self.take("end")
        self.assertTrue(u.ready and self.first.legend_ready)

    def test_final_conquer_draws_and_triggers_then_second_field_wins(self):
        self.start()
        self.first.points = 7
        n = len(self.first.hand)
        kaisa = self.unit("Kai'Sa, Survivor")
        self.take("move", target=kaisa.id, destination=0)
        self.close()
        self.assertEqual(self.first.scored, {0})
        self.assertEqual(self.first.points, 7)
        self.assertEqual(len(self.first.hand), n + 1)
        self.assertEqual(self.game.chain[-1].name, kaisa.name)
        self.close()
        self.assertEqual(len(self.first.hand), n + 2)
        self.take("move", target=self.unit().id, destination=1)
        self.close()
        self.assertEqual(self.first.points, 8)
        self.assertEqual(self.game.winner, self.seat)
        self.assertEqual(self.game.legal_actions(), ())

    def test_hold_can_win_before_draw(self):
        self.start()
        self.first.points = 7
        holder = self.unit(field=1)
        holder.ready = False
        self.first.deck.clear()
        self.take("end")
        self.take("end")
        self.assertTrue(holder.ready)
        self.assertEqual(self.first.points, 8)
        self.assertFalse(self.last.points)
        self.assertEqual(self.game.winner, self.seat)

    def test_reconquer_after_hold_cannot_score_twice(self):
        self.start()
        u = self.unit(field=0)
        self.take("end")
        self.take("end")
        self.assertEqual(self.first.scored, {0})
        self.take("move", target=u.id, destination=BASE)
        self.assertIsNone(self.game.fields[0].controller)
        other = self.unit("Kai'Sa, Survivor")
        self.take("move", target=other.id, destination=0)
        self.close()
        self.assertFalse(self.game.chain)
        self.assertEqual(self.game.fields[0].controller, self.seat)
        self.assertEqual(self.first.points, 1)

    def test_both_climbs_raise_goal_and_ties_continue(self):
        self.start()
        for f in self.game.fields:
            f.name = "Aspirant's Climb"
        self.assertEqual(self.game.goal, 10)
        self.first.points = self.last.points = 10
        self.unit(field=1)
        self.take("end")
        self.assertIsNone(self.game.winner)
        self.take("end")
        self.assertEqual(self.game.winner, self.seat)
        self.assertEqual(self.first.points, 11)

    def test_burn_out_only_on_shortfall_and_completes_draw(self):
        self.start()
        self.first.deck = ["Cleave"]
        self.first.trash = ["Vengeance", "Noxus Hopeful", "Petty Officer"]
        expected = Counter(self.first.deck + self.first.trash)
        self.first.hand.clear()
        self.game.draw(self.seat, 1)
        self.assertEqual(self.last.points, 0)
        self.assertEqual(self.first.hand, ["Cleave"])
        self.game.draw(self.seat, 2)
        self.assertEqual(len(self.first.hand), 3)
        self.assertFalse(self.first.trash)
        self.assertEqual(Counter(self.first.hand + self.first.deck), expected)
        self.assertEqual(self.last.points, 1)
        self.assertIsNone(self.game.winner)

    def test_burn_out_win_checked_before_lethal_cleanup(self):
        # CR 323.1 precedes 323.4. The independent draw wins for the opponent.
        self.start()
        p = self.first
        p.deck.extend(p.hand)
        p.hand.clear()
        p.deck.remove("Legion Rearguard")
        self.unit(field=1)
        p.deck.remove("Void Seeker")
        p.hand.append("Void Seeker")
        p.energy = 3
        p.trash, p.deck = p.deck, []
        self.last.points = self.game.goal - 1
        self.game.apply(next(a for a in self.game.legal_actions() if a.card == "Void Seeker"))
        self.close()
        self.assertEqual(self.game.winner, 1 - self.seat)
        self.game.check_invariants()

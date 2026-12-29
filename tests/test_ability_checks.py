"""Origins abilities that change entry, movement, payment, or combat timing."""

import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.rules import might
from game.state import BASE, Action


class AbilityChecks(unittest.TestCase):
    def setUp(self):
        g = self.g = Duel((load_deck("leesin"), load_deck("kaisa")), seed=23)
        g.fields[0].name, g.fields[1].name = "Grove of the God-Willow", "Vilemaw's Lair"
        g.apply(Action("mulligan"))
        g.apply(Action("mulligan"))
        if g.actor != 0:
            g.apply(Action("end"))
        self.lee, self.kaisa = g.players
        for p in g.players:
            p.deck.extend(p.hand)
            p.hand.clear()
            p.rune_deck.extend(r.domain + " Rune" for r in p.runes)
            p.runes.clear()

    def place(self, seat, name, field=BASE):
        self.g.players[seat].deck.remove(name)
        if field != BASE:
            self.g.fields[field].controller = seat
        return self.g.enter(name, seat, field, ready=True)

    def give(self, seat, *names):
        p = self.g.players[seat]
        for name in names:
            p.deck.remove(name)
            p.hand.append(name)
        self.g.channel(seat, 12)

    def menu(self, kind, **attrs):
        return [a for a in self.g.legal_actions()
                if a.kind == kind and all(getattr(a, k) == v for k, v in attrs.items())]

    def take(self, kind, **attrs):
        action, = self.menu(kind, **attrs)
        self.g.apply(action)
        self.g.check_invariants()

    def passes(self):
        seat = self.g.actor
        self.take("pass")
        self.assertEqual(self.g.actor, 1 - seat)
        self.take("pass")

    def test_predator_contests_on_entry_and_malzahar_add_pays_deflect(self):
        # CR 170.11, 337.2, 430, 809. A closed chain allows only Reactions.
        g = self.g
        defender = self.place(1, "Legion Rearguard", 1)
        malzahar = self.place(1, "Malzahar, Fanatic")
        gear = self.place(1, "Energy Conduit")
        self.give(0, "Deadbloom Predator", "Discipline")
        self.kaisa.deck.remove("Hextech Ray")
        self.kaisa.hand.append("Hextech Ray")
        self.kaisa.legend_ready = False
        self.g.channel(1, 1)
        choices = self.menu("play", card="Deadbloom Predator")
        self.assertEqual({a.destination for a in choices}, {BASE, 1})
        self.take("play", card="Deadbloom Predator", destination=1)
        predator, = g._friendly(0)
        self.assertFalse(predator.ready)
        self.assertEqual((len(self.lee.runes), sum(r.ready for r in self.lee.runes)), (10, 4))
        self.assertEqual(self.lee.rune_deck, ["Body Rune", "Body Rune"])
        self.assertEqual((g.showdown.combat, g.showdown.focus, g.priority), (True, 0, 0))
        self.take("play", card="Discipline", target=predator.id)
        self.take("pass")
        self.assertEqual(g.priority, 1)
        self.assertFalse(self.menu("activate", card=malzahar.name))
        self.take("pass")
        self.assertEqual((g.showdown.focus, g.priority), (1, 1))
        self.assertFalse(self.menu("play", card="Hextech Ray", target=predator.id))
        self.assertEqual({a.target for a in self.menu("activate", card=malzahar.name)},
                         {defender.id, malzahar.id, gear.id})
        self.take("activate", target=gear.id)
        self.assertFalse(malzahar.ready)
        self.assertFalse(self.menu("activate", card=malzahar.name))
        self.assertEqual(self.kaisa.trash, [gear.name])
        self.assertEqual((g.showdown.focus, g.priority, g.chain), (1, 1, []))
        self.assertEqual(self.kaisa.power["Any"], 2)
        ray, = self.menu("play", card="Hextech Ray", target=predator.id)
        self.assertEqual((ray.cost.power, ray.cost.any_power), (1, 1))
        self.take("play", card="Hextech Ray", target=predator.id)
        self.assertEqual(self.kaisa.power.total(), 0)
        self.assertEqual([r.ready for r in self.kaisa.runes], [False])
        self.passes()
        self.assertEqual((predator.damage, g.showdown.focus), (3, 0))

    def test_malzahar_sacrifice_triggers_deathknell_after_immediate_add(self):
        attacker = self.place(0, "Stalwart Poro")
        malzahar = self.place(1, "Malzahar, Fanatic")
        sentry = self.place(1, "Watchful Sentry", 1)
        self.take("move", target=attacker.id, destination=1)
        self.take("pass")
        self.take("activate", card=malzahar.name, target=sentry.id)
        self.assertEqual([item.name for item in self.g.chain], [sentry.name])
        self.assertEqual(self.kaisa.power["Any"], 2)
        self.assertEqual(self.kaisa.hand, [])
        self.passes()
        self.assertEqual(len(self.kaisa.hand), 1)
        self.assertEqual((self.g.priority, self.g.showdown.focus), (1, 1))
        self.passes()
        self.assertEqual((self.g.fields[1].controller, self.lee.points), (0, 1))

    def test_malzahar_can_exhaust_then_kill_himself_as_cost(self):
        # CR 357.2, 405.1. Nonstandard costs may be paid in either order.
        malzahar = self.place(1, "Malzahar, Fanatic")
        self.take("end")
        self.take("activate", card=malzahar.name, target=malzahar.id)
        self.assertNotIn(malzahar.id, self.g.units)
        self.assertEqual(self.kaisa.trash, [malzahar.name])
        self.assertEqual(self.kaisa.power["Any"], 2)
        self.assertEqual((self.g.phase, self.g.priority), ("main", 1))

    def test_ganking_requires_a_buff_counter_not_temporary_might(self):
        bully = self.place(0, "Bilgewater Bully", 1)
        self.give(0, "Discipline")
        self.take("play", card="Discipline", target=bully.id)
        self.passes()
        self.assertEqual(might(self.g, bully), 8)
        self.assertFalse(self.menu("move", target=bully.id))
        self.take("activate", card=self.lee.legend, target=bully.id)
        self.assertFalse(bully.buff)
        self.passes()
        self.assertEqual(might(self.g, bully), 9)
        # Vilemaw's Lair still prevents a move to base.
        self.assertEqual([a.destination for a in self.menu("move", target=bully.id)], [0])
        self.take("move", target=bully.id, destination=0)
        self.assertFalse(bully.ready)
        self.passes()
        self.take("end")
        self.assertEqual(might(self.g, bully), 7)
        self.assertTrue(bully.buff)

    def test_stun_keeps_lethal_threshold_and_expires_after_combat_at_end_of_turn(self):
        # CR 424.1. Targeting a stunned unit again is allowed.
        attacker = self.place(0, "Stalwart Poro")
        defender = self.place(1, "Mega-Mech", 0)
        self.give(0, "Rune Prison", "Rune Prison")
        self.take("move", target=attacker.id, destination=0)
        for _ in range(2):
            self.take("play", card="Rune Prison", target=defender.id)
            self.passes()
            self.assertTrue(defender.stunned)
            self.assertEqual(might(self.g, defender), 8)
            self.take("pass")
        self.take("pass")
        self.take("assign", target=defender.id)
        totals = [e["amount"] for e in self.g.events if e["kind"] == "combat_total"]
        self.assertEqual(totals, [0])
        self.assertEqual((attacker.location, defender.location), (BASE, 0))
        self.assertEqual((attacker.damage, defender.damage), (0, 0))
        self.assertTrue(defender.stunned)
        self.assertEqual(self.g.fields[0].controller, 1)
        self.take("end")
        self.assertFalse(defender.stunned)

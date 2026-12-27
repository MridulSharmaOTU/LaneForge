"""Resource rulings for the supported Origins decks."""

from copy import deepcopy
import unittest

from game.payment import add, add_options, can_pay, pay
from game.state import Cost, Permanent, Player, Rune


def darius():
    return Player("Darius, Hand of Noxus", "Darius, Executioner")


def kaisa():
    return Player("Kai'Sa, Daughter of the Void", "Kai'Sa, Survivor")


def equip_gear(player, *names):
    for name in names:
        uid = len(player.gear) + 1
        player.gear[uid] = Permanent(uid, name, 0, ready=True)


class TestPayment(unittest.TestCase):
    def test_energy_then_power_from_same_rune(self):
        p = darius()
        p.runes = [Rune("Fury")]
        p.rune_deck = ["Order Rune"]
        cost = Cost(1, "Fury", 1)
        before = deepcopy(p)
        self.assertTrue(can_pay(p, cost))
        self.assertEqual(p, before)
        pay(p, cost)
        self.assertEqual(p.energy, 0)
        self.assertFalse(p.runes)
        self.assertEqual(p.rune_deck, ["Fury Rune", "Order Rune"])

    def test_no_double_spend_or_partial_payment(self):
        p = darius()
        p.runes = [Rune("Fury")]
        before = deepcopy(p)
        for cost in (Cost(2), Cost(1, "Fury", 1, 1), Cost(1, "Order", 1), Cost(-1)):
            with self.subTest(cost=cost):
                self.assertFalse(can_pay(p, cost))
                with self.assertRaises(ValueError):
                    pay(p, cost)
                self.assertEqual(p, before)

    def test_explicit_recycling_prioritizes_exhausted_and_does_not_float_energy(self):
        p = darius()
        p.runes = [Rune("Fury"), Rune("Fury", ready=False)]
        self.assertEqual(list(add_options(p)), [("energy", "Fury Rune"), ("power", "Fury Rune")])
        add(p, "power", "Fury Rune")
        self.assertEqual(p.runes, [Rune("Fury")])
        add(p, "power", "Fury Rune")
        self.assertEqual(p.power["Fury"], 2)
        self.assertEqual(p.energy, 0)
        self.assertFalse(list(add_options(p)))

    def test_manual_energy_can_precede_recycling(self):
        p = darius()
        p.runes = [Rune("Order")]
        add(p, "energy", "Order Rune")
        self.assertEqual(list(add_options(p)), [("power", "Order Rune")])
        self.assertFalse(can_pay(p, Cost(2)))
        add(p, "power", "Order Rune")
        pay(p, Cost(1, "Order", 1))
        self.assertEqual((p.energy, p.power.total()), (0, 0))

    def test_darius_requires_another_finalized_card(self):
        p = darius()
        self.assertFalse(can_pay(p, Cost(1)))
        with self.assertRaises(ValueError):
            add(p, "energy", p.legend)
        p.played = 1
        self.assertEqual(list(add_options(p)), [("energy", p.legend)])
        self.assertTrue(can_pay(p, Cost(1)))
        add(p, "energy", p.legend)
        pay(p, Cost(1))
        self.assertFalse(p.legend_ready)
        self.assertFalse(can_pay(p, Cost(1)))

    def test_kaisa_floated_power_only_for_spells_including_deflect(self):
        p = kaisa()
        self.assertFalse(can_pay(p, Cost(any_power=1)))  # Hiding
        self.assertFalse(can_pay(p, Cost(domain="Fury", power=1)))  # Accelerate
        self.assertTrue(can_pay(p, Cost(domain="Mind", power=1, spell=True)))
        add(p, "power", p.legend)
        self.assertFalse(p.legend_ready)
        self.assertEqual(p.power["Spell"], 1)
        self.assertFalse(can_pay(p, Cost(any_power=1)))  # Iron Ballista
        self.assertFalse(can_pay(p, Cost(domain="Fury", power=1, any_power=1, spell=True)))
        p.runes = [Rune("Mind", ready=False)]
        pay(p, Cost(domain="Fury", power=1, any_power=1, spell=True))
        self.assertFalse(p.runes)
        self.assertEqual(p.power.total(), 0)

    def test_generate_only_supported_gear_abilities(self):
        p = kaisa()
        equip_gear(p, "Energy Conduit", "Seal of Rage", "Seal of Insight", "Iron Ballista")
        for source in ("Energy Conduit", "Seal of Rage", "Seal of Insight", p.legend):
            add(p, "energy" if source == "Energy Conduit" else "power", source)
        self.assertFalse(list(add_options(p)))
        self.assertEqual(p.energy, 1)
        self.assertEqual(p.power, {"Fury": 1, "Mind": 1, "Spell": 1})
        self.assertTrue(p.gear[4].ready)
        before = deepcopy(p)
        for action in (("power", "Iron Ballista"), ("energy", p.legend), ("power", "Seal of Rage")):
            with self.assertRaises(ValueError):
                add(p, *action)
            self.assertEqual(p, before)

    def test_pools_then_gear_and_legend_before_runes(self):
        p = darius()
        p.runes = [Rune("Order")]
        p.played = 1
        p.energy = 1
        p.power["Order"] = 1
        equip_gear(p, "Seal of Unity")
        pay(p, Cost(1, "Order", 1))
        self.assertTrue(p.legend_ready and p.gear[1].ready)
        pay(p, Cost(1, "Order", 1))
        self.assertFalse(p.legend_ready)
        self.assertFalse(p.gear[1].ready)
        self.assertEqual(p.runes, [Rune("Order")])
        pay(p, Cost(any_power=1))
        # Recycling alone pays Power. An energy-free play must not
        # automatically activate the rune's separate energy ability.
        self.assertEqual(p.energy, 0)
        self.assertFalse(p.runes)

    def test_conduit_and_spell_power_without_recycling(self):
        p = kaisa()
        p.runes = [Rune("Fury")]
        equip_gear(p, "Energy Conduit", "Seal of Rage")
        pay(p, Cost(1, "Mind", 1, 1, spell=True))
        self.assertEqual(p.runes, [Rune("Fury")])
        self.assertFalse(p.legend_ready)
        self.assertFalse(any(g.ready for g in p.gear.values()))

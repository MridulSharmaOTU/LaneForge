"""Origins rulings exercised through the same legal menu as a policy."""

from dataclasses import replace
import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.rules import might
from game.state import BASE, Action, Permanent, Rune


class CardTests(unittest.TestCase):
    def setUp(self):
        self.game = Duel((load_deck("darius"), load_deck("kaisa")), seed=1)
        self.game.apply(Action("mulligan"))
        self.game.apply(Action("mulligan"))
        if self.game.turn_player == 1:
            self.game.apply(Action("end"))
        self.darius, self.kaisa = self.game.players
        for player in self.game.players:
            player.hand.clear()
            player.runes.clear()
        self.game.fields[0].name = "Windswept Hillock"
        self.game.fields[1].name = "Bandle Tree"

    def unit(self, name, owner, field=BASE):
        obj = Permanent(self.game.next_id, name, owner, field)
        self.game.next_id += 1
        self.game.units[obj.id] = obj
        if field != BASE:
            self.game.fields[field].controller = owner
        return obj

    def options(self, card, kind="play", **attrs):
        return [
            a for a in self.game.legal_actions()
            if a.card == card and a.kind == kind
            and all(getattr(a, key) == value for key, value in attrs.items())
        ]

    def choose(self, card, kind="play", **attrs):
        matches = self.options(card, kind, **attrs)
        self.assertEqual(len(matches), 1, (card, attrs, matches))
        self.game.apply(matches[0])

    def resolve_top(self):
        self.assertTrue(self.game.chain)
        self.game.apply(Action("pass"))
        self.game.apply(Action("pass"))

    def test_accelerate_needs_extra_energy_and_matching_power(self):
        self.darius.hand = ["Legion Rearguard"]
        self.darius.runes = [Rune("Order") for _ in range(3)]
        self.assertFalse(self.options("Legion Rearguard", accelerate=True))
        self.darius.runes[0] = Rune("Fury", ready=False)
        self.assertFalse(self.options("Legion Rearguard", accelerate=True))
        self.darius.runes[0].ready = True
        self.choose("Legion Rearguard", accelerate=True)
        self.assertFalse(self.game.chain)
        self.assertTrue(next(iter(self.game.units.values())).ready)
        self.assertEqual(self.darius.runes, [Rune("Order", ready=False)] * 2)
        self.assertEqual(self.darius.rune_deck[0], "Fury Rune")

    def test_legion_discount_and_legend_after_first_card(self):
        self.darius.hand = ["Trifarian Gloryseeker", "Noxus Hopeful"]
        self.darius.runes = [Rune("Order") for _ in range(3)]
        self.assertFalse(self.options("Noxus Hopeful"))
        self.choose("Trifarian Gloryseeker")
        self.assertFalse(self.game.chain)
        self.assertFalse(next(iter(self.game.units.values())).buff)
        self.assertEqual(self.options("Noxus Hopeful")[0].cost.energy, 2)
        self.choose("Noxus Hopeful")  # Last ready rune and Darius's Add
        self.assertFalse(self.darius.legend_ready)
        self.assertEqual(self.darius.played, 2)
        self.game.apply(Action("end"))
        self.assertEqual(self.darius.played, 0)

    def test_legion_play_triggers_go_on_the_chain_after_entry(self):
        self.darius.hand = ["Daring Poro", "Trifarian Gloryseeker"]
        self.darius.runes = [Rune("Order") for _ in range(6)] + [Rune("Fury") for _ in range(4)]
        self.choose("Daring Poro")
        self.choose("Trifarian Gloryseeker")
        seeker = self.game.units[self.game.next_id - 1]
        self.assertFalse(seeker.buff)
        self.resolve_top()
        self.assertTrue(seeker.buff)
        self.choose("Darius, Executioner", source="champion")
        self.assertIsNone(self.darius.champion)
        darius = self.game.units[self.game.next_id - 1]
        self.assertFalse(darius.ready)
        self.assertEqual(might(self.game, seeker), 4)  # Printed 2, buff, Darius
        self.resolve_top()
        self.assertTrue(darius.ready)
        self.assertEqual(might(self.game, darius), 6)  # Only other allies get +1

    def test_deflect_tax_depends_on_controller_and_destination_of_target(self):
        self.darius.hand = ["Hextech Ray"]
        self.darius.runes = [Rune("Fury")]
        self.unit("Legion Rearguard", 1)  # Base is outside Ray's range
        ally = self.unit("Pouty Poro", 0, 0)
        foe = self.unit("Pouty Poro", 1, 1)
        ray, = self.options("Hextech Ray")
        self.assertEqual(ray.target, ally.id)
        with self.assertRaises(ValueError):
            self.game.apply(replace(ray, target=foe.id))
        self.assertTrue(self.darius.runes[0].ready)
        self.assertEqual(self.darius.hand, ["Hextech Ray"])
        self.darius.runes.append(Rune("Order", ready=False))
        self.choose("Hextech Ray", target=foe.id)
        self.assertFalse(self.darius.runes)
        self.resolve_top()
        self.assertIn(ally.id, self.game.units)
        self.assertNotIn(foe.id, self.game.units)

    def test_reaction_unit_resolves_immediately_without_new_targets_or_windows(self):
        self.darius.runes = [Rune("Order") for _ in range(6)] + [Rune("Fury")]
        self.darius.hand = ["Vengeance", "Shen, Kinkou", "Cleave", "Seal of Unity"]
        self.unit("Daring Poro", 0, 0)
        enemy = self.unit("Legion Rearguard", 1, 1)
        self.choose("Vengeance", target=enemy.id)
        self.assertFalse(self.options("Cleave"))  # Action, not Reaction
        self.assertFalse(self.options("Seal of Unity"))  # Only its ability has Reaction
        self.assertEqual({a.destination for a in self.options("Shen, Kinkou")}, {BASE, 0})
        self.choose("Shen, Kinkou", destination=0)
        self.assertEqual(self.game.units[self.game.next_id - 1].name, "Shen, Kinkou")
        self.assertEqual([item.name for item in self.game.chain], ["Vengeance"])
        self.resolve_top()
        self.assertNotIn(enemy.id, self.game.units)

    def test_void_seeker_still_draws_after_reaction_kills_its_target(self):
        # CR 359.3.e.5. Losing the target leaves the independent draw intact.
        self.darius.hand = ["Void Seeker"]
        self.darius.runes = [Rune("Fury") for _ in range(3)]
        self.kaisa.hand = ["Stupefy"]
        self.kaisa.runes = [Rune("Mind")]
        enemy = self.unit("Legion Rearguard", 1, 1)
        enemy.damage = 1
        self.choose("Void Seeker")
        self.game.apply(Action("pass"))
        self.choose("Stupefy", target=enemy.id)
        self.resolve_top()
        self.assertNotIn(enemy.id, self.game.units)
        self.assertEqual(len(self.kaisa.hand), 1)
        self.assertEqual(self.game.actor, 0)
        self.resolve_top()
        self.assertEqual(len(self.darius.hand), 1)
        self.assertIn("Void Seeker", self.darius.trash)

    def test_explicit_add_pauses_the_chain_and_preserves_priority(self):
        # CR 430.2.a. The reacting player still has priority after using Kai'Sa.
        self.game.manual_add = True
        self.darius.hand = ["Cleave"]
        self.darius.runes = [Rune("Fury")]
        poro = self.unit("Daring Poro", 0)
        self.kaisa.hand = ["Smoke Screen"]
        self.kaisa.runes = [Rune("Fury"), Rune("Fury")]
        self.choose("Cleave")
        self.game.apply(Action("pass"))
        self.choose(self.kaisa.legend, "add", source="power")
        self.assertEqual(self.game.actor, 1)
        self.assertFalse(self.kaisa.legend_ready)
        self.assertEqual([item.name for item in self.game.chain], ["Cleave"])
        self.choose("Smoke Screen")
        self.resolve_top()
        self.assertEqual(might(self.game, poro), 1)
        self.assertEqual(self.kaisa.power.total(), 0)
        self.assertEqual(len(self.kaisa.runes), 2)
        self.resolve_top()
        self.assertEqual(poro.assault, 3)
        self.game.apply(Action("end"))
        self.assertEqual((might(self.game, poro), poro.assault), (2, 0))

    def test_magma_wurm_readies_other_entries_and_yordle_draw_uses_chain(self):
        self.game.apply(Action("end"))
        self.kaisa.hand = ["Magma Wurm", "Lecturing Yordle"]
        self.kaisa.runes = [Rune("Fury") for _ in range(6)] + [Rune("Mind") for _ in range(5)]
        self.choose("Magma Wurm")
        self.assertFalse(self.game.units[self.game.next_id - 1].ready)
        self.choose("Lecturing Yordle")
        self.assertTrue(self.game.units[self.game.next_id - 1].ready)
        self.assertFalse(self.kaisa.hand)
        self.resolve_top()
        self.assertEqual(len(self.kaisa.hand), 1)

    def test_iron_ballista_exhaust_and_bonus_damage(self):
        self.game.fields[0].name = "Void Gate"
        self.darius.hand = ["Iron Ballista"]
        self.darius.runes = [Rune("Fury") for _ in range(3)]
        # Only activating the gear targets. Playing it needs no unit in play.
        self.choose("Iron Ballista")
        enemy = self.unit("Mega-Mech", 1, 0)
        self.assertFalse(self.options("Iron Ballista", "activate"))
        self.game.apply(Action("end"))
        self.game.apply(Action("end"))
        self.choose("Iron Ballista", "activate", target=enemy.id)
        self.assertFalse(next(iter(self.darius.gear.values())).ready)
        self.assertEqual(enemy.damage, 0)
        self.resolve_top()
        self.assertEqual(enemy.damage, 3)
        self.assertFalse(self.options("Iron Ballista", "activate"))

    def test_thermo_beam_kills_gear_on_both_sides(self):
        self.darius.hand = ["Seal of Unity", "Thermo Beam"]
        self.darius.runes = [Rune("Order")] + [Rune("Fury") for _ in range(5)]
        self.choose("Seal of Unity")
        self.game.apply(Action("end"))
        self.kaisa.hand = ["Energy Conduit"]
        self.kaisa.runes = [Rune("Mind") for _ in range(3)]
        self.choose("Energy Conduit")
        self.game.apply(Action("end"))
        self.choose("Thermo Beam")
        self.resolve_top()
        self.assertFalse(self.darius.gear or self.kaisa.gear)
        self.assertIn("Seal of Unity", self.darius.trash)
        self.assertIn("Energy Conduit", self.kaisa.trash)

    def test_deathknell_draws_only_after_its_own_chain_item_resolves(self):
        self.darius.hand = ["Hextech Ray"]
        self.darius.runes = [Rune("Fury")]
        self.unit("Watchful Sentry", 1, 1)
        self.choose("Hextech Ray")
        self.resolve_top()
        self.assertIn("Watchful Sentry", self.kaisa.trash)
        self.assertFalse(self.kaisa.hand)
        self.assertEqual(self.game.actor, 1)
        self.resolve_top()
        self.assertEqual(len(self.kaisa.hand), 1)

    def test_hidden_cost_capacity_delay_and_loss_of_control(self):
        self.game.apply(Action("end"))
        holder = self.unit("Legion Rearguard", 1, 1)
        self.kaisa.hand = ["Consult the Past"] * 3
        self.kaisa.runes.clear()
        # Kai'Sa's spell-only power cannot pay for Hide.
        self.assertFalse(self.options("Consult the Past", "hide"))
        self.kaisa.runes = [Rune("Mind") for _ in range(3)]
        for _ in range(2):
            self.choose("Consult the Past", "hide", destination=1)
        self.assertFalse(self.options("Consult the Past", "hide"))
        self.assertFalse(self.options("Consult the Past", source="hidden"))
        self.assertEqual(self.kaisa.played, 0)
        self.assertFalse(self.game.chain)
        self.game.apply(Action("end"))
        self.darius.hand = ["Vengeance"]
        self.darius.runes = [Rune("Order") for _ in range(4)]
        self.choose("Vengeance", target=holder.id)
        self.game.apply(Action("pass"))
        self.choose("Consult the Past", source="hidden")
        self.resolve_top()
        self.assertEqual(len(self.kaisa.hand), 3)
        self.assertEqual(len(self.game.fields[1].hidden), 1)
        self.resolve_top()
        self.assertIsNone(self.game.fields[1].controller)
        self.assertFalse(self.game.fields[1].hidden)
        self.assertEqual(self.kaisa.trash.count("Consult the Past"), 2)


if __name__ == "__main__":
    unittest.main()

"""Duel decisions through movement, showdown, assignment and cleanup (CR 144, 341, 461)."""

import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.rules import might
from game.state import BASE, Action, Permanent, Rune


class CombatTests(unittest.TestCase):
    def setUp(self):
        self.game = Duel((load_deck("darius"), load_deck("kaisa")), seed=1)
        self.game.apply(Action("mulligan"))
        self.game.apply(Action("mulligan"))
        if self.game.actor != 0:
            self.game.apply(Action("end"))
        self.game.fields[0].name = "Windswept Hillock"
        self.game.fields[1].name = "Vilemaw's Lair"
        # Reset the random draws for controlled scenarios. Keep every card
        # accounted for so the simulator can check conservation at each step.
        for p in self.game.players:
            p.deck.extend(p.hand)
            p.hand.clear()
            p.rune_deck.extend(f"{r.domain} Rune" for r in p.runes)
            p.runes.clear()

    def unit(self, name, seat, field=BASE, *, damage=0, ready=True):
        p = self.game.players[seat]
        if p.champion == name:
            p.champion = None
        else:
            p.deck.remove(name)
        obj = Permanent(self.game.next_id, name, seat, field, ready=ready, damage=damage)
        self.game.units[obj.id] = obj
        self.game.next_id += 1
        if field != BASE:
            self.game.fields[field].controller = seat
        return obj

    def give(self, seat, card, domain, count):
        p = self.game.players[seat]
        p.deck.remove(card)
        p.hand.append(card)
        for _ in range(count):
            p.rune_deck.remove(f"{domain} Rune")
            p.runes.append(Rune(domain, uid=self.game.next_rune_id))
            self.game.next_rune_id += 1

    def take(self, kind, **attrs):
        choices = [a for a in self.game.legal_actions()
                   if a.kind == kind and all(getattr(a, k) == v for k, v in attrs.items())]
        self.assertEqual(len(choices), 1, (kind, attrs, self.game.legal_actions()))
        self.game.apply(choices[0])
        self.game.check_invariants()

    def both_pass(self):
        self.take("pass")
        self.take("pass")

    def test_mixed_origin_group_commits_one_move_to_one_field(self):
        first = self.unit("Blazing Scorcher", 0)
        ganker = self.unit("Daring Poro", 0, 0)
        reserve = self.unit("Captain Farron", 0)
        self.unit("Petty Officer", 0, ready=False)
        self.unit("Noxus Hopeful", 1, 1)
        self.take("move", target=first.id, destination=1)
        self.assertEqual(set(self.game.legal_actions()), {
            Action("commit", destination=1),
            Action("join", target=ganker.id, destination=1),
            Action("join", target=reserve.id, destination=1),
        })
        self.take("join", target=ganker.id)
        self.assertTrue(first.ready and ganker.ready)
        self.assertEqual((first.location, ganker.location), (BASE, 0))
        self.take("commit")
        self.assertFalse(first.ready or ganker.ready)
        self.assertEqual((first.location, ganker.location), (1, 1))
        self.assertIsNone(self.game.fields[0].controller)
        self.assertTrue(reserve.ready)
        self.assertTrue(self.game.showdown.combat)
        self.assertEqual(self.game.actor, 0)
        self.assertFalse(any(a.kind == "move" for a in self.game.legal_actions()))

    def test_ganking_lair_and_reinforcing_a_controlled_field(self):
        ganker = self.unit("Daring Poro", 0, 0)
        locked = self.unit("Legion Rearguard", 0, 1)
        reinforcement = self.unit("Vanguard Sergeant", 0)
        moves = {(a.target, a.destination) for a in self.game.legal_actions() if a.kind == "move"}
        self.assertEqual(moves, {(ganker.id, BASE), (ganker.id, 1),
                                 (reinforcement.id, 0), (reinforcement.id, 1)})
        with self.assertRaises(ValueError):
            self.game.apply(Action("move", target=locked.id, destination=BASE))
        self.assertTrue(locked.ready)
        self.take("move", target=reinforcement.id, destination=1)
        self.assertEqual(self.game.phase, "main")
        self.assertEqual(self.game.players[0].points, 0)
        self.assertEqual(reinforcement.location, 1)

    def test_noncombat_showdown_neither_assigns_assault_nor_heals(self):
        poro = self.unit("Daring Poro", 0)
        bystander = self.unit("Noxus Hopeful", 1, 0, damage=2)
        self.take("move", target=poro.id, destination=1)
        self.assertFalse(self.game.showdown.combat)
        self.assertIsNone(self.game.fields[1].controller)
        self.assertEqual(might(self.game, poro), 2)
        self.both_pass()
        self.assertEqual(self.game.fields[1].controller, 0)
        self.assertEqual(bystander.damage, 2)
        self.assertEqual(self.game.phase, "main")

    def test_focus_rotates_only_when_the_entire_action_chain_closes(self):
        poro = self.unit("Daring Poro", 0)
        self.unit("Noxus Hopeful", 1, 1)
        self.give(0, "Cleave", "Fury", 1)
        self.give(1, "Stupefy", "Mind", 1)
        self.take("move", target=poro.id, destination=1)
        self.assertEqual(might(self.game, poro), 3)
        self.take("play", card="Cleave", target=poro.id)
        self.assertEqual(self.game.actor, 0)
        self.take("pass")
        self.take("play", card="Stupefy", target=poro.id)
        self.assertEqual(self.game.actor, 1)
        self.assertEqual(self.game.showdown.focus, 0)
        self.both_pass()
        self.assertEqual(might(self.game, poro), 2)
        self.assertEqual([item.name for item in self.game.chain], ["Cleave"])
        self.assertEqual(self.game.actor, 0)
        self.both_pass()
        self.assertEqual(might(self.game, poro), 5)
        self.assertEqual(self.game.phase, "showdown")
        self.assertEqual((self.game.actor, self.game.showdown.focus), (1, 1))

    def test_add_keeps_actor_but_interrupts_consecutive_passes(self):
        # CR 339.1, 348, 430.2.a. Exercise both Focus and chain Priority.
        self.game.manual_add = True
        poro = self.unit("Daring Poro", 0)
        self.give(0, "Cleave", "Fury", 1)
        self.give(1, "Stupefy", "Mind", 2)
        self.take("move", target=poro.id, destination=1)
        self.take("pass")
        self.take("add", card="Mind Rune", source="energy", rune_uid=self.game.players[1].runes[0].uid)
        self.assertEqual(self.game.actor, 1)
        self.take("pass")
        self.assertEqual(self.game.phase, "showdown")
        self.assertEqual(self.game.actor, 0)
        self.take("play", card="Cleave", target=poro.id)
        self.take("pass")
        self.take("add", card="Mind Rune", source="energy")
        self.assertEqual(self.game.actor, 1)
        self.take("pass")
        self.assertEqual(self.game.phase, "chain")
        self.assertEqual(self.game.actor, 0)
        self.take("pass")
        self.assertEqual(self.game.phase, "showdown")
        self.assertEqual(self.game.actor, 1)

    def test_multiple_tanks_before_other_units_and_simultaneous_damage(self):
        attacker = self.unit("Blazing Scorcher", 0)
        tanks = [self.unit("Lecturing Yordle", 1, 1) for _ in range(2)]
        other = self.unit("Noxus Hopeful", 1, 1)
        bystander = self.unit("Mega-Mech", 1, 0, damage=2)
        self.take("move", target=attacker.id, destination=1)
        self.both_pass()
        self.assertEqual(self.game.actor, 0)
        self.assertEqual(self.game.showdown.remaining, 5)
        self.assertEqual({a.target for a in self.game.legal_actions()}, {t.id for t in tanks})
        with self.assertRaises(ValueError):
            self.game.apply(Action("assign", target=other.id))
        self.take("assign", target=tanks[1].id)
        self.assertEqual(self.game.legal_actions(), (Action("assign", target=tanks[0].id),))
        self.take("assign", target=tanks[0].id)
        self.assertEqual(self.game.showdown.remaining, 1)
        self.take("assign", target=other.id)
        self.assertEqual(self.game.actor, 1)
        self.assertEqual(self.game.showdown.remaining, 8)  # Both Tanks still contribute.
        self.assertEqual([t.damage for t in tanks], [0, 0])
        self.take("assign", target=attacker.id)
        self.assertEqual(set(self.game.units), {other.id, bystander.id})
        self.assertEqual((other.damage, bystander.damage), (0, 0))
        self.assertEqual(self.game.fields[1].controller, 1)
        self.assertEqual(self.game.players[1].points, 0)

    def test_assignment_counts_prior_damage_and_reserves_excess_for_last(self):
        attacker = self.unit("Blazing Scorcher", 0)
        first = self.unit("Noxus Hopeful", 1, 1, damage=2)
        last = self.unit("Legion Rearguard", 1, 1)
        self.take("move", target=attacker.id, destination=1)
        self.both_pass()
        self.take("assign", target=first.id)
        self.assertEqual(self.game.showdown.remaining, 3)
        self.take("assign", target=last.id)
        self.assertEqual(self.game.showdown.assigned, {first.id: 2, last.id: 3})
        self.assertEqual(self.game.showdown.remaining, 6)
        self.take("assign", target=attacker.id)
        self.assertFalse(self.game.units)
        self.assertIsNone(self.game.fields[1].controller)

    def test_combat_heals_survivor_before_rechecking_lost_assault(self):
        # CR 468.1. Captain and the Mech die simultaneously. Losing the
        # Captain's aura must not kill the Poro before the special cleanup heals it.
        captain = self.unit("Captain Farron", 0)
        poro = self.unit("Daring Poro", 0)
        mech = self.unit("Mega-Mech", 1, 1)
        self.take("move", target=captain.id, destination=1)
        self.take("join", target=poro.id)
        self.assertEqual(might(self.game, poro), 4)
        self.both_pass()
        self.take("assign", target=mech.id)
        self.take("assign", target=captain.id)
        self.assertEqual(self.game.showdown.remaining, 3)
        self.take("assign", target=poro.id)
        self.assertEqual(set(self.game.units), {poro.id})
        self.assertEqual((might(self.game, poro), poro.damage), (2, 0))
        self.assertEqual(self.game.fields[1].controller, 0)
        self.assertEqual(self.game.players[0].points, 1)

    def test_defender_retains_control_and_can_play_shen_after_last_defender_dies(self):
        self.take("end")
        attacker = self.unit("Blazing Scorcher", 1)
        original = self.unit("Legion Rearguard", 0, 1)
        self.give(1, "Hextech Ray", "Fury", 1)
        self.give(0, "Shen, Kinkou", "Order", 3)
        self.take("move", target=attacker.id, destination=1)
        self.take("play", card="Hextech Ray", target=original.id)
        self.both_pass()
        self.assertNotIn(original.id, self.game.units)
        self.assertEqual(self.game.fields[1].controller, 0)
        self.take("play", card="Shen, Kinkou", destination=1)
        shen = self.game.units[self.game.next_id - 1]
        self.assertEqual(might(self.game, shen), 5)
        self.assertFalse(shen.ready)
        self.assertEqual(self.game.actor, 1)
        self.both_pass()
        self.take("assign", target=shen.id)
        self.take("assign", target=attacker.id)
        self.assertFalse(self.game.units)
        self.assertIsNone(self.game.fields[1].controller)

    def test_recall_ignores_move_restriction_and_preserves_exhaustion(self):
        # A snapshot decrease can leave 0 Might once a passive bonus is lost.
        # No damage is assigned. Both survive, so attackers are recalled.
        attacker = self.unit("Legion Rearguard", 0)
        defender = self.unit("Legion Rearguard", 1, 1)
        attacker.modifier = defender.modifier = -2
        self.take("move", target=attacker.id, destination=1)
        self.both_pass()
        self.assertEqual(self.game.phase, "main")
        self.assertEqual(attacker.location, BASE)
        self.assertFalse(attacker.ready)
        self.assertEqual(defender.location, 1)
        self.assertEqual(self.game.fields[1].controller, 1)

    def test_deathknell_stack_resolves_before_control_changes(self):
        scout = self.unit("Soaring Scout", 0)
        sentry = self.unit("Watchful Sentry", 1, 1)
        self.take("move", target=scout.id, destination=1)
        self.both_pass()
        self.take("assign", target=sentry.id)
        self.take("assign", target=scout.id)
        self.assertFalse(self.game.units)
        self.assertEqual([item.name for item in self.game.chain], [scout.name, sentry.name])
        self.assertEqual(self.game.actor, 1)
        self.assertEqual(self.game.fields[1].controller, 1)
        self.both_pass()
        self.assertEqual(len(self.game.players[1].hand), 1)
        self.assertEqual(self.game.actor, 0)
        self.assertEqual(self.game.fields[1].controller, 1)
        self.both_pass()
        rune, = self.game.players[0].runes
        self.assertFalse(rune.ready)
        self.assertIsNone(self.game.fields[1].controller)
        self.assertEqual(self.game.phase, "main")

    def test_reaction_to_deathknell_restages_combat_with_both_sides_present(self):
        self.take("end")
        attacker = self.unit("Noxus Hopeful", 1)
        scout = self.unit("Soaring Scout", 0, 1)
        self.give(0, "Shen, Kinkou", "Order", 3)
        self.take("move", target=attacker.id, destination=1)
        self.both_pass()
        self.take("assign", target=scout.id)
        self.take("assign", target=attacker.id)
        self.assertEqual(self.game.chain[-1].name, scout.name)
        self.take("play", card="Shen, Kinkou", destination=1)
        self.both_pass()
        self.assertEqual(self.game.phase, "showdown")
        self.assertEqual(self.game.actor, 1)
        self.assertTrue(self.game.showdown.combat)
        self.assertEqual(attacker.damage, 0)
        self.assertEqual(self.game.fields[1].controller, 0)

    def test_move_deathknell_resolves_before_attack_designation(self):
        # CR 323.11–12, 462. Moving one Darius removes an aura from the Scout.
        # The Poro retains the moving Darius' aura but has no Assault yet.
        moving = self.unit("Darius, Executioner", 0, 0)
        self.unit("Darius, Executioner", 0, 0)
        scout = self.unit("Soaring Scout", 0, 0, damage=2)
        poro = self.unit("Daring Poro", 0, 0, damage=2)
        self.unit("Noxus Hopeful", 1, 1)
        self.give(1, "Stupefy", "Mind", 1)
        self.take("move", target=moving.id, destination=1)
        self.take("join", target=poro.id)
        self.assertNotIn(scout.id, self.game.units)
        self.assertEqual(self.game.chain[-1].name, scout.name)
        self.assertIsNone(self.game.showdown)
        self.assertEqual(might(self.game, poro), 3)
        self.take("pass")
        self.take("play", card="Stupefy", target=poro.id)
        self.both_pass()
        self.assertNotIn(poro.id, self.game.units)
        self.both_pass()
        self.assertTrue(self.game.showdown.combat)
        self.assertEqual(self.game.actor, 0)

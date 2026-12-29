"""Adversarial Duel sequences, with each action selected from a fresh legal menu."""

import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.rules import might
from game.state import BASE, Action, Permanent


class ShowdownAudit(unittest.TestCase):
    def setUp(self):
        self.prepare("darius", "kaisa", "Windswept Hillock", "Bandle Tree")
        self.darius, self.kaisa = self.g.players

    def prepare(self, first, second, left, right):
        g = self.g = Duel((load_deck(first), load_deck(second)), seed=23)
        g.fields[0].name, g.fields[1].name = left, right
        g.apply(Action("mulligan"))
        g.apply(Action("mulligan"))
        while g.turn < 3 or g.actor != 0:
            g.apply(Action("end"))
        # Move cards out of real decks for each fixture. Even constructed
        # positions must conserve every card and pass all state checks.
        for p in g.players:
            p.deck.extend(p.hand)
            p.hand.clear()
            p.rune_deck.extend(r.domain + " Rune" for r in p.runes)
            p.runes.clear()

    def unit(self, seat, name, field=BASE, *, damage=0):
        g = self.g
        g.players[seat].deck.remove(name)
        u = Permanent(g.next_id, name, seat, field, ready=True, damage=damage)
        g.units[u.id] = u
        g.next_id += 1
        if field != BASE:
            g.fields[field].controller = seat
        return u

    def give(self, seat, energy, *cards):
        p = self.g.players[seat]
        for card in cards:
            p.deck.remove(card)
            p.hand.append(card)
        self.g.channel(seat, energy)

    def hide(self, seat, name, field=1):
        self.assertEqual(self.g.fields[field].controller, seat)
        self.g.players[seat].deck.remove(name)
        self.g.fields[field].hidden.append((name, self.g.turn - 1))

    def options(self, kind, **attrs):
        return [a for a in self.g.legal_actions() if a.kind == kind
                and all(getattr(a, key) == value for key, value in attrs.items())]

    def take(self, kind, **attrs):
        matches = self.options(kind, **attrs)
        self.assertEqual(len(matches), 1, (kind, attrs, self.g.legal_actions()))
        self.g.apply(matches[0])
        self.g.check_invariants()

    def two_passes(self):
        seat = self.g.actor
        self.take("pass")
        self.assertEqual(self.g.actor, 1 - seat)
        self.take("pass")

    def results(self):
        return [(e["field"], e["player"]) for e in self.g.events if e["kind"] == "combat_result"]

    def test_after_instant_reaction_priority_returns_to_existing_top(self):
        # CR 337.2, 340.4. A Reaction unit resolves immediately. Its timing
        # doesn't transfer Focus, remove the underlying spell, or end a chain.
        attacker = self.unit(0, "Blazing Scorcher")
        self.unit(1, "Noxus Hopeful", 1)
        self.give(0, 12, "Cleave", "Shen, Kinkou", "Vengeance", "Iron Ballista")
        self.give(1, 12, "Falling Comet", "Stupefy")
        ordinary, = self.options("play", card="Vengeance", target=attacker.id)
        self.take("move", target=attacker.id, destination=1)
        self.assertTrue(self.options("play", card="Cleave"))
        self.assertFalse(self.options("play", card="Iron Ballista"))
        with self.assertRaises(ValueError):
            self.g.apply(ordinary)
        self.take("pass")
        self.assertEqual(self.g.showdown.focus, 1)
        self.take("play", card="Falling Comet", target=attacker.id)
        self.assertEqual(self.g.actor, 1)
        self.assertTrue(self.options("play", card="Stupefy"))
        self.take("pass")
        self.assertEqual(self.g.showdown.focus, 1)
        self.assertEqual({a.card for a in self.options("play")}, {"Shen, Kinkou"})
        self.take("play", card="Shen, Kinkou", destination=BASE)
        self.assertFalse(self.g.passed_priority)
        self.assertEqual((self.g.actor, self.g.showdown.focus), (1, 1))
        self.assertEqual([i.name for i in self.g.chain], ["Falling Comet"])
        self.assertIn(attacker.id, self.g.units)
        self.two_passes()
        self.assertNotIn(attacker.id, self.g.units)
        self.assertEqual((self.g.actor, self.g.showdown.focus), (0, 0))
        self.assertEqual(self.g.phase, "showdown")
        self.two_passes()
        self.assertEqual(self.results(), [(1, 1)])
        self.assertEqual((self.darius.points, self.kaisa.points), (0, 0))

    def test_last_unit_removed_during_closed_state_can_be_replaced_from_hidden(self):
        # CR 190.4.c, 323.5, 811.1.d.5. The underlying Cleave keeps the
        # state closed while Stupefy removes the final unit on another field.
        reserve = self.unit(0, "Petty Officer")
        holder = self.unit(1, "Legion Rearguard", 1, damage=1)
        self.hide(1, "Sprite Call")
        self.give(0, 1, "Cleave")
        self.give(1, 1, "Stupefy")
        self.take("play", card="Cleave", target=reserve.id)
        self.take("pass")
        self.take("play", card="Stupefy", target=holder.id)
        self.two_passes()
        self.assertNotIn(holder.id, self.g.units)
        self.assertEqual(self.g.fields[1].controller, 1)
        self.assertEqual(self.g.actor, 0)
        self.take("pass")
        self.take("play", source="hidden", card="Sprite Call")
        self.two_passes()
        sprite, = [u for u in self.g.units.values() if u.name == "Sprite"]
        self.assertEqual((sprite.location, sprite.owner, sprite.ready), (1, 1, True))
        self.assertEqual(reserve.assault, 0)
        self.two_passes()
        self.assertEqual(reserve.assault, 3)
        self.assertEqual(self.g.fields[1].controller, 1)
        self.assertEqual(self.kaisa.points, 0)

    def test_empty_field_interception_does_not_perform_combat_cleanup(self):
        # CR 348.2. Removing the only occupant before an unopposed showdown
        # closes denies Conquer. The non-combat window never heals units.
        attacker = self.unit(0, "Daring Poro")
        bystander = self.unit(1, "Mega-Mech", 0, damage=5)
        self.give(1, 5, "Falling Comet")
        self.take("move", target=attacker.id, destination=1)
        self.assertEqual(might(self.g, attacker), 2)
        self.take("pass")
        self.take("play", card="Falling Comet", target=attacker.id)
        self.two_passes()
        self.assertEqual(self.g.actor, 0)
        self.two_passes()
        self.assertIsNone(self.g.fields[1].controller)
        self.assertEqual(self.results(), [])
        self.assertEqual(bystander.damage, 5)
        self.assertFalse(self.darius.scored or self.kaisa.scored)

    def test_pending_deathknell_alone_keeps_field_until_chain_finishes(self):
        # CR 329.1, 331.1, 323.5. Even before finalization a pending item
        # keeps the chain alive. There is no other item below this trigger.
        holder = self.unit(1, "Watchful Sentry", 1)
        self.hide(1, "Sprite Call")
        self.give(0, 12, "Hextech Ray")
        self.take("play", card="Hextech Ray", target=holder.id)
        self.two_passes()
        self.assertEqual([i.name for i in self.g.chain], [holder.name])
        self.assertEqual(self.g.fields[1].controller, 1)
        self.assertTrue(self.options("play", source="hidden", card="Sprite Call"))
        self.two_passes()
        self.assertIsNone(self.g.fields[1].controller)
        self.assertFalse(self.g.fields[1].hidden)
        self.assertCountEqual(self.kaisa.trash, [holder.name, "Sprite Call"])

    def test_reactions_can_stack_on_own_reaction_before_passing_priority(self):
        # CR 338.1.a.5, 340.4. Smoke Screen snapshots 4 -> 1; Stupefy then
        # draws at the minimum; Cleave finally adds Assault while attacking.
        u = self.unit(0, "Vanguard Sergeant")
        self.unit(1, "Noxus Hopeful", 1)
        self.give(0, 1, "Cleave")
        self.give(1, 12, "Stupefy", "Smoke Screen")
        self.take("move", target=u.id, destination=1)
        self.take("play", card="Cleave", target=u.id)
        self.take("pass")
        self.take("play", card="Stupefy", target=u.id)
        self.assertEqual((self.g.actor, self.g.showdown.focus), (1, 0))
        self.take("play", card="Smoke Screen", target=u.id)
        self.assertEqual([i.name for i in self.g.chain], ["Cleave", "Stupefy", "Smoke Screen"])
        self.two_passes()
        self.assertEqual((self.g.actor, might(self.g, u), len(self.kaisa.hand)), (1, 1, 0))
        self.two_passes()
        self.assertEqual((self.g.actor, might(self.g, u), len(self.kaisa.hand)), (0, 1, 1))
        self.two_passes()
        self.assertEqual((self.g.actor, self.g.showdown.focus, might(self.g, u)), (1, 1, 4))

    def test_action_causing_deathknell_waits_for_full_chain_before_capture(self):
        # CR 340, 346, 468. The defender can react to its own Deathknell.
        attacker = self.unit(0, "Blazing Scorcher", damage=2)
        bystander = self.unit(0, "Noxus Hopeful", 0, damage=1)
        reserve = self.unit(1, "Mega-Mech", damage=2)
        defender = self.unit(1, "Watchful Sentry", 1)
        self.hide(1, "Consult the Past")
        self.give(0, 12, "Hextech Ray")
        self.take("move", target=attacker.id, destination=1)
        self.take("commit")
        self.take("play", card="Hextech Ray", target=defender.id)
        self.two_passes()
        self.assertEqual(self.g.chain[-1].name, defender.name)
        self.assertEqual(self.g.actor, 1)
        self.assertFalse(self.kaisa.hand)
        self.take("play", source="hidden", card="Consult the Past")
        self.two_passes()
        self.assertEqual(len(self.kaisa.hand), 2)
        self.assertEqual(self.g.fields[1].controller, 1)
        self.two_passes()
        self.assertEqual(len(self.kaisa.hand), 3)
        self.assertEqual((self.g.actor, self.g.showdown.focus), (1, 1))
        self.assertEqual(attacker.damage, 2)
        self.two_passes()
        self.assertEqual(self.results(), [(1, 0)])
        self.assertEqual([u.damage for u in (attacker, bystander, reserve)], [0, 0, 0])
        self.assertEqual(self.g.fields[1].controller, 0)
        self.assertEqual(self.darius.points, 1)

    def test_post_damage_hidden_reinforcement_changes_combat_result(self):
        # CR 468.2–3. The state just after simultaneous deaths is insufficient
        # to determine a winner. The still-controlling defender can respond.
        scout = self.unit(0, "Soaring Scout")
        sentry = self.unit(1, "Watchful Sentry", 1)
        self.hide(1, "Sprite Call")
        self.take("move", target=scout.id, destination=1)
        self.two_passes()
        self.take("assign", target=sentry.id)
        self.take("assign", target=scout.id)
        self.assertFalse(self.g.units)
        self.assertFalse(self.results())
        self.assertEqual(self.g.fields[1].controller, 1)
        self.take("play", source="hidden", card="Sprite Call")
        self.two_passes()  # Sprite enters as defender
        self.two_passes()  # Watchful Sentry draws
        self.assertEqual(self.g.actor, 0)
        self.assertFalse(self.results())
        self.two_passes()  # Soaring Scout channels before result determination
        self.assertEqual(self.results(), [(1, 1)])
        self.assertEqual(self.g.fields[1].controller, 1)
        self.assertEqual(self.kaisa.points, 0)
        self.assertEqual(self.g.phase, "main")

    def test_no_reactions_during_assignment_and_mutual_kill_has_no_winner(self):
        attacker = self.unit(0, "Noxus Hopeful")
        defender = self.unit(1, "Noxus Hopeful", 1)
        self.give(0, 12, "Shen, Kinkou")
        self.give(1, 2, "Stupefy")
        self.take("move", target=attacker.id, destination=1)
        shen, = self.options("play", card="Shen, Kinkou", destination=BASE)
        self.take("pass")
        stupefy, = self.options("play", card="Stupefy", target=attacker.id)
        self.take("pass")
        for stale, victim in ((shen, defender), (stupefy, attacker)):
            self.assertEqual({a.kind for a in self.g.legal_actions()}, {"assign"})
            with self.assertRaises(ValueError):
                self.g.apply(stale)
            self.assertIn(stale.card, self.g.players[self.g.actor].hand)
            self.take("assign", target=victim.id)
        self.assertEqual(self.results(), [(1, None)])
        self.assertIsNone(self.g.fields[1].controller)
        self.assertFalse(self.darius.scored or self.kaisa.scored)

    def test_same_turn_recapture_after_replaced_conquer_draws_only_once(self):
        # CR 472–473. First Conquer at 7 replaces the point with a draw and
        # still triggers Kai'Sa. Re-taking the same field gives neither.
        self.take("end")
        self.kaisa.deck.extend(self.kaisa.hand)
        self.kaisa.hand.clear()
        self.kaisa.points = 7
        first = self.unit(1, "Kai'Sa, Survivor")
        second = self.unit(1, "Kai'Sa, Survivor")
        self.give(1, 5, "Falling Comet")
        hand_size = len(self.kaisa.hand)
        self.take("move", target=first.id, destination=1)
        self.take("commit")
        self.two_passes()
        self.assertEqual(len(self.kaisa.hand), hand_size + 1)
        self.two_passes()
        self.assertEqual(len(self.kaisa.hand), hand_size + 2)
        self.assertEqual(self.kaisa.points, 7)
        self.take("play", card="Falling Comet", target=first.id)
        self.two_passes()
        self.assertIsNone(self.g.fields[1].controller)
        self.take("move", target=second.id, destination=1)
        self.two_passes()
        self.assertEqual(self.g.fields[1].controller, 1)
        self.assertEqual(self.g.phase, "main")
        self.assertEqual(len(self.kaisa.hand), hand_size + 1)
        self.assertEqual(self.kaisa.scored, {1})
        self.assertEqual(self.kaisa.points, 7)
        self.assertIsNone(self.g.winner)

    def test_recall_is_no_result_even_though_defender_keeps_control(self):
        # CR 468.3.d. Units at zero Might can survive without marked damage.
        a = self.unit(0, "Legion Rearguard")
        d = self.unit(1, "Legion Rearguard", 1)
        a.modifier = d.modifier = -2
        self.take("move", target=a.id, destination=1)
        self.two_passes()
        self.assertEqual(self.results(), [(1, None)])
        self.assertEqual((a.location, d.location), (BASE, 1))
        self.assertEqual(self.g.fields[1].controller, 1)
        self.assertEqual((self.darius.points, self.kaisa.points), (0, 0))

    def test_charm_challenger_and_combat_chain_are_independent_of_turn_player(self):
        # CR 345, 346.1, 466.2.c–d. Charm's controller is the defender.
        self.prepare("leesin", "leesin", "Grove of the God-Willow", "Targon's Peak")
        g = self.g
        defender = self.unit(0, "Stalwart Poro", 0)
        attacker = self.unit(1, "Dune Drake")
        for seat, p in enumerate(g.players):
            name = "Mask of Foresight"
            p.deck.remove(name)
            p.gear[g.next_id] = Permanent(g.next_id, name, seat, ready=True)
            g.next_id += 1
        self.give(0, 12, "Charm", "Confront")
        self.give(1, 12, "Discipline", "Rune Prison")
        self.take("play", card="Charm", target=attacker.id, destination=0)
        self.two_passes()
        self.assertEqual((g.turn_player, g.actor, g.priority), (0, 1, None))
        self.assertTrue(attacker.ready)  # The effect moves without the Standard Move cost.
        self.take("order", card="Dune Drake")
        self.assertEqual([item.owner for item in g.chain], [1, 1, 0])
        self.assertEqual((g.showdown.attacker, g.showdown.focus, g.priority), (1, 1, 0))
        self.assertFalse(self.options("play", card="Confront"))
        self.take("pass")
        self.assertFalse(self.options("play", card="Rune Prison"))
        self.take("play", card="Discipline", target=attacker.id)
        self.two_passes()
        self.assertEqual((g.priority, g.showdown.focus), (0, 1))
        self.two_passes()  # Defender's Mask
        self.assertEqual(might(g, defender), 4)
        self.two_passes()  # Attacker's Mask
        self.assertEqual(might(g, attacker), 8)
        self.two_passes()  # Drake sees a ready enemy
        self.assertEqual(might(g, attacker), 10)
        self.assertEqual((g.phase, g.priority, g.showdown.focus), ("showdown", 1, 1))
        self.assertTrue(self.options("play", card="Rune Prison"))
        self.two_passes()
        self.take("assign", target=defender.id)
        self.take("assign", target=attacker.id)
        self.assertEqual(self.results(), [(0, 1)])
        self.assertEqual((g.fields[0].controller, g.players[1].points), (1, 1))
        self.assertEqual((g.phase, g.actor), ("main", 0))

    def test_charm_to_base_permitted_but_move_negated_by_vilemaw(self):
        # CR 358.3.a, 359.3.e.6. Vilemaw's Lair stops the effect at resolution.
        self.prepare("leesin", "kaisa", "Grove of the God-Willow", "Vilemaw's Lair")
        victim = self.unit(1, "Legion Rearguard", 1)
        self.give(0, 12, "Charm")
        self.take("play", card="Charm", target=victim.id, destination=BASE)
        self.two_passes()
        self.assertTrue(victim.ready)
        self.assertEqual((victim.location, self.g.fields[1].controller), (1, 1))
        self.assertEqual(self.g.players[0].trash, ["Charm"])
        self.assertEqual(len(self.g.players[0].runes), 11)
        self.assertEqual(self.g.phase, "main")

    def test_defy_ignores_deflect_in_printed_cost_and_rotates_focus_once(self):
        # CR 206, 426. Deflect raises Rune Prison's payment to 2 Power.
        # It still has printed cost 2/1 and can be countered by Defy.
        self.prepare("leesin", "leesin", "Grove of the God-Willow", "Targon's Peak")
        attacker = self.unit(0, "Stalwart Poro")
        defender = self.unit(1, "Deadbloom Predator", 0)
        self.give(0, 12, "Rune Prison")
        self.give(1, 12, "Defy")
        self.take("move", target=attacker.id, destination=0)
        self.take("play", card="Rune Prison", target=defender.id)
        self.assertEqual(len(self.g.players[0].runes), 10)
        self.take("pass")
        self.take("play", card="Defy")
        self.two_passes()
        self.assertFalse(self.g.chain)
        self.assertFalse(defender.stunned)
        self.assertEqual((self.g.showdown.focus, self.g.priority), (1, 1))
        self.assertEqual([p.trash for p in self.g.players], [["Rune Prison"], ["Defy"]])
        self.assertEqual([len(p.runes) for p in self.g.players], [10, 11])

    def test_attack_trigger_order_changes_survivors_and_deathknell_timing(self):
        # CR 355.5.a, 383.3.d, 466.2.d. Neither area effect targets the
        # Predator. The attacker can resolve either trigger first for free.
        for damage_first in (True, False):
            with self.subTest(damage_first=damage_first):
                self.prepare("leesin", "leesin", "Grove of the God-Willow", "Targon's Peak")
                g = self.g
                anivia = self.unit(0, "Anivia, Primal")
                warwick = self.unit(0, "Warwick, Hunter")
                fae = self.unit(1, "Tasty Faefolk", 0)
                predator = self.unit(1, "Deadbloom Predator", 0)
                self.take("move", target=anivia.id, destination=0)
                self.take("join", target=warwick.id, destination=0)
                self.take("order", card=warwick.name if damage_first else anivia.name)
                self.two_passes()
                self.assertEqual([fae.damage, predator.damage], [3, 3] if damage_first else [0, 0])
                self.two_passes()
                if damage_first:
                    self.assertEqual(set(g.units), {anivia.id, warwick.id})
                else:
                    self.assertEqual((g.phase, g.priority), ("showdown", 0))
                    self.assertEqual([fae.damage, predator.damage], [3, 3])
                    self.two_passes()
                    for victim in (fae, predator, anivia, warwick):
                        self.take("assign", target=victim.id)
                    self.assertFalse(g.units)

                self.assertEqual([item.name for item in g.chain], [fae.name])
                self.assertEqual((g.priority, g.fields[0].controller), (1, 1))
                self.assertFalse(g.players[1].runes or g.players[1].hand)
                self.assertFalse(self.results())
                self.two_passes()
                self.assertEqual([r.ready for r in g.players[1].runes], [False, False])
                self.assertEqual(len(g.players[1].hand), 1)
                if damage_first:
                    self.assertEqual((g.phase, g.priority), ("showdown", 0))
                    self.two_passes()
                self.assertEqual(self.results(), [(0, 0 if damage_first else None)])
                self.assertEqual(g.players[0].points, int(damage_first))
                self.assertEqual(g.phase, "main")

    def test_dead_attacker_no_longer_defines_here_for_attack_trigger(self):
        # CR 359.3.f.1–2. The ability survives the removal of its source,
        # but cannot refer to "here" when it resolves.
        for name, wounds in (("Warwick, Hunter", 3), ("Anivia, Primal", 6)):
            with self.subTest(name=name):
                self.prepare("leesin", "leesin", "Grove of the God-Willow", "Targon's Peak")
                attacker = self.unit(0, name, damage=wounds)
                defender = self.unit(1, "Stalwart Poro", 0, damage=1)
                self.give(1, 12, "Cannon Barrage")
                self.take("move", target=attacker.id, destination=0)
                self.take("pass")
                self.take("play", card="Cannon Barrage")
                self.two_passes()
                self.assertNotIn(attacker.id, self.g.units)
                self.assertEqual([i.name for i in self.g.chain], [name])
                self.two_passes()
                self.assertIn(defender.id, self.g.units)
                self.assertEqual(defender.damage, 1)
                self.two_passes()
                self.assertEqual(self.results(), [(0, 1)])
                self.assertEqual(defender.damage, 0)

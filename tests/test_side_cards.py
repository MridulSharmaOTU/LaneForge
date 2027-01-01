"""Exercise the side deck cards through Duel's legal menu, through cleanup."""

from dataclasses import replace
import unittest

from game.decks import load_deck
from game.engine import Duel
from game.env import FEATURE_NAMES, _features, _view
from game.rewards import Ledger
from game.rules import might
from game.state import Action, BASE


def deck(alias, *cards):
    source = load_deck(alias)
    return replace(source, main=(*cards, *source.main[len(cards):]),
                   battlefields=("Bandle Tree", "Targon's Peak", "Reaver's Row"))


class SideCards(unittest.TestCase):
    def start(self, first, second=None, *, charge_both=True):
        self.g = g = Duel((first, second or deck("kaisa")), seed=912)
        self.p, self.q = g.players
        for _ in range(2):
            g.apply(Action("mulligan"))
        for seat, player in enumerate(g.players):
            player.deck.extend(player.hand)
            player.hand.clear()
            if not seat or charge_both:
                g.channel(seat, 12)
        return g

    def give(self, card, seat=0):
        player = self.g.players[seat]
        player.deck.remove(card)
        player.hand.append(card)

    def place(self, card, seat=0, location=BASE):
        p = self.g.players[seat]
        if card == p.champion:
            p.champion = None
        else:
            p.deck.remove(card)
        if location != BASE:
            self.g.fields[location].controller = seat
        return self.g.enter(card, seat, location, ready=True)

    def take(self, kind, **kwargs):
        choices = self.g.legal_actions()
        matches = [a for a in choices if a.kind == kind and
                   all(getattr(a, k) == v for k, v in kwargs.items())]
        self.assertEqual(len(matches), 1, (kind, kwargs, choices))
        self.g.apply(matches[0])
        self.g.check_invariants()
        return matches[0]

    def pass_both(self):
        self.take("pass")
        self.take("pass")

    def test_time_warp_banishes_and_gives_real_extra_turn_before_other_first_turn(self):
        g = self.start(deck("kaisa", "Time Warp"), charge_both=False)
        self.give("Time Warp")
        play = self.take("play", card="Time Warp")
        self.assertEqual((play.cost.energy, play.cost.power), (10, 4))
        self.assertEqual((self.p.banishment, g.extra_turns), ([], []))
        self.pass_both()
        self.assertEqual((self.p.trash, self.p.banishment), ([], ["Time Warp"]))
        self.assertEqual(_view(g, 1)["extra_turns"], (0,))
        self.take("end")
        self.assertEqual((g.turn, g.actor, len(self.p.hand)), (2, 0, 1))
        self.assertEqual([e["requested"] for e in g.events if e["kind"] == "channel"], [2])
        self.assertTrue(all(r.ready for r in self.p.runes))
        self.take("end")
        self.assertEqual((g.turn, g.actor, len(self.q.runes)), (3, 1, 3))
        self.assertEqual(g.turns_taken, [2, 1])
        self.take("end")
        self.assertEqual((g.turn, g.actor), (4, 0))

    def test_countered_time_warp_goes_to_trash(self):
        g = self.start(deck("kaisa", "Time Warp"), deck("masteryi", "Wind Wall"))
        self.give("Time Warp")
        self.give("Wind Wall", 1)
        self.take("play", card="Time Warp")
        self.take("pass")
        self.take("play", card="Wind Wall")
        self.pass_both()
        self.assertEqual((self.p.trash, self.p.banishment), (["Time Warp"], []))
        self.take("end")
        self.assertEqual((g.turn, g.actor), (2, 1))

    def test_multiple_extra_turns_preserve_queue_and_first_turn_bonuses(self):
        first = replace(deck("kaisa", "Time Warp", "Time Warp"),
                        battlefields=("The Arena's Greatest", "Targon's Peak", "Bandle Tree"))
        g = self.start(first)
        self.pass_both()
        self.p.energy = 20
        self.p.power["Mind"] = 8
        for _ in range(2):
            self.give("Time Warp")
            self.take("play", card="Time Warp")
            self.pass_both()
        self.assertEqual(self.p.banishment, ["Time Warp", "Time Warp"])
        for turn in (2, 3):
            self.take("end")
            self.assertEqual((g.turn, g.phase, g.actor, self.p.points), (turn, "main", 0, 1))
        self.take("end")
        self.assertEqual((g.turn, g.actor, g.turn_phase), (4, 1, "beginning"))
        self.pass_both()
        self.assertEqual(self.q.points, 1)

    def test_time_warp_next_turn_hold_confirms_penultimate_in_ledger(self):
        g = self.start(deck("kaisa", "Time Warp"))
        self.p.points = 6
        self.give("Time Warp")
        mover = self.place("Pouty Poro")
        ledger = Ledger(_view(g, None))
        for kind, args in (("play", dict(card="Time Warp")), ("pass", {}), ("pass", {}),
                           ("move", dict(target=mover.id, destination=0)),
                           ("pass", {}), ("pass", {}), ("end", {})):
            self.take(kind, **args)
            ledger.step(_view(g, None), g.events)
        self.assertEqual((g.turn, g.winner), (2, 0))
        self.assertEqual(ledger.settled()[-2][0]["penultimate"], 1)

    def test_facebreaker_stuns_one_of_each_side_only_at_same_field_and_taxes_deflect(self):
        g = self.start(deck("sett", "Facebreaker"))
        self.give("Facebreaker")
        a = self.place("Daring Poro")
        b = self.place("Pouty Poro", 1, 0)
        self.place("Legion Rearguard", 1, 1)
        self.assertFalse(any(c.card == "Facebreaker" for c in g.legal_actions()))
        self.take("move", target=a.id, destination=0)
        play = self.take("play", card="Facebreaker")
        self.assertEqual((play.target, play.extra, play.cost.any_power), (a.id, (b.id,), 1))
        self.assertEqual(len(self.p.runes), 11)
        self.pass_both()
        self.assertTrue(a.stunned and b.stunned)
        self.pass_both()
        self.assertEqual((g.phase, a.location, b.location), ("main", BASE, 0))
        self.take("end")
        self.assertFalse(a.stunned or b.stunned)

    def test_hidden_facebreaker_reacts_rechecks_moved_target_and_keeps_deflect(self):
        g = self.start(deck("sett", "Facebreaker"), deck("annie"))
        self.give("Facebreaker")
        self.give("Flash", 1)
        ally = self.place("First Mate", location=0)
        foe = self.place("Pouty Poro", 1)
        self.take("hide", card="Facebreaker", destination=0)
        self.take("end")
        self.take("move", target=foe.id, destination=0)
        self.take("pass")
        play = self.take("play", card="Facebreaker", source="hidden")
        self.assertEqual((play.cost.energy, play.cost.any_power), (0, 1))
        self.take("pass")
        self.take("play", card="Flash", target=foe.id)
        self.pass_both()
        self.pass_both()
        self.assertTrue(ally.stunned)
        self.assertFalse(foe.stunned)
        self.assertEqual((foe.location, len(self.p.runes)), (BASE, 10))
        self.assertEqual(g.phase, "showdown")

    def test_facebreaker_when_tideturner_splits_original_targets(self):
        g = self.start(deck("sett", "Facebreaker"), deck("yasuo"))
        self.give("Facebreaker")
        self.give("Tideturner", 1)
        ally = self.place("First Mate")
        foe = self.place("Wielder of Water", 1, 0)
        self.place("Stalwart Poro", 1, 1)
        self.take("end")
        self.take("hide", card="Tideturner", destination=1)
        self.take("end")
        self.take("move", target=ally.id, destination=0)
        self.take("play", card="Facebreaker")
        self.take("pass")
        self.take("play", card="Tideturner", source="hidden")
        self.take("target", target=foe.id)
        self.pass_both()
        self.pass_both()
        self.assertEqual((g.phase, g.actor, foe.location), ("resolve", 0, 1))
        self.assertEqual({a.target for a in g.legal_actions()}, {ally.id, foe.id})
        self.take("stun", target=foe.id)
        self.assertEqual([u.id for u in g.units.values() if u.stunned], [foe.id])

    def test_salvage_can_skip_target_decline_kill_or_kill_then_draw(self):
        for choice in (None, "decline", "kill_gear"):
            with self.subTest(choice=choice):
                g = self.start(deck("sett", "Salvage"), deck("annie"))
                self.give("Salvage")
                gear = self.place("Scrapheap", 1)
                self.take("play", card="Salvage", target=gear.id if choice else None)
                self.pass_both()
                if choice:
                    self.assertEqual((g.phase, self.p.hand), ("resolve", []))
                    self.take(choice)
                self.assertEqual(len(self.p.hand), 1)
                self.assertEqual(gear.id in self.q.gear, choice != "kill_gear")
                if choice == "kill_gear":
                    self.assertEqual(g.chain[-1].name, "Scrapheap")
                    self.pass_both()
                    self.assertEqual(len(self.q.hand), 1)
                self.assertEqual(g.phase, "main")

    def test_salvage_features_distinguish_opposing_gear_and_preserve_draw(self):
        g = self.start(deck("sett", "Salvage"), deck("sett"))
        self.give("Salvage")
        own = self.place("Arena Bar")
        enemy = self.place("Arena Bar", 1)
        actions = tuple(a for a in g.legal_actions() if a.card == "Salvage")
        rows = {a.target: dict(zip(FEATURE_NAMES, row))
                for a, row in zip(actions, _features(_view(g, 0), 0, actions))}
        self.assertEqual(set(rows), {None, own.id, enemy.id})
        self.assertEqual(rows[None]["has_target"], 0)
        self.assertEqual(rows[own.id]["own_target"], 1)
        self.assertEqual(rows[enemy.id]["enemy_target"], 1)
        self.assertEqual({row["draw_count"] for row in rows.values()}, {.25})

    def test_fading_memories_gear_dies_at_owners_beginning_with_printed_death_trigger(self):
        g = self.start(deck("yasuo", "Fading Memories"), deck("annie"))
        self.give("Fading Memories")
        gear = self.place("Scrapheap", 1)
        self.take("play", card="Fading Memories", target=gear.id)
        self.pass_both()
        self.assertTrue(_view(g, 0)["players"][1]["gear"][0]["temporary"])
        self.take("end")
        self.assertEqual((g.turn_phase, g.chain[-1].ref), ("beginning", "temporary"))
        self.assertIn(gear.id, self.q.gear)
        self.pass_both()
        self.assertNotIn(gear.id, self.q.gear)
        self.assertEqual((self.q.hand, g.chain[-1].name), ([], gear.name))
        self.pass_both()
        self.assertEqual((len(self.q.hand), g.phase), (2, "main"))

    def test_fading_memories_only_field_units_before_scoring_and_not_duplicated(self):
        g = self.start(deck("missfortune", "Fading Memories", "Fading Memories"))
        base = self.place("Pouty Poro", 1)
        defender = self.place("Pouty Poro", 1, 0)
        for _ in range(2):
            self.give("Fading Memories")
            play = self.take("play", card="Fading Memories")
            self.assertEqual((play.target, play.cost.any_power), (defender.id, 1))
            self.pass_both()
        self.take("end")
        self.assertEqual((g.turn_phase, len(g.chain)), ("beginning", 1))
        self.pass_both()
        self.assertEqual((self.q.points, self.q.trash), (0, [defender.name]))
        self.assertEqual(set(g.units), {base.id})

    def test_temporary_trigger_does_not_follow_a_returned_card(self):
        g = self.start(deck("missfortune", "Fading Memories"))
        self.give("Fading Memories")
        self.give("Retreat", 1)
        unit = self.place("Pouty Poro", 1, 1)
        self.take("play", card="Fading Memories", target=unit.id)
        self.pass_both()
        self.take("end")
        self.take("play", card="Retreat", target=unit.id)
        self.pass_both()
        self.pass_both()
        self.assertIn(unit.name, self.q.hand)
        self.take("play", card=unit.name, destination=BASE)
        fresh, = g.units.values()
        self.assertFalse(fresh.temporary)
        self.assertNotEqual(fresh.id, unit.id)

    def test_unchecked_power_exhausts_all_friends_and_deals_to_both_battlefields(self):
        g = self.start(deck("kaisa", "Unchecked Power"))
        self.give("Unchecked Power")
        ally = self.place("Noxus Hopeful")
        self.place("Pouty Poro", location=0)
        enemy = self.place("Noxus Hopeful", 1)
        self.place("Pouty Poro", 1, 1)
        play = self.take("play", card="Unchecked Power")
        self.assertEqual(play.cost.any_power, 0)
        self.pass_both()
        self.assertEqual(set(g.units), {ally.id, enemy.id})
        self.assertFalse(ally.ready)
        self.assertTrue(enemy.ready)
        self.assertEqual([e["amount"] for e in g.events if e["kind"] == "damage"], [12, 12])

    def test_spirit_reacts_to_unchecked_power_without_stopping_exhaustion(self):
        g = self.start(deck("kaisa", "Unchecked Power"), deck("sett", "Unyielding Spirit"))
        self.give("Unchecked Power")
        self.give("Unyielding Spirit", 1)
        ally = self.place("Pouty Poro", location=0)
        foe = self.place("Kinkou Monk", 1, 1)
        self.take("play", card="Unchecked Power")
        self.take("pass")
        self.take("play", card="Unyielding Spirit")
        self.pass_both()
        self.assertTrue(_view(g, 0)["prevent_damage"])
        self.pass_both()
        self.assertEqual((ally.ready, ally.damage, foe.damage), (False, 0, 0))
        self.assertEqual([e["amount"] for e in g.events if e["kind"] == "prevented"], [12, 12])
        self.take("end")
        self.assertFalse(g.prevent_damage)

    def test_spirit_prevents_yasuo_ability_damage_but_not_combat_damage(self):
        g = self.start(deck("yasuo"), deck("sett", "Unyielding Spirit"))
        self.give("Unyielding Spirit", 1)
        yasuo = self.place("Yasuo, Remorseful")
        foe = self.place("First Mate", 1, 0)
        self.take("move", target=yasuo.id, destination=0)
        self.take("target", target=foe.id)
        self.take("pass")
        self.take("play", card="Unyielding Spirit")
        self.pass_both()
        self.pass_both()
        self.assertEqual(foe.damage, 0)
        self.assertTrue(any(e["kind"] == "prevented" and e["card"] == yasuo.name for e in g.events))
        self.pass_both()
        self.take("assign", target=foe.id)
        self.take("assign", target=yasuo.id)
        self.assertNotIn(foe.id, g.units)
        self.assertTrue(g.prevent_damage)

    def test_unyielding_spirit_still_allows_challenge_damage_from_units(self):
        g = self.start(deck("sett", "Unyielding Spirit"))
        self.give("Unyielding Spirit")
        self.give("Challenge")
        ally = self.place("Kinkou Monk")
        foe = self.place("Pouty Poro", 1)
        self.take("play", card="Challenge", target=ally.id)
        self.take("play", card="Unyielding Spirit")
        self.pass_both()
        self.pass_both()
        self.assertNotIn(foe.id, g.units)
        self.assertEqual(ally.damage, 2)

    def test_sett_brawler_spends_buff_before_responses_and_buffs_again_on_conquer(self):
        g = self.start(deck("sett", "Sett, Brawler"))
        self.give("Sett, Brawler")
        self.take("play", card="Sett, Brawler")
        unit, = g.units.values()
        self.assertFalse(unit.ready or unit.buff)
        self.pass_both()
        self.assertEqual(might(g, unit), 5)
        self.take("end")
        self.take("end")
        self.take("activate", card=unit.name)
        self.assertEqual(might(g, unit), 4)
        self.pass_both()
        self.assertEqual(might(g, unit), 8)
        self.take("move", target=unit.id, destination=0)
        self.pass_both()
        self.take("order", card=self.p.legend)
        self.pass_both()
        self.pass_both()
        self.assertEqual(might(g, unit), 9)
        self.take("end")
        self.assertEqual(might(g, unit), 5)

    def test_vayne_enters_exhausted_if_opponent_controls_nothing(self):
        g = self.start(deck("kaisa", "Vayne, Hunter"))
        self.give("Vayne, Hunter")
        self.take("play", card="Vayne, Hunter")
        self.assertFalse(next(iter(g.units.values())).ready)

    def test_vayne_assault_and_optional_conquer_cost_before_reactions(self):
        for leave in (True, False):
            with self.subTest(leave=leave):
                g = self.start(deck("kaisa", "Vayne, Hunter"))
                self.give("Vayne, Hunter")
                foe = self.place("Pouty Poro", 1, 0)
                self.take("play", card="Vayne, Hunter")
                unit, = g._friendly(0)
                self.assertTrue(unit.ready)
                self.take("move", target=unit.id, destination=0)
                self.assertEqual(might(g, unit), 5)
                self.pass_both()
                self.take("assign", target=foe.id)
                self.take("assign", target=unit.id)
                self.assertEqual((self.p.points, g.phase), (1, "target"))
                before = sum(r.ready for r in self.p.runes)
                if leave:
                    self.take("target", source="return")
                    self.assertIn(unit.id, g.units)
                    self.assertEqual(sum(r.ready for r in self.p.runes), before - 1)
                    self.pass_both()
                    self.assertEqual(self.p.hand, [unit.name])
                    self.assertIsNone(g.fields[0].controller)
                else:
                    self.take("decline")
                    self.assertEqual(sum(r.ready for r in self.p.runes), before)
                    self.assertEqual((g.fields[0].controller, might(g, unit)), (0, 2))
                self.assertEqual(g.phase, "main")

    def test_volibear_draws_once_per_opponents_group_move_to_other_field(self):
        g = self.start(deck("kaisa"), deck("sett", "Volibear, Imposing"))
        bear = self.place("Volibear, Imposing", 1, 0)
        movers = [self.place("Pouty Poro") for _ in range(2)]
        self.take("move", target=movers[0].id, destination=1)
        self.take("join", target=movers[1].id)
        self.assertEqual([x.name for x in g.chain], [bear.name])
        self.pass_both()
        self.assertEqual((len(self.q.hand), g.phase), (1, "showdown"))
        self.pass_both()
        self.take("end")
        self.take("end")
        self.take("move", target=movers[1].id, destination=BASE)
        self.assertEqual((len(self.q.hand), g.phase), (2, "main"))

    def test_volibear_uses_movers_identity_when_opponent_charms_a_friendly_unit(self):
        g = self.start(deck("masteryi"), deck("sett", "Volibear, Imposing"))
        self.give("Charm")
        bear = self.place("Volibear, Imposing", 1)
        other = self.place("First Mate", 1)
        self.take("play", card="Charm", target=other.id, destination=1)
        self.pass_both()
        self.assertEqual([item.name for item in g.chain], [bear.name])
        self.pass_both()
        self.assertEqual((len(self.q.hand), g.actor), (1, 1))

    def test_volibear_tanks_with_shield_and_ignores_moves_to_its_own_field(self):
        g = self.start(deck("kaisa"), deck("sett", "Volibear, Imposing"))
        bear = self.place("Volibear, Imposing", 1, 0)
        self.place("First Mate", 1, 0)
        mover = self.place("Noxus Hopeful")
        self.take("move", target=mover.id, destination=0)
        self.assertEqual((g.phase, might(g, bear)), ("showdown", 13))
        self.pass_both()
        self.assertEqual(g.legal_actions(), (Action("assign", target=bear.id),))
        self.take("assign", target=bear.id)
        self.take("assign", target=mover.id)
        self.assertEqual((len(self.q.hand), might(g, bear)), (0, 10))

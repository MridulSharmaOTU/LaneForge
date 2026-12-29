"""Play and resolve tournament spells through the same menus used in training."""

import unittest

from game.decks import load_deck
from game.engine import Duel
from game.rules import might
from game.state import BASE, Action, Rune


class TournamentSpells(unittest.TestCase):
    def setUp(self):
        self.game = Duel((load_deck("missfortune"), load_deck("yasuo")), seed=71)
        self.game.apply(Action("mulligan"))
        self.game.apply(Action("mulligan"))
        self.p, self.q = self.game.players
        for player in self.game.players:
            player.runes.clear()
            player.hand.clear()
            player.energy = 10

    def unit(self, seat=0, field=BASE, name="Mountain Drake", ready=False):
        if field != BASE:
            self.game.fields[field].controller = seat
        return self.game.enter(name, seat, field, ready)

    def options(self, card, kind="play"):
        return [a for a in self.game.legal_actions() if a.kind == kind and a.card == card]

    def choose(self, card, kind="play", **attrs):
        actions = [a for a in self.options(card, kind)
                   if all(getattr(a, k) == v for k, v in attrs.items())]
        self.assertEqual(len(actions), 1, (card, kind, attrs, actions))
        self.game.apply(actions[0])

    def resolve(self):
        self.assertTrue(self.game.chain)
        self.game.apply(Action("pass"))
        self.game.apply(Action("pass"))

    def test_rain_reuses_targets_charges_deflect_per_hit_and_pays_once(self):
        name = "Icathian Rain"
        self.p.hand = [name]
        self.p.runes = [Rune("Fury", False, 100 + i) for i in range(5)]
        poro = self.unit(1, name="Pouty Poro")
        # All six hits on Deflect would require nine Power.
        self.assertFalse(self.options(name, "aim"))
        drake = self.unit(1)
        self.choose(name, "aim", target=poro.id)
        self.assertEqual(self.game.phase, "aim")
        self.choose(name, "aim", extra=(poro.id,))
        self.assertEqual(self.p.hand, [name])
        self.assertEqual(len(self.p.runes), 5)
        self.assertFalse(self.game.chain)
        self.assertIsNone(self.game.priority)
        for i in range(4):
            menu = self.game.legal_actions()
            self.assertEqual(len(menu), 1)
            self.assertEqual(menu[0].extra[-1], drake.id)
            self.assertEqual(menu[0].cost.any_power, 2)
            self.game.apply(menu[0])
        self.assertEqual((self.p.played, self.p.energy, len(self.p.runes)), (1, 3, 0))
        self.assertEqual(self.game.chain[-1].extra, (poro.id, *(drake.id,) * 4))
        self.assertEqual(drake.damage, 0)
        self.resolve()
        self.assertNotIn(poro.id, self.game.units)
        self.assertEqual(drake.damage, 8)
        self.assertEqual(self.p.trash, [name])
        self.assertEqual(sum(e["kind"] == "damage" for e in self.game.events), 6)

    def test_rain_allows_six_choices_of_same_deflect_unit(self):
        name = "Icathian Rain"
        self.p.hand = [name]
        self.p.power["Mind"] = 3
        self.p.power["Body"] = 6
        self.unit(1, name="Pouty Poro")
        for hit in range(1, 7):
            kind = "play" if hit == 6 else "aim"
            choice, = self.options(name, kind)
            self.assertEqual(choice.cost.any_power, hit)
            self.game.apply(choice)
        self.assertEqual(self.p.power.total(), 0)
        self.resolve()
        self.assertFalse(self.game.units)

    def test_signature_power_accepts_both_card_domains(self):
        self.p.hand = ["Showstopper", "Icathian Rain"]
        self.unit()
        self.p.power["Chaos"] = 3
        self.assertFalse(self.options("Showstopper"))
        self.assertFalse(self.options("Icathian Rain", "aim"))
        self.p.power["Order"] = 1
        self.p.power["Fury"] = 2
        self.p.power["Mind"] = 1
        self.assertTrue(self.options("Showstopper"))
        self.assertTrue(self.options("Icathian Rain", "aim"))

    def test_falling_star_keeps_valid_hit_if_other_target_retreated(self):
        self.p.hand = ["Falling Star"]
        self.p.power["Fury"] = 2
        self.q.hand = ["Retreat"]
        one, two = self.unit(1), self.unit(1)
        self.choose("Falling Star", "aim", target=one.id)
        self.choose("Falling Star", extra=(two.id,))
        self.game.apply(Action("pass"))
        self.choose("Retreat", target=one.id)
        self.resolve()
        self.assertNotIn(one.id, self.game.units)
        self.assertEqual(self.q.hand, [one.name])
        self.assertFalse(self.q.runes[-1].ready)
        self.resolve()
        self.assertEqual(two.damage, 3)

    def test_bullet_time_variable_cost_at_resolution_hits_only_enemy_units_there(self):
        self.p.hand = ["Bullet Time"]
        self.p.runes = [Rune("Body", False, 100 + i) for i in range(3)]
        one = self.unit(1, 0)
        poro = self.unit(1, 0, "Pouty Poro")
        other = self.unit(1, 1)
        self.choose("Bullet Time", destination=0)
        self.assertEqual(len(self.p.runes), 3)
        self.resolve()
        choices = self.game.legal_actions()
        self.assertEqual([a.cost.any_power for a in choices], [0, 1, 2, 3])
        self.game.apply(choices[2])
        self.assertEqual(len(self.p.runes), 1)
        self.assertEqual((one.damage, other.damage), (2, 0))
        self.assertNotIn(poro.id, self.game.units)

    def test_countered_bullet_time_does_not_pay_within_instruction(self):
        self.p.hand = ["Bullet Time"]
        self.p.power["Body"] = 4
        self.q.hand = ["Defy"]
        self.q.power["Calm"] = 1
        target = self.unit(1, 0)
        self.choose("Bullet Time", destination=0)
        self.game.apply(Action("pass"))
        self.choose("Defy")
        self.resolve()
        self.assertEqual(self.p.power["Body"], 4)
        self.assertEqual(self.p.trash, ["Bullet Time"])
        self.assertEqual(target.damage, 0)
        self.assertFalse(self.game.chain or self.game.resolving)

    def test_challenge_uses_the_units_as_simultaneous_sources(self):
        self.p.hand = ["Challenge"]
        self.p.power["Body"] = 1
        ours, theirs = self.unit(), self.unit(1, name="Pouty Poro")
        self.assertFalse(self.options("Challenge"))
        self.p.power["Chaos"] = 1
        self.choose("Challenge")
        self.resolve()
        self.assertEqual(ours.damage, 2)
        self.assertNotIn(theirs.id, self.game.units)
        damage = [e for e in self.game.events if e["kind"] == "damage"]
        self.assertEqual([(e["player"], e["amount"]) for e in damage], [(0, 10), (1, 2)])

    def test_meditation_exhaust_is_an_additional_cost(self):
        ready, exhausted = self.unit(ready=True), self.unit()
        self.p.hand = ["Meditation"]
        self.assertEqual([a.extra for a in self.options("Meditation")], [(), (ready.id,)])
        self.choose("Meditation", extra=(ready.id,))
        self.assertFalse(ready.ready or exhausted.ready)
        self.assertEqual(self.p.hand, [])
        self.resolve()
        self.assertEqual(len(self.p.hand), 2)

    def test_call_to_glory_cannot_waive_deflect_by_spending_a_buff(self):
        self.p.hand = ["Call to Glory"]
        self.p.energy = 0
        ally = self.unit()
        ally.buff = True
        foe = self.unit(1, name="Pouty Poro")
        self.assertEqual([a.target for a in self.options("Call to Glory")], [ally.id])
        self.p.power["Body"] = 1
        self.choose("Call to Glory", target=foe.id)
        self.assertFalse(ally.buff)
        self.assertFalse(self.p.power.total())
        self.resolve()
        self.assertEqual(might(self.game, foe), 5)

    def test_find_your_center_checks_dynamic_goal_then_draws_and_channels(self):
        self.p.hand = ["Find Your Center"]
        self.q.points = self.game.goal - 4
        self.assertEqual(self.options("Find Your Center")[0].cost.energy, 3)
        self.q.points += 1
        self.assertEqual(self.options("Find Your Center")[0].cost.energy, 1)
        self.choose("Find Your Center")
        self.resolve()
        events = [e["kind"] for e in self.game.events if e["kind"] in ("draw", "channel")]
        self.assertEqual(events, ["draw", "channel"])
        self.assertFalse(self.p.runes[-1].ready)

    def test_catalyst_partial_channel_and_mobilize_empty_deck_draw(self):
        self.p.hand = ["Catalyst of Aeons", "Mobilize"]
        self.p.rune_deck = ["Body Rune"]
        self.choose("Catalyst of Aeons")
        self.resolve()
        self.assertEqual(self.p.runes, [Rune("Body", False)])
        self.assertEqual(len(self.p.hand), 2)
        self.choose("Mobilize")
        self.resolve()
        self.assertEqual(len(self.p.hand), 2)
        self.assertEqual(len(self.p.runes), 1)

    def test_stacked_deck_looks_only_at_top_three_then_recycles_rest(self):
        self.p.hand = ["Stacked Deck"]
        self.p.deck = ["Challenge", "Defy", "Mobilize", "Gust"]
        self.choose("Stacked Deck")
        self.resolve()
        self.assertEqual({a.card for a in self.game.legal_actions()}, {"Gust", "Mobilize", "Defy"})
        self.assertEqual(self.game.legal_actions()[0].cards, ("Gust", "Mobilize", "Defy"))
        self.choose("Mobilize", "keep")
        self.assertEqual(self.p.hand, ["Mobilize"])
        self.assertEqual(self.p.deck[-1], "Challenge")
        self.assertCountEqual(self.p.deck[:2], ["Defy", "Gust"])
        self.assertFalse(any(e["kind"] == "draw" for e in self.game.events))

    def test_stacked_deck_empty_does_not_burn_out(self):
        self.p.hand = ["Stacked Deck"]
        self.p.deck = []
        self.choose("Stacked Deck")
        self.resolve()
        self.assertEqual(self.q.points, 0)
        self.assertEqual(self.p.trash, ["Stacked Deck"])

    def test_sabotage_reveal_and_recycle_without_discard(self):
        self.p.hand = ["Sabotage", "Sabotage"]
        self.p.power["Body"] = 2
        self.q.hand = ["Scrapheap", "Mountain Drake"]
        self.choose("Sabotage")
        self.assertFalse(any(e["kind"] == "reveal" for e in self.game.events))
        self.resolve()
        self.assertEqual([a.card for a in self.game.legal_actions()], ["Scrapheap"])
        self.assertTrue(any(e["kind"] == "reveal" for e in self.game.events))
        self.choose("Scrapheap", "recycle")
        self.assertEqual(self.q.deck[0], "Scrapheap")
        self.assertFalse(self.game.chain)
        self.choose("Sabotage")
        self.resolve()
        self.assertTrue(any(e["kind"] == "reveal" for e in self.game.events))
        self.assertEqual(self.q.hand, ["Mountain Drake"])

    def test_gust_rechecks_might_after_en_garde(self):
        self.p.hand = ["Gust"]
        self.q.hand = ["En Garde"]
        target = self.unit(1, 0, "Clockwork Keeper")
        self.choose("Gust")
        self.game.apply(Action("pass"))
        self.choose("En Garde")
        self.resolve()
        self.assertEqual(might(self.game, target), 4)
        self.resolve()
        self.assertIn(target.id, self.game.units)
        self.assertFalse(self.q.hand)

    def test_rebuke_returns_permanent_to_owner(self):
        self.p.hand = ["Rebuke"]
        self.p.power["Chaos"] = 2
        enemy = self.unit(1, 0)
        self.choose("Rebuke")
        self.resolve()
        self.assertEqual(self.q.hand, [enemy.name])
        self.assertNotIn(enemy.id, self.game.units)

    def test_hidden_blade_linked_draw_is_skipped_if_flash_moves_target(self):
        self.p.hand = ["Hidden Blade"]
        self.p.power["Order"] = 1
        self.q.hand = ["Flash"]
        one, two = self.unit(1, 0), self.unit(1, 1)
        self.unit(1)  # No move from base to base.
        self.choose("Hidden Blade", target=one.id)
        self.game.apply(Action("pass"))
        self.assertEqual(len(self.options("Flash")), 4)
        self.choose("Flash", target=one.id, extra=(two.id,))
        self.resolve()
        self.assertEqual((one.location, two.location), (BASE, BASE))
        self.resolve()
        self.assertFalse(self.q.hand)
        self.assertIn(one.id, self.game.units)

    def test_hidden_blade_from_hidden_restricts_its_target_and_draws_two(self):
        one, two = self.unit(0, 0), self.unit(0, 1)
        self.game.fields[0].hidden = [("Hidden Blade", self.game.turn - 1)]
        self.assertEqual([a.target for a in self.options("Hidden Blade")], [one.id])
        self.p.energy = 0
        self.choose("Hidden Blade", source="hidden")
        self.resolve()
        self.assertNotIn(one.id, self.game.units)
        self.assertIn(two.id, self.game.units)
        self.assertEqual(len(self.p.hand), 2)

    def test_hourglass_replacement_still_draws_for_hidden_blade(self):
        self.p.hand = ["Hidden Blade"]
        self.p.power["Order"] = 1
        victim = self.unit(1, 0, ready=True)
        glass = self.game.enter("Zhonya's Hourglass", 1, BASE, True)
        self.choose("Hidden Blade")
        self.resolve()
        self.assertEqual(victim.location, BASE)
        self.assertFalse(victim.ready)
        self.assertIn(victim.id, self.game.units)
        self.assertEqual(self.q.trash, [glass.name])
        self.assertEqual(len(self.q.hand), 2)

    def test_hidden_blade_waits_for_sett_replacement_before_drawing(self):
        self.p.hand = ["Hidden Blade"]
        self.p.power["Order"] = 1
        self.q.legend = "Sett, The Boss"
        self.q.power["Body"] = 1
        victim = self.unit(1, 0, ready=True)
        victim.buff = True
        self.choose("Hidden Blade")
        self.resolve()
        self.assertFalse(self.q.hand)
        self.assertFalse(self.p.trash)
        self.choose("Sett, The Boss", "save")
        self.assertEqual(victim.location, BASE)
        self.assertFalse(victim.ready or victim.buff)
        self.assertEqual(self.p.trash, ["Hidden Blade"])
        self.assertEqual(len(self.q.hand), 2)

    def test_hidden_fight_or_flight_moves_only_from_its_field(self):
        one, two = self.unit(0, 0), self.unit(0, 1)
        self.game.fields[0].hidden = [("Fight or Flight", self.game.turn - 1)]
        self.p.energy = 0
        self.choose("Fight or Flight", source="hidden")
        self.resolve()
        self.assertEqual((one.location, two.location), (BASE, 1))

    def test_ride_the_wind_moves_between_fields_without_ganking_and_readies(self):
        self.p.hand = ["Ride the Wind"]
        self.p.power["Chaos"] = 1
        unit = self.unit(0, 0)
        self.assertEqual({a.destination for a in self.options("Ride the Wind")}, {BASE, 1})
        self.choose("Ride the Wind", destination=1)
        self.resolve()
        self.assertEqual(unit.location, 1)
        self.assertTrue(unit.ready)
        self.assertEqual(self.game.phase, "showdown")

    def test_showstopper_moves_buffed_unit_and_primal_strength_in_showdown(self):
        self.p.hand = ["Showstopper", "Primal Strength"]
        self.p.power["Body"] = 2
        unit = self.unit()
        self.choose("Showstopper", destination=0)
        self.resolve()
        self.assertTrue(unit.buff)
        self.assertFalse(unit.ready)
        self.assertEqual(self.game.phase, "showdown")
        self.choose("Primal Strength")
        self.resolve()
        self.assertEqual(might(self.game, unit), 18)
        self.assertEqual(self.game.showdown.focus, 1)


if __name__ == "__main__":
    unittest.main()

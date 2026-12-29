"""Effects used by the six Origins tournament lists (CR 315–317, 420.4, 478)."""

import unittest

from game.decks import CARDS, load_deck
from game.engine import Duel
from game.rules import deflect, ganking, might
from game.state import BASE


class TournamentUnits(unittest.TestCase):
    def start(self, first, second="kaisa", *, opening=False):
        self.g = g = Duel((load_deck(first), load_deck(second)), seed=81)
        self.p, self.q = g.players
        self.take("mulligan", cards=())
        self.take("mulligan", cards=())
        if opening:
            return g
        if g.turn_phase == "beginning":
            self.resolve("The Arena's Greatest")
        self.assertEqual((g.actor, g.phase), (0, "main"))
        # Use real copies and preserve every card for the invariant checks.
        for player in g.players:
            player.deck.extend(player.hand)
            player.hand.clear()
        g.channel(0, len(self.p.rune_deck))
        return g

    def give(self, *names, seat=0):
        player = self.g.players[seat]
        for name in names:
            player.deck.remove(name)
            player.hand.append(name)

    def place(self, name, seat, where=BASE):
        """Prepare an existing unit without replaying its entry abilities."""
        p = self.g.players[seat]
        if name == p.champion:
            p.champion = None
        else:
            p.deck.remove(name)
        if where != BASE:
            self.g.fields[where].controller = seat
        return self.g.enter(name, seat, where, ready=True)

    def take(self, kind, **fields):
        choices = [a for a in self.g.legal_actions() if a.kind == kind and
                   all(getattr(a, key) == value for key, value in fields.items())]
        self.assertEqual(len(choices), 1, (kind, fields, self.g.legal_actions()))
        self.g.apply(choices[0])
        self.g.check_invariants()
        return choices[0]

    def play(self, name, **fields):
        self.take("play", card=name, **fields)
        return self.g.units.get(self.g.next_id - 1)

    def resolve(self, name):
        self.assertEqual(self.g.chain[-1].name, name)
        owner = self.g.chain[-1].owner
        self.assertEqual(self.g.priority, owner)
        self.take("pass")
        self.assertEqual(self.g.priority, 1 - owner)
        self.take("pass")

    def test_arena_scores_each_first_beginning_before_channel(self):
        g = self.start("kaisa", "annie", opening=True)
        for seat in (0, 1):
            p = g.players[seat]
            self.assertEqual((g.actor, g.turn_phase), (seat, "beginning"))
            self.assertEqual((p.points, len(p.hand), len(p.runes)), (0, 4, 0))
            self.resolve("The Arena's Greatest")
            self.assertEqual((p.points, len(p.hand), len(p.runes)), (1, 5, 2 + seat))
            self.assertFalse(p.scored)
            self.assertEqual(g.phase, "main")
            self.take("end")
        self.take("finish_targets")
        self.resolve("Annie, Dark Child")
        self.assertEqual((g.turn, g.phase), (3, "main"))
        self.take("end")
        self.assertEqual((g.turn, g.phase), (4, "main"))
        self.assertEqual((self.p.points, self.q.points), (1, 1))

    def test_annie_end_readies_up_to_two_chosen_runes_before_expiration(self):
        g = self.start("annie")
        for rune in self.p.runes:
            rune.ready = False
        self.take("end")
        self.assertEqual((g.phase, g.turn_phase), ("target_runes", "ending"))
        first, second = self.p.runes[1], self.p.runes[3]
        self.take("select_rune", rune_uid=first.uid)
        self.assertNotIn(first.uid, {a.rune_uid for a in g.legal_actions()})
        self.take("select_rune", rune_uid=second.uid)
        self.assertFalse(any(r.ready for r in self.p.runes))
        self.resolve("Annie, Dark Child")
        self.assertEqual([r.uid for r in self.p.runes if r.ready], [first.uid, second.uid])
        kinds = [e["kind"] for e in g.events]
        self.assertLess(kinds.index("ready_rune"), kinds.index("expire"))
        self.assertEqual((g.turn, g.turn_phase), (2, "beginning"))

    def test_master_yi_enters_ready_and_can_gank_between_battlefields(self):
        g = self.start("masteryi", "missfortune")
        yi = self.play("Master Yi, Honed", source="champion")
        self.assertTrue(yi.ready)
        self.assertTrue(ganking(g, yi))
        self.assertEqual(g.goal, 10)
        self.take("move", target=yi.id, destination=0)
        self.assertFalse(yi.ready)
        self.take("pass")
        self.take("pass")
        self.take("end")
        self.take("end")
        self.assertEqual((g.fields[0].controller, self.p.points), (0, 2))
        self.take("move", target=yi.id, destination=1)
        self.assertEqual(yi.location, 1)
        self.assertFalse(yi.ready)
        self.assertIsNone(g.fields[0].controller)
        self.assertEqual(g.showdown.field, 1)

    def test_master_yi_defense_bonus_only_when_defending_alone(self):
        for alone in (False, True):
            with self.subTest(alone=alone):
                g = self.start("masteryi", "missfortune")
                defender = self.place("Mountain Drake", 0, 0)
                if not alone:
                    self.place("Whiteflame Protector", 0, 0)
                attacker = self.place("Mountain Drake", 1)
                self.assertEqual(might(g, defender), 10)
                self.take("end")
                self.take("move", target=attacker.id, destination=0)
                self.assertTrue(g.showdown.combat)
                self.assertEqual(might(g, defender), 12 if alone else 10)
                self.assertEqual(might(g, attacker), 10)

    def test_darius_can_be_the_second_card_but_only_triggers_once(self):
        g = self.start("kaisa")
        self.give("Pouty Poro", "Darius, Trifarian", "Noxus Hopeful")
        self.play("Pouty Poro")
        darius = self.play("Darius, Trifarian")
        self.assertFalse(darius.ready)
        self.assertEqual(might(g, darius), 5)
        self.resolve(darius.name)
        self.assertTrue(darius.ready)
        self.assertEqual(might(g, darius), 7)
        self.play("Noxus Hopeful")
        self.assertEqual(g.phase, "main")
        self.take("end")
        self.assertEqual(might(g, darius), 5)

    def test_countered_spell_counts_for_legion_but_no_ravenbloom_trigger(self):
        g = self.start("kaisa", "masteryi")
        g.channel(1, 12)
        self.give("Cleave", "Cleave", "Noxus Hopeful")
        self.give("Defy", seat=1)
        student = self.place("Ravenbloom Student", 0)
        self.play("Cleave", target=student.id)
        self.take("pass")
        self.play("Defy")
        self.resolve("Defy")
        self.assertEqual(g.phase, "main")
        self.assertEqual((student.modifier, student.assault), (0, 0))
        hopeful, = [a for a in g.legal_actions() if a.card == "Noxus Hopeful"]
        self.assertEqual(hopeful.cost.energy, CARDS[hopeful.card].energy_cost - 2)
        self.play("Cleave", target=student.id)
        self.resolve("Cleave")
        self.assertEqual((student.modifier, student.assault), (0, 3))
        self.resolve(student.name)
        self.assertEqual(student.modifier, 1)
        self.take("end")
        self.assertEqual((student.modifier, student.assault), (0, 0))

    def test_cithria_ignores_self_and_gear_and_never_stacks_buffs(self):
        g = self.start("sett")
        self.give("Cithria of Cloudfield", "Arena Bar", "Daring Poro", "Daring Poro")
        cithria = self.play("Cithria of Cloudfield")
        self.assertEqual(g.phase, "main")
        self.play("Arena Bar")
        self.assertEqual(g.phase, "main")
        self.assertFalse(cithria.buff)
        for _ in range(2):
            self.play("Daring Poro")
            self.resolve(cithria.name)
            self.assertTrue(cithria.buff)
            self.assertEqual(might(g, cithria), 2)
        self.take("end")
        self.assertTrue(cithria.buff)

    def test_sett_counts_all_buffed_friendlies_at_his_battlefield(self):
        g = self.start("sett")
        sett = self.place("Sett, Kingpin", 0, 0)
        self.place("Daring Poro", 0, 0).buff = True
        self.place("Lee Sin, Centered", 0, 0)
        self.place("Pit Rookie", 0, 1).buff = True
        self.place("First Mate", 0).buff = True
        self.assertEqual(might(g, sett), 6)
        sett.buff = True
        # Printed 5 + buff 1 + Sett's own aura 2 + Lee Sin 2.
        self.assertEqual(might(g, sett), 10)
        self.take("move", target=sett.id, destination=BASE)
        self.take("commit")
        self.assertEqual(might(g, sett), 6)

    def test_fiora_loses_shield_deflect_and_ganking_together(self):
        g = self.start("kaisa", "sett")
        fiora = self.place("Fiora, Victorious", 1, 1)
        attacker = self.place("Noxus Hopeful", 0)
        self.give("Hextech Ray")
        self.take("move", target=attacker.id, destination=1)
        for buffed, expected in [(True, 6), (False, 4)]:
            # CR 478.4 explicitly covers the loss of a buff while defending.
            fiora.buff = buffed
            self.assertEqual(might(g, fiora), expected)
            self.assertEqual(ganking(g, fiora), buffed)
            self.assertEqual(deflect(g, fiora), buffed)
            ray, = [a for a in g.legal_actions() if a.card == "Hextech Ray" and a.target == fiora.id]
            self.assertEqual(ray.cost.any_power, int(buffed))

    def test_clockwork_keeper_optional_payment_only_triggers_draw_when_paid(self):
        for extra in (0, 1):
            with self.subTest(extra=extra):
                g = self.start("yasuo")
                self.give("Clockwork Keeper")
                action, = [a for a in g.legal_actions()
                           if a.card == "Clockwork Keeper" and a.cost.power == extra]
                g.apply(action)
                self.assertFalse(self.p.hand)
                self.assertEqual(len(self.p.runes), 12 - extra)
                if extra:
                    self.assertEqual(self.p.rune_deck[0], "Calm Rune")
                    self.resolve("Clockwork Keeper")
                self.assertEqual(g.phase, "main")
                self.assertEqual(len(self.p.hand), extra)
                g.check_invariants()

    def test_watcher_accelerate_has_correct_cost_and_debuff_floor(self):
        g = self.start("kaisa", "sett")
        small = self.place("Cithria of Cloudfield", 1)
        large = self.place("Sett, Kingpin", 1, 0)
        self.give("Thousand-Tailed Watcher")
        name = "Thousand-Tailed Watcher"
        actions = {a.accelerate: a.cost for a in g.legal_actions() if a.card == name}
        self.assertEqual({k: (c.energy, c.power) for k, c in actions.items()},
                         {False: (7, 1), True: (8, 2)})
        watcher = self.play(name, accelerate=True)
        self.assertTrue(watcher.ready)
        self.assertEqual(self.p.rune_deck, ["Mind Rune"] * 2)
        self.resolve(name)
        self.assertEqual([might(g, u) for u in (small, large, watcher)], [1, 2, 7])
        self.take("end")
        self.assertEqual([might(g, u) for u in (small, large)], [1, 5])

    def test_dazzling_aurora_free_entry_recycles_the_rest_before_expiration(self):
        g = self.start("masteryi")
        self.give("Dazzling Aurora", "Confront")
        self.place("Mountain Drake", 0, 0)
        self.place("Pouty Poro", 1, 1)
        self.play("Dazzling Aurora")
        self.play("Confront")
        self.resolve("Confront")
        reveal = ["Charm", "Discipline", "Deadbloom Predator"]
        for name in reveal:
            self.p.deck.remove(name)
        remainder = self.p.deck.copy()
        self.p.deck.extend(reversed(reveal))
        before = [(r.uid, r.ready) for r in self.p.runes]
        self.take("end")
        self.resolve("Dazzling Aurora")
        self.assertEqual(g.turn_phase, "ending")
        revealed, = [e for e in g.events if e["kind"] == "reveal"]
        self.assertEqual(list(revealed["cards"]), reveal)
        self.assertEqual({a.destination for a in g.legal_actions()}, {BASE, 0, 1})
        choice = self.take("free_play", destination=0)
        self.assertEqual((choice.card, choice.source), ("Deadbloom Predator", "banishment"))
        self.assertEqual((choice.cost.energy, choice.cost.power), (0, 0))
        self.assertEqual([(r.uid, r.ready) for r in self.p.runes], before)
        unit = g.units[g.next_id - 1]
        self.assertEqual((unit.location, unit.name, unit.ready), (0, choice.card, True))
        self.assertFalse(self.p.confront)
        self.assertCountEqual(self.p.deck[:2], reveal[:2])
        self.assertEqual(self.p.deck[2:], remainder)
        kinds = [e["kind"] for e in g.events]
        self.assertLess(kinds.index("banish"), kinds.index("play"))
        self.assertLess(kinds.index("enter"), kinds.index("recycle"))
        self.assertLess(kinds.index("recycle"), kinds.index("expire"))

    def test_dazzling_aurora_recycles_nonunits_without_burnout_if_no_unit_remains(self):
        g = self.start("missfortune", "masteryi")
        self.give("Dazzling Aurora")
        self.play("Dazzling Aurora")
        remaining = ["Gust", "Challenge", "Mobilize"]
        for name in remaining:
            self.p.deck.remove(name)
        self.p.trash.extend(self.p.deck)
        self.p.deck[:] = remaining
        self.take("end")
        self.resolve("Dazzling Aurora")
        self.assertEqual((g.turn, g.phase), (2, "main"))
        self.assertCountEqual(self.p.deck, remaining)
        self.assertFalse(g.units)
        self.assertFalse(any(e["kind"] in ("banish", "burn_out") for e in g.events))
        self.assertEqual(self.q.points, 0)

    def test_sneaky_deckhand_enters_exhausted_at_open_field_and_starts_showdown(self):
        g = self.start("annie")
        self.give("Sneaky Deckhand")
        self.place("Noxus Hopeful", 1, 1)
        available = [a.destination for a in g.legal_actions() if a.card == "Sneaky Deckhand"]
        self.assertCountEqual(available, (BASE, 0))
        unit = self.play("Sneaky Deckhand", destination=0)
        self.assertFalse(unit.ready)
        self.assertEqual((g.phase, g.actor), ("showdown", 0))
        self.assertIsNone(g.fields[0].controller)
        self.take("pass")
        self.take("pass")
        self.assertEqual((g.fields[0].controller, self.p.points), (0, 2))

    def test_rhasa_energy_discount_caps_at_zero_and_keeps_power_cost(self):
        g = self.start("yasuo")
        self.give("Rhasa the Sunderer")
        for count in range(12):
            action, = [a for a in g.legal_actions() if a.card == "Rhasa the Sunderer"]
            self.assertEqual((action.cost.energy, action.cost.power), (max(0, 10 - count), 1))
            self.p.trash.append(self.p.deck.pop())
        unit = self.play("Rhasa the Sunderer")
        self.assertFalse(unit.ready)
        self.assertTrue(all(r.ready for r in self.p.runes))
        self.assertEqual(self.p.rune_deck, ["Chaos Rune"])

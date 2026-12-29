"""Seeded Duel sequences through real menus, with no changes to cards or state."""

import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.state import BASE


EXPIRATION_TO_SCORING = [
    "phase/expiration", "heal_all", "expire", "empty_pools",
    "phase/awaken", "phase/beginning", "phase/scoring",
]
CHANNEL_TO_MAIN = [
    "phase/channel", "channel", "phase/draw", "draw", "phase/main", "empty_pools", "priority",
]


class TurnTimingTests(unittest.TestCase):
    def start(self, seed, opponent="kaisa"):
        self.g = Duel((load_deck("leesin"), load_deck(opponent)), seed, manual_add=True)
        self.events = []
        self.assertEqual(self.g.actor, 0)
        self.take("mulligan", cards=())
        self.take("mulligan", cards=())
        return self.g.players

    def take(self, kind, **attrs):
        actions = [a for a in self.g.legal_actions() if a.kind == kind
                   and all(getattr(a, k) == v for k, v in attrs.items())]
        self.assertEqual(len(actions), 1, (kind, attrs, self.g.legal_actions()))
        self.g.apply(actions[0])
        self.g.check_invariants()
        self.events.extend(self.g.events)

    def passes(self, first):
        for seat in (first, 1 - first):
            self.assertEqual(self.g.priority, seat)
            self.take("pass")

    def sequence(self):
        return ["phase/" + e["phase"] if e["kind"] == "phase" else e["kind"] for e in self.events]

    def test_occupied_obelisk_controller_and_channel_recipient_differ(self):
        self.g = Duel((load_deck("kaisa"), load_deck("leesin")), seed=6)
        self.events = []
        self.take("mulligan", cards=())
        self.take("mulligan", cards=())
        self.passes(0)
        self.take("play", card="Legion Rearguard", accelerate=True, destination=BASE)
        self.take("move", destination=1)
        self.passes(0)
        self.assertEqual(self.g.fields[1].controller, 0)
        self.take("end")
        self.assertEqual((self.g.turn_player, self.g.priority), (1, 0))
        self.assertEqual(self.g.chain[-1].name, "Obelisk of Power")
        self.passes(0)
        self.assertEqual([len(p.runes) for p in self.g.players], [2, 4])
        self.assertEqual((self.g.turn_phase, self.g.priority), ("main", 1))

    def test_obelisk_precedes_scoring_and_channel_for_both_first_turns(self):
        p, q = self.start(4, opponent="leesin")
        for seat, player in enumerate((p, q)):
            self.assertEqual(self.g.turn_phase, "beginning")
            self.assertEqual([x.name for x in self.g.chain], ["Obelisk of Power"])
            self.assertEqual((len(player.runes), len(player.hand)), (0, 4))
            self.assertFalse(any(a.kind == "end" for a in self.g.legal_actions()))
            self.events.clear()
            self.passes(seat)
            self.assertEqual(self.sequence(), [
                "pass", "priority", "pass", "resolve", "channel", "phase/scoring", *CHANNEL_TO_MAIN,
            ])
            self.assertEqual([e["count"] for e in self.events if e["kind"] == "channel"],
                             [1, 2 + seat])
            self.assertEqual((len(player.runes), len(player.hand)), (3 + seat, 5))
            self.assertTrue(all(r.ready for r in player.runes))
            self.events.clear()
            self.take("end")
        # Neither player has a beginning trigger on subsequent turns.
        self.assertEqual(self.sequence(), ["phase/ending", *EXPIRATION_TO_SCORING, *CHANNEL_TO_MAIN])
        self.assertEqual((len(p.runes), len(p.hand)), (5, 6))

    def test_confront_in_showdown_then_grove_hold_and_normal_entry(self):
        p, _ = self.start(124)
        self.take("play", card="Stalwart Poro", destination=BASE)
        first, = self.g.units.values()
        self.assertFalse(first.ready)
        self.take("end")
        self.take("end")
        self.assertTrue(first.ready)
        self.take("move", target=first.id, destination=0)
        self.assertEqual(self.g.showdown.focus, 0)
        self.assertFalse(first.ready)
        before = len(p.hand)
        self.take("play", card="Confront")
        self.assertFalse(p.confront)
        self.assertEqual(len(p.hand), before - 1)
        self.passes(0)
        self.assertTrue(p.confront)
        self.assertEqual(len(p.hand), before)
        self.assertFalse(first.ready)
        self.assertEqual(self.g.showdown.focus, 1)
        self.passes(1)
        self.assertEqual(self.g.phase, "main")
        self.assertEqual(p.points, 1)
        self.take("play", card="Stalwart Poro", destination=0)
        self.assertTrue(self.g.units[self.g.next_id - 1].ready)
        self.take("end")
        self.assertFalse(p.confront)
        before = len(p.hand)
        self.events.clear()
        self.take("end")
        self.assertTrue(first.ready)
        self.assertEqual((p.points, len(p.hand), len(p.runes)), (2, before, 4))
        self.assertEqual(self.g.chain[-1].name, "Grove of the God-Willow")
        self.assertEqual(self.g.turn_phase, "scoring")
        self.passes(0)
        self.assertEqual(self.sequence(), [
            "phase/ending", *EXPIRATION_TO_SCORING, "score", "trigger", "priority",
            "pass", "priority", "pass", "resolve", "draw", *CHANNEL_TO_MAIN,
        ])
        self.assertEqual((len(p.hand), len(p.runes)), (before + 2, 6))
        self.take("play", card="Sunlit Guardian", destination=0)
        self.assertFalse(self.g.units[self.g.next_id - 1].ready)

    def test_peak_and_sona_resolve_before_healing_and_expiration(self):
        p, q = self.start(237)
        peak, sona = "Targon's Peak", "Sona, Harmonious"
        for _ in range(4):
            self.take("end")
        self.take("play", card=sona, destination=BASE)
        unit, = self.g.units.values()
        self.take("end")
        self.take("end")
        self.take("move", target=unit.id, destination=0)
        self.take("pass")
        self.take("play", card="Void Seeker", target=unit.id)
        self.take("pass")
        self.take("play", card="Discipline", target=unit.id)
        self.passes(0)
        self.passes(1)
        self.assertEqual((unit.damage, unit.modifier), (4, 2))
        self.passes(0)
        self.assertEqual(self.g.chain[-1].name, peak)
        self.passes(0)
        self.assertEqual([x.name for x in self.g.delayed], [peak])
        # A noncombat showdown doesn't heal. Four damage is lethal if the
        # temporary +2 expires before the ending cleanup heals the unit.
        self.assertEqual(unit.damage, 4)
        ids = [r.uid for r in p.runes]
        self.assertEqual(len(ids), 7)
        for r in p.runes:
            if r.ready:
                self.take("add", source="energy", rune_uid=r.uid)
        self.events.clear()
        self.take("end")
        self.assertEqual(self.g.phase, "order")
        self.assertEqual({a.card for a in self.g.legal_actions()}, {sona, peak})
        self.take("order", card=sona)
        for i, uid in enumerate(ids[:6]):
            self.assertIsNone(self.g.priority)
            self.take("select_rune", card=sona if i < 4 else peak, rune_uid=uid)
        self.assertEqual([(x.name, x.runes) for x in self.g.chain],
                         [(sona, tuple(ids[:4])), (peak, tuple(ids[4:6]))])
        self.passes(0)
        self.assertEqual([r.uid for r in p.runes if r.ready], ids[4:6])
        self.assertEqual((self.g.turn_phase, unit.damage, unit.modifier), ("ending", 4, 2))
        self.assertGreater(p.energy, 0)
        self.passes(0)
        self.assertEqual([r.uid for r in p.runes if r.ready], ids[:6])
        self.assertEqual([e["card"] for e in self.events if e["kind"] == "resolve"], [peak, sona])
        sequence = self.sequence()
        self.assertEqual(sequence[sequence.index("phase/expiration"):],
                         EXPIRATION_TO_SCORING + CHANNEL_TO_MAIN)
        self.assertIs(self.g.units[unit.id], unit)
        self.assertEqual((unit.damage, unit.modifier, p.energy, q.energy), (0, 0, 0, 0))
        self.assertFalse(self.g.delayed)
        self.assertEqual(self.g.priority, 1)

    def test_peak_allows_either_players_runes_while_sona_requires_friendly(self):
        p, q = self.start(237)
        for _ in range(4):
            self.take("end")
        self.take("play", card="Sona, Harmonious", destination=BASE)
        self.take("end")
        self.take("end")
        self.take("move", destination=0)
        self.passes(0)
        self.passes(0)
        self.take("end")
        self.take("order", card="Sona, Harmonious")

        def offered():
            return {a.rune_uid for a in self.g.legal_actions() if a.kind == "select_rune"}

        self.assertEqual(offered(), {r.uid for r in p.runes})
        self.take("finish_targets")
        self.assertEqual(offered(), {r.uid for r in p.runes + q.runes})
        target = q.runes[0]
        self.take("select_rune", rune_uid=target.uid)
        self.take("finish_targets")
        self.take("pass")
        self.take("add", source="energy", rune_uid=target.uid)
        self.assertFalse(target.ready)
        self.passes(1)
        self.assertTrue(target.ready)
        self.assertEqual(self.g.turn_phase, "ending")
        self.assertEqual(self.g.chain[-1].name, "Sona, Harmonious")
        self.assertEqual(self.g.chain[-1].runes, ())

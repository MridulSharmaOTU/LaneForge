"""Use the normal decision menu for Origins trigger, ability and replacement timing."""

import unittest

from game.decks import load_deck
from game.engine import Duel
from game.rules import ganking, might
from game.state import Action, BASE


class Decisions(unittest.TestCase):
    def start(self, deck, opponent="kaisa"):
        g = self.g = Duel((load_deck(deck), load_deck(opponent)), seed=88)
        self.p, self.q = g.players
        for _ in range(2):
            g.apply(Action("mulligan"))
        if g.turn_phase == "beginning":
            self.resolve()
        for seat, p in enumerate(g.players):
            p.deck.extend(p.hand)
            p.hand.clear()
            g.channel(seat, 12)
        return g

    def give(self, seat, card):
        p = self.g.players[seat]
        p.deck.remove(card)
        p.hand.append(card)

    def place(self, name, seat=0, location=BASE, ready=True):
        p = self.g.players[seat]
        if name == p.champion:
            p.champion = None
        else:
            p.deck.remove(name)
        if location != BASE:
            self.g.fields[location].controller = seat
        return self.g.enter(name, seat, location, ready)

    def take(self, kind, **fields):
        legal = self.g.legal_actions()
        matches = [a for a in legal if a.kind == kind and all(
            getattr(a, k) == v for k, v in fields.items())]
        self.assertEqual(len(matches), 1, (kind, fields, legal))
        self.g.apply(matches[0])
        self.g.check_invariants()

    def resolve(self):
        self.assertEqual(self.g.phase, "chain")
        self.take("pass")
        self.take("pass")

    def test_movement_is_a_trigger_but_recall_is_not(self):
        g = self.start("yasuo")
        unit = self.place("Traveling Merchant")
        self.give(0, "Scrapheap")
        self.take("activate", card=self.p.legend, target=unit.id, destination=0)
        self.assertFalse(self.p.legend_ready)
        self.resolve()
        self.assertEqual(unit.location, 0)
        self.assertTrue(unit.ready)
        self.assertIsNone(g.showdown)
        self.resolve()
        self.take("discard", card="Scrapheap")
        self.assertEqual((len(self.p.hand), self.p.trash), (1, ["Scrapheap"]))
        self.assertEqual(g.chain[-1].name, "Scrapheap")
        self.resolve()
        self.assertEqual(len(self.p.hand), 2)
        self.assertEqual(g.phase, "showdown")

    def test_yasuo_target_is_lost_when_defender_leaves_at_reavers_row(self):
        g = self.start("yasuo")
        yasuo = self.place("Yasuo, Remorseful")
        enemy = self.place("Pouty Poro", 1, 1)
        self.take("move", target=yasuo.id, destination=1)
        self.assertEqual(g.phase, "target")
        self.assertTrue(any(a.kind == "decline" for a in g.legal_actions()))
        self.take("target", target=enemy.id)
        self.assertEqual(len(self.p.runes), 11)
        self.assertEqual(g.actor, 1)
        self.take("target", target=enemy.id)
        self.assertEqual([x.name for x in g.chain], [yasuo.name, "Reaver's Row"])
        self.resolve()
        self.assertEqual(enemy.location, BASE)
        self.resolve()
        self.assertEqual((enemy.damage, g.actor, g.phase), (0, 0, "showdown"))

    def test_yasuo_does_damage_on_resolution_using_his_current_might(self):
        g = self.start("yasuo", "missfortune")
        yasuo = self.place("Yasuo, Remorseful")
        drake = self.place("Mountain Drake", 1, 0)
        self.give(0, "Discipline")
        self.take("move", target=yasuo.id, destination=0)
        self.take("target", target=drake.id)
        self.take("play", card="Discipline", target=yasuo.id)
        self.resolve()
        self.resolve()
        self.assertEqual(drake.damage, 8)
        self.assertEqual((g.phase, g.priority), ("showdown", 0))

    def test_captain_moves_once_then_can_ready_a_legend(self):
        g = self.start("missfortune")
        unit = self.place("Mountain Drake", location=0)
        captain = self.place("Miss Fortune, Captain")
        self.take("activate", card=self.p.legend, target=unit.id)
        self.resolve()
        self.assertTrue(ganking(g, unit))
        self.assertTrue(any(a.kind == "move" and a.target == unit.id and
                            a.destination == 1 for a in g.legal_actions()))
        self.take("move", target=captain.id, destination=0)
        self.take("target", source="legend:0")
        self.resolve()
        self.assertTrue(self.p.legend_ready)
        self.give(0, "Ride the Wind")
        self.take("play", card="Ride the Wind", target=captain.id, destination=BASE)
        self.resolve()
        self.assertEqual((g.phase, captain.ready, captain.location), ("main", True, BASE))
        self.take("end")
        self.assertFalse(ganking(g, unit))
        self.assertFalse(captain.moved)

    def test_annie_trash_target_and_vi_recycle_cost(self):
        g = self.start("annie")
        self.p.deck.remove("Cleave")
        self.p.trash.append("Cleave")
        self.take("play", card="Annie, Stubborn", destination=BASE)
        self.assertEqual(g.phase, "target")
        self.take("target", cards=("Cleave",))
        self.resolve()
        self.assertEqual(self.p.hand, ["Cleave"])
        vi = self.place("Vi, Destructive")
        self.take("play", card="Cleave", target=vi.id)
        self.resolve()
        self.take("activate", card=vi.name, cards=("Cleave",))
        self.assertEqual((self.p.deck[0], self.p.trash, might(g, vi)), ("Cleave", [], 3))
        self.resolve()
        self.assertEqual(might(g, vi), 4)

    def test_mindsplitter_reveals_hand_only_after_both_pass(self):
        g = self.start("yasuo")
        self.give(0, "Mindsplitter")
        self.give(1, "Cleave")
        self.give(1, "Pouty Poro")
        self.take("play", card="Mindsplitter")
        self.assertFalse(any(e["kind"] == "reveal" for e in g.events))
        self.resolve()
        self.assertEqual(g.phase, "resolve")
        self.assertTrue(any(e["kind"] == "reveal" for e in g.events))
        self.take("discard", card="Pouty Poro")
        self.assertEqual((self.q.trash, self.q.hand), (["Pouty Poro"], ["Cleave"]))

    def test_hourglass_chooses_among_simultaneous_deaths_then_heals_everyone(self):
        g = self.start("yasuo", "missfortune")
        a = self.place("Clockwork Keeper")
        b = self.place("Tideturner")
        outside = self.place("Mindsplitter")
        outside.damage = 2
        glass = self.place("Zhonya's Hourglass")
        drake = self.place("Mountain Drake", 1, 0)
        self.take("move", target=a.id, destination=0)
        self.take("join", target=b.id)
        self.take("commit")
        self.take("pass")
        self.take("pass")
        self.take("assign", target=drake.id)
        self.take("assign", target=a.id)
        self.take("assign", target=b.id)
        self.assertEqual(g.phase, "replacement")
        self.assertEqual({x.target for x in g.legal_actions()}, {a.id, b.id})
        self.assertEqual(outside.damage, 2)
        self.take("save", target=b.id)
        self.assertNotIn(glass.id, self.p.gear)
        self.assertEqual((b.location, b.ready, outside.damage), (BASE, False, 0))
        self.assertNotIn(a.id, g.units)
        self.assertIsNone(g.showdown)
        self.assertFalse(g.chain)

    def test_arena_bar_and_sett_save_then_ready_on_conquer(self):
        g = self.start("sett")
        bar = self.place("Arena Bar")
        a = self.place("Pit Rookie", ready=False)
        b = self.place("First Mate")
        self.take("activate", card=bar.name, target=a.id)
        self.assertFalse(bar.ready)
        self.resolve()
        self.assertTrue(a.buff)
        a.damage = 4
        g._advance()
        self.assertEqual(g.phase, "replacement")
        self.take("save", target=a.id)
        self.assertEqual((a.location, a.ready, a.damage, a.buff), (BASE, False, 0, False))
        self.assertEqual((self.p.legend_ready, len(self.p.runes)), (False, 11))
        self.take("move", target=b.id, destination=0)
        self.take("pass")
        self.take("pass")
        self.assertEqual(g.chain[-1].name, self.p.legend)
        self.resolve()
        self.assertTrue(self.p.legend_ready)

    def test_kinkou_then_qiyana_can_channel_after_conquest(self):
        g = self.start("sett")
        a = self.place("Qiyana, Victorious")
        b = self.place("Pit Rookie")
        self.give(0, "Kinkou Monk")
        self.take("play", card="Kinkou Monk")
        self.assertEqual(len(g.legal_actions()), 4)
        self.take("target", target=a.id, extra=(b.id,))
        self.resolve()
        self.assertTrue(a.buff and b.buff)
        self.take("move", target=a.id, destination=0)
        self.take("commit")
        self.take("pass")
        self.take("pass")
        self.take("order", card=self.p.legend)
        self.resolve()
        self.take("channel")
        self.assertEqual(len(self.p.runes), 12)
        self.assertFalse(self.p.runes[-1].ready)
        self.resolve()

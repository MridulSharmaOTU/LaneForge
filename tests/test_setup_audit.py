"""Audit both seats and the full menu of opening decisions (CR 103, 110–118, 487)."""

from collections import Counter
from itertools import combinations, product
import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.env import RiftboundEnv
from game.payment import add
from game.state import Action


class SetupAudit(unittest.TestCase):
    def setUp(self):
        self.decks = (load_deck("darius"), load_deck("kaisa"))

    def test_fresh_independent_shuffles_and_public_setup(self):
        env = RiftboundEnv(self.decks)
        mains = [set(), set()]
        runes = [set(), set()]
        field_pairs = set()
        starters = set()
        for seed in range(96):
            obs = env.reset(seed)
            g = env.game
            self.assertEqual((g.turn, g.actor), (0, g.turn_player))
            starters.add(g.actor)
            self.assertEqual(len(g.fields), 2)
            self.assertTrue(all(f.controller is None and not f.hidden for f in g.fields))
            field_pairs.add(tuple(f.name for f in g.fields))
            for seat, (deck, p) in enumerate(zip(self.decks, g.players, strict=True)):
                self.assertIn(g.fields[seat].name, deck.battlefields)
                public = obs["state"]["players"][seat]
                self.assertEqual(public["legend"], deck.legend)
                self.assertEqual(public["champion"], deck.champion)
                self.assertEqual((public["hand_size"], public["deck_size"],
                                  public["rune_deck_size"]), (4, 35, 12))
                self.assertEqual((len(p.hand), len(p.deck), len(p.rune_deck)), (4, 35, 12))
                self.assertFalse(p.runes or p.gear or p.trash or p.points)
                self.assertCountEqual([*p.hand, *p.deck, p.champion], [*deck.main, deck.champion])
                self.assertCountEqual(p.rune_deck, deck.runes)
                mains[seat].add(tuple(p.deck + p.hand[::-1]))
                runes[seat].add(tuple(p.rune_deck))
        # Fixed seeds. These checks detect stale resets and omitted shuffles.
        # Duplicate orders of a 12-rune multiset are legal.
        self.assertEqual(starters, {0, 1})
        self.assertEqual(field_pairs, set(product(*(d.battlefields for d in self.decks))))
        for seat in range(2):
            self.assertEqual(len(mains[seat]), 96)
            self.assertGreater(len(runes[seat]), 64)

    def test_same_seed_reproduces_all_hidden_zones_but_mirrors_are_independent(self):
        mirrors = (self.decks[0],) * 2
        same_main = same_runes = same_field = 0
        for seed in range(32):
            g = Duel(mirrors, seed)
            copy = Duel(mirrors, seed)
            self.assertEqual(g.players, copy.players)
            self.assertEqual(g.fields, copy.fields)
            self.assertEqual(g.actor, copy.actor)
            p, q = g.players
            self.assertIsNot(p.deck, q.deck)
            self.assertIsNot(p.rune_deck, q.rune_deck)
            self.assertIsNot(g.fields[0], g.fields[1])
            same_main += p.deck == q.deck
            same_runes += p.rune_deck == q.rune_deck
            same_field += g.fields[0].name == g.fields[1].name
        self.assertEqual(same_main, 0)
        self.assertLess(same_runes, 8)
        self.assertTrue(0 < same_field < 32)  # Identical names across seats are allowed.

    def test_every_zero_one_two_card_redraw_in_both_seats(self):
        # Derive every choice from positions independently, including hands
        # with duplicate names. Check exact draws and untouched deck order.
        duplicate_hand_seen = False
        for seed, second in product(range(12), (False, True)):
            g = Duel(self.decks, seed)
            if second:
                g.apply(Action("mulligan"))
            hand = g.players[g.actor].hand
            duplicate_hand_seen |= len(set(hand)) < 4
            choices = {tuple(sorted(hand[i] for i in indexes))
                       for n in range(3) for indexes in combinations(range(4), n)}
            self.assertCountEqual(g.legal_actions(), [Action("mulligan", cards=c) for c in choices])
            for cards in choices:
                fresh = Duel(self.decks, seed)
                if second:
                    fresh.apply(Action("mulligan"))
                seat = fresh.actor
                p = fresh.players[seat]
                draw_order = p.deck[::-1]
                n = len(cards)
                kept = Counter(p.hand) - Counter(cards)
                fresh.apply(Action("mulligan", cards=cards))
                self.assertEqual(fresh.actor, 1 - seat)
                self.assertEqual(Counter(p.hand), kept + Counter(draw_order[:n]))
                self.assertEqual(p.deck[n:][::-1], draw_order[n:])
                self.assertCountEqual(p.deck[:n], cards)
                self.assertEqual(len(p.hand), 4)
                self.assertFalse(p.trash)
                fresh.check_invariants()
        self.assertTrue(duplicate_hand_seen)

    def test_pair_mulligans_can_recycle_in_either_order(self):
        orders = set()
        for seed in range(32):
            g = Duel(self.decks, seed)
            p = g.players[g.actor]
            cards = tuple(sorted(set(p.hand)))[:2]
            g.apply(Action("mulligan", cards=cards))
            orders.add(tuple(p.deck[:2]) == cards)
        self.assertEqual(orders, {False, True})

    def test_both_obelisks_channel_before_scoring_not_instead_of_channel_phase(self):
        # Mirror lists may contribute independently selected copies of the
        # same battlefield. Find a real deal with both Obelisks present.
        decks = (load_deck("leesin"),) * 2
        deals = (Duel(decks, seed) for seed in range(128))
        g = next(duel for duel in deals if all(
            f.name == "Obelisk of Power" for f in duel.fields
        ))
        first = g.actor
        for p in g.players:
            self.assertEqual(len(p.hand) + len(p.deck) + (p.champion is not None), 40)
            self.assertEqual(len(p.rune_deck), 12)
        g.apply(Action("mulligan"))
        g.apply(Action("mulligan"))
        for seat, expected in ((first, 4), (1 - first, 5)):
            p = g.players[seat]
            self.assertEqual((g.actor, g.phase, g.turn_phase), (seat, "order", "beginning"))
            self.assertEqual(len(p.hand), 4)
            self.assertEqual({a.destination for a in g.legal_actions()}, {0, 1})
            g.apply(g.legal_actions()[-1])
            for n in range(2):
                self.assertEqual(g.phase, "chain")
                self.assertEqual(g.actor, seat)
                self.assertEqual(len(p.runes), n)
                self.assertEqual(len(p.hand), 4)
                g.apply(Action("pass"))
                self.assertEqual(g.actor, 1 - seat)
                g.apply(Action("pass"))
            self.assertEqual((g.phase, len(p.runes), len(p.hand)), ("main", expected, 5))
            self.assertTrue(all(r.ready for r in p.runes))
            g.apply(Action("end"))
        self.assertEqual((g.turn, g.phase, len(g.players[first].runes)), (3, "main", 6))
        g.check_invariants()

    def test_actual_channel_and_draw_order_through_rune_exhaustion(self):
        for seed in range(6):
            g = Duel(self.decks, seed)
            first = g.actor
            rune_order = [p.rune_deck[::-1] for p in g.players]
            draws = [p.deck[::-1] for p in g.players]
            g.apply(Action("mulligan"))
            g.apply(Action("mulligan"))
            for turn in range(1, 16):
                seat = (first + turn - 1) % 2
                p = g.players[seat]
                self.assertEqual((g.turn, g.actor, g.phase), (turn, seat, "main"))
                own_turn = (turn + 1) // 2
                self.assertEqual(p.hand[4:], draws[seat][:own_turn])
                count = min(12, 2 * own_turn + (seat != first))
                self.assertEqual([r.domain + " Rune" for r in p.runes], rune_order[seat][:count])
                self.assertTrue(all(r.ready for r in p.runes))
                self.assertEqual(p.rune_deck[::-1], rune_order[seat][count:])
                g.check_invariants()
                g.apply(Action("end"))

    def test_sequential_power_activations_return_after_all_untouched_runes(self):
        for order in (("Order", "Fury"), ("Fury", "Order")):
            g = Duel(self.decks, 0)
            p = g.players[0]
            untouched = []
            for domain in order:
                p.rune_deck.remove(domain + " Rune")
            untouched.extend(p.rune_deck[::-1])
            p.rune_deck.extend(domain + " Rune" for domain in reversed(order))
            g.channel(0, 2)
            for domain in order:
                add(p, "power", domain + " Rune")
            self.assertEqual(p.rune_deck[::-1], untouched + [d + " Rune" for d in order])
            g.channel(0, 12)
            self.assertEqual([r.domain for r in p.runes[-2:]], list(order))
            self.assertFalse(p.rune_deck)
            g.check_invariants()

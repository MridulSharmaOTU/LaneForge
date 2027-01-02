"""Disclosure and zone-change constraints consumed by Phase 3 search."""

from collections import Counter
import unittest

from game.field_effects import SANCTUM
from game.search_memory import Knowledge


def view(*, deck=30, hand=(), size=3, trash=(), runes=4, champion="Sett, Kingpin"):
    """Seat zero is the observer. Seat one has no readable private zones."""
    class Public(dict):
        def __getitem__(self, key):
            if key in ("hand", "deck", "rune_deck"):
                raise AssertionError("opponent private zone read")
            return super().__getitem__(key)

        def get(self, key, default=None):
            return self[key] if key in ("hand", "deck", "rune_deck") else super().get(key, default)

    common = dict(deck_size=deck, rune_deck_size=runes, trash=trash, gear=(), banishment=(),
                  champion=champion)
    return dict(players=[dict(common, hand=hand, hand_size=len(hand)),
                         Public(common, hand_size=size)], units=[], chain=[])


def event(kind, player=1, **kw):
    return dict(kind=kind, player=player, **kw)


class SearchMemoryTests(unittest.TestCase):
    def setUp(self):
        self.k = Knowledge(0)

    def update(self, before, after, *events):
        self.k.update(before, None, after, events)

    def test_reveal_then_discard_return_hide_and_reveal_again(self):
        first = ("Cleave", "Cleave", "Fight or Flight")
        self.update(view(), view(), event("reveal", zone="hand", cards=first))
        self.update(view(), view(size=2), event("discard", card="Cleave"))
        self.assertEqual(self.k.hands[1], Counter(["Cleave", "Fight or Flight"]))
        self.update(view(size=2), view(size=3), event("return", card="Pouty Poro"),
                    event("return", card="Sprite"))
        self.update(view(size=3), view(size=2), event("hide", field=1))
        self.assertEqual(self.k.hidden[1], {1: ("Fight or Flight",)})
        self.assertEqual(self.k.hands[1], Counter(["Cleave", "Pouty Poro"]))
        self.update(view(size=2), view(size=2, trash=("Fight or Flight",)),
                    event("reveal", field=1, cards=("Fight or Flight",)))
        self.assertFalse(self.k.hidden[1])
        self.assertEqual(self.k.minimum[1]["Cleave"], 2)

    def test_hidden_ambiguity_is_coupled_to_remaining_hand(self):
        shown = ("Hidden Blade", "Facebreaker", "Kinkou Monk")
        self.update(view(), view(size=2), event("reveal", zone="hand", cards=shown),
                    event("hide", field=0))
        self.assertEqual(self.k.hands[1], Counter(["Kinkou Monk"]))
        self.assertEqual(self.k.required_hand(1, {0: "Hidden Blade"}),
                         Counter(["Facebreaker", "Kinkou Monk"]))
        self.assertIsNone(self.k.required_hand(1, {0: "Tideturner"}))
        self.assertEqual(self.k.minimum[1], Counter(shown))
        self.update(view(size=2), view(size=1), event("play", source="hand", card="Facebreaker"))
        self.assertEqual(self.k.hidden[1], {0: ("Hidden Blade",)})
        self.update(view(size=1), view(size=1),
                    event("play", source="hidden", card="Hidden Blade", destination=0))
        self.assertEqual(self.k.hands[1], Counter(["Kinkou Monk"]))
        self.assertFalse(self.k.hidden[1])

    def test_known_copies_follow_recover_sabotage_and_vi(self):
        shown = ("Gust", "Gust", "Rebuke")
        self.update(view(), view(size=2, deck=31), event("reveal", zone="hand", cards=shown),
                    event("resolve", 0, card="Sabotage"),
                    event("recycle", count=1, cards=("Gust",)))
        self.assertEqual(self.k.hands[1], Counter(["Gust", "Rebuke"]))
        self.assertEqual(self.k.bottom[1], ["Gust"])
        self.update(view(size=2, deck=31), view(deck=32), event("recover", card="Cleave"),
                    event("activate", card="Vi, Destructive"),
                    event("recycle", count=1, cards=("Cleave",)))
        self.assertEqual(self.k.bottom[1], ["Cleave", "Gust"])
        self.assertEqual(self.k.hands[1]["Cleave"], 1)
        self.assertEqual(self.k.minimum[1]["Gust"], 2)

    def test_hero_return_does_not_force_an_extra_copy(self):
        self.update(view(size=0), view(size=1, champion=None),
                    event("play", card="Sett, Kingpin", source="champion"),
                    event("return", card="Sett, Kingpin"))
        self.assertEqual(self.k.minimum[1]["Sett, Kingpin"], 0)
        self.assertEqual(self.k.hands[1]["Sett, Kingpin"], 1)

    def test_own_mulligan_is_an_unordered_group_others_are_unknown(self):
        cards = ("Gust", "Cleave")
        self.k.update(view(hand=cards), dict(kind="mulligan", cards=cards),
                      view(hand=("Flash", "Rebuke")),
                      [event("draw", 0, count=2), event("mulligan", 0, count=2)])
        self.assertEqual(self.k.bottom[0], [("Cleave", "Gust")])
        self.update(view(), view(), event("draw", count=2), event("mulligan", count=2))
        self.assertEqual(self.k.bottom[1], [None, None])
        self.assertFalse(self.k.hands[1])

    def test_sanctum_partial_recycle_then_draw(self):
        look = dict(kind="keep", source=SANCTUM, cards=("Gust", "Cleave"))
        chosen = dict(kind="recycle", source=SANCTUM, cards=("Gust",))
        self.k.expose([look, chosen])
        self.assertEqual(self.k.top[0], ["Gust", "Cleave"])
        self.k.update(view(), chosen, view(), [event("resolve", 0, card=SANCTUM),
                      event("recycle", 0, count=1)], menu=[look, chosen])
        self.assertEqual((self.k.top[0], self.k.bottom[0]), (["Cleave"], ["Gust"]))
        self.k.update(view(), None, view(deck=29, hand=("Cleave",)), [event("draw", 0, count=1)])
        self.assertEqual((self.k.top[0], self.k.bottom[0]), ([], ["Gust"]))
        self.update(view(), view(), event("resolve", card=SANCTUM), event("recycle", count=1))
        self.assertEqual((self.k.top[1], self.k.bottom[1]), ([], [None]))

    def test_stacked_deck_chosen_card_private_and_remaining_group_shuffled(self):
        look = dict(kind="keep", source="Stacked Deck", card="Flash", cards=("Gust", "Flash", "Cleave"))
        self.k.update(view(), look, view(deck=29, hand=("Flash",)),
                      [event("resolve", 0, card="Stacked Deck"), event("recycle", 0, count=2)],
                      menu=[look])
        self.assertEqual((self.k.top[0], self.k.bottom[0]), ([], [("Cleave", "Gust")]))
        self.assertEqual(self.k.hands[0], Counter(["Flash"]))
        self.update(view(), view(deck=29, size=4), event("resolve", card="Stacked Deck"),
                    event("recycle", count=2))
        self.assertEqual(self.k.bottom[1], [None, None])
        self.assertFalse(self.k.hands[1])

    def test_aurora_public_order_then_unspecified_bottom_and_banishment(self):
        cards = ("Defy", "Discipline", "Mountain Drake")
        self.update(view(), view(), event("reveal", cards=cards))
        self.assertEqual(self.k.top[1], list(cards))
        self.update(view(), view(deck=29), event("resolve", card="Dazzling Aurora"),
                    event("banish", card="Mountain Drake"),
                    event("play", source="banishment", card="Mountain Drake"),
                    event("recycle", count=2))
        self.assertEqual(self.k.top[1], [])
        self.assertEqual(self.k.bottom[1], [("Defy", "Discipline")])
        self.assertEqual(self.k.minimum[1]["Mountain Drake"], 1)

    def test_rune_bottom_uses_payment_order_and_is_consumed_by_channel(self):
        self.update(view(runes=0), view(runes=2),
                    event("payment", recycled=(3, 9), recycled_order=("Mind Rune", "Fury Rune")))
        self.assertEqual(self.k.rune_bottom[1], ["Fury Rune", "Mind Rune"])
        self.update(view(runes=2), view(runes=2), event("recycle_rune", domain="Mind"),
                    event("channel", count=1))
        self.assertEqual(self.k.rune_bottom[1], ["Mind Rune", "Fury Rune"])
        self.update(view(runes=2), view(runes=0), event("channel", count=2))
        self.assertEqual(self.k.rune_bottom[1], [])

    def test_partial_draw_from_mixed_group_is_private(self):
        self.k.bottom = [[("Cleave", "Gust")], [("Cleave", "Gust")]]
        self.update(view(deck=2), view(deck=1, hand=("Gust",), size=4),
                    event("draw", 0, count=1), event("draw", 1, count=1))
        self.assertEqual(self.k.bottom[0], ["Cleave"])
        self.assertEqual(self.k.bottom[1], [None])
        self.assertFalse(self.k.hands[1])

    def test_known_draw_and_burnout(self):
        self.update(view(deck=0), view(deck=1), event("recycle", count=1, cards=("Gust",)))
        self.update(view(deck=1, trash=("Flash",)), view(deck=0, size=5),
                    event("draw", count=1), event("burn_out", recycled=1), event("draw", count=1))
        self.assertEqual(self.k.hands[1], Counter(["Gust", "Flash"]))
        self.assertEqual(self.k.bottom[1], [])

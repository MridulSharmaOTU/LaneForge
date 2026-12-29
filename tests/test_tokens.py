"""Limited choices, token identity, and pre-scoring triggers (CR 179, 437, 811, 816–817)."""

import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.state import Action, BASE, Permanent


class TokenTests(unittest.TestCase):
    def setUp(self):
        self.g = g = Duel((load_deck("kaisa"), load_deck("darius")), seed=1)
        self.take("mulligan", cards=())
        self.take("mulligan", cards=())
        if g.actor != 0:
            self.take("end")
        for p in g.players:
            p.deck.extend(p.hand)
            p.hand.clear()
        self.p = g.players[0]
        g.fields[0].name = "Bandle Tree"
        g.fields[1].name = "Windswept Hillock"

    def take(self, kind, **attrs):
        matches = [a for a in self.g.legal_actions()
                   if a.kind == kind and all(getattr(a, k) == v for k, v in attrs.items())]
        self.assertEqual(len(matches), 1, (kind, attrs, matches))
        self.g.apply(matches[0])
        self.g.check_invariants()

    def close(self):
        self.take("pass")
        self.take("pass")

    def play(self, name, location=None):
        p = self.g.players[self.g.actor]
        p.deck.remove(name)
        p.hand.append(name)
        self.take("play", card=name, destination=location, source="hand")

    def test_vision_is_private_and_resolves_after_priority_passes(self):
        self.p.energy = 5
        self.play("Jeweled Colossus", BASE)
        top = self.p.deck[-1]
        self.take("pass")
        self.assertEqual(self.g.actor, 1)
        self.assertFalse(any(a.kind == "keep" for a in self.g.legal_actions()))
        self.take("pass")
        self.assertEqual(self.g.actor, 0)
        self.assertEqual(self.g.legal_actions(), (Action("keep", top), Action("recycle", top)))
        self.take("recycle")
        self.assertEqual(self.p.deck[0], top)
        self.assertEqual(self.g.phase, "main")

    def test_vision_does_not_burn_out(self):
        self.p.energy = 5
        self.play("Jeweled Colossus", BASE)
        self.p.hand, self.p.deck = self.p.deck, []
        self.close()
        self.assertEqual(self.g.phase, "main")
        self.assertIsNone(self.g.winner)
        self.assertEqual(self.g.players[1].points, 0)

    def test_legion_recruits_do_not_count_as_played_cards(self):
        self.take("end")
        p = self.g.players[1]
        p.energy = 6
        p.power["Order"] = 1
        self.play("Faithful Manufactor", BASE)
        self.close()
        self.play("Vanguard Captain", BASE)
        self.close()
        recruits = [u for u in self.g.units.values() if u.name == "Recruit"]
        self.assertEqual(len(recruits), 3)
        self.assertTrue(all(not u.ready and u.location == BASE for u in recruits))
        self.assertEqual(p.played, 2)
        self.g.kill(recruits)
        self.assertFalse(p.trash)
        self.g.check_invariants()

    def test_sprite_call_chooses_at_resolution_and_expires_before_scoring(self):
        self.p.energy = 3
        self.play("Sprite Call")
        self.close()
        self.assertEqual(self.g.legal_actions(), (Action("summon", "Sprite", destination=BASE),))
        self.take("summon")
        sprite, = self.g.units.values()
        self.assertTrue(sprite.ready)
        self.take("move", target=sprite.id, destination=0)
        self.close()
        self.assertEqual(self.p.points, 1)
        self.take("end")
        self.take("end")
        self.assertTrue(self.g.beginning)
        self.assertTrue(sprite.ready)
        self.assertEqual(self.g.chain[-1].name, "Sprite")
        self.close()
        self.assertEqual(self.g.phase, "main")
        self.assertEqual(self.p.points, 1)
        self.assertFalse(self.g.units)
        self.assertIsNone(self.g.fields[0].controller)
        self.assertEqual(self.p.trash, ["Sprite Call"])

    def test_hidden_sprite_at_its_field_survives_current_temporary_window(self):
        # The original token's Temporary ability opens a chain before Hold.
        self.g.units[1] = Permanent(1, "Sprite", 0, 0)
        self.g.next_id = 2
        self.g.fields[0].controller = 0
        for card in ("Consult the Past", "Sprite Call"):
            self.p.deck.remove(card)
            self.p.hand.append(card)
            self.take("hide", card=card, destination=0)
        self.take("end")
        self.take("end")
        self.assertEqual(self.g.chain[-1].target, 1)
        self.take("play", card="Sprite Call", source="hidden")
        self.close()
        self.assertEqual(self.g.units[2].location, 0)
        self.assertEqual(self.g.fields[0].hidden[0][0], "Consult the Past")
        self.close()
        self.assertEqual(self.p.points, 1)
        self.assertEqual(list(self.g.units), [2])
        self.assertEqual(self.g.phase, "main")
        self.assertEqual(self.p.played, 1)

    def test_simultaneous_temporary_triggers_ordered_bottom_first(self):
        self.p.energy = 7
        self.p.power["Mind"] = 1
        self.play("Sprite Mother", BASE)
        self.close()
        self.play("Sprite Call")
        self.close()
        self.take("summon")
        self.take("end")
        self.take("end")
        self.assertEqual(self.g.phase, "order")
        self.assertEqual({a.target for a in self.g.legal_actions()}, {2, 3})
        self.take("order", target=3)
        self.close()
        self.assertEqual(set(self.g.units), {1, 3})
        self.close()
        self.assertEqual(set(self.g.units), {1})
        self.assertEqual(self.g.phase, "main")

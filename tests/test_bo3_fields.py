"""Play battlefield effects through the actual trigger, pass and resolution menus."""

from dataclasses import replace
from random import Random
import unittest

from game.decks import DECK_ALIASES, load_deck, validate_deck
from game.engine import Duel
from game.env import RiftboundEnv, _view
from game.field_effects import MONASTERY, SANCTUM, SIGIL, TREE, WARRENS
from game.state import BASE


def with_field(alias, field):
    deck = load_deck(alias)
    other = [f for f in deck.battlefields if f != field]
    return replace(deck, battlefields=(field, *other[:2]))


class FieldTests(unittest.TestCase):
    def start(self, field, alias="annie", other="yasuo", second="Windswept Hillock", *, manual=False):
        self.env = RiftboundEnv((with_field(alias, field), with_field(other, second)),
                                debug=True, manual_add=manual)
        self.env.reset(44)
        g = self.g = self.env.game
        self.p, self.q = g.players
        self.choose("mulligan", cards=())
        self.choose("mulligan", cards=())
        for p in g.players:
            p.deck.extend(p.hand)
            p.hand.clear()
        return g

    def give(self, name, seat=0):
        p = self.g.players[seat]
        p.deck.remove(name)
        p.hand.append(name)

    def place(self, name="Pouty Poro", seat=0, where=BASE):
        self.g.players[seat].deck.remove(name)
        if where != BASE:
            self.g.fields[where].controller = seat
        return self.g.enter(name, seat, where, True)

    def choose(self, kind, **args):
        menu = self.g.legal_actions()
        options = [i for i, a in enumerate(menu) if a.kind == kind and all(
            getattr(a, k) == v for k, v in args.items())]
        self.assertEqual(len(options), 1, (kind, args, menu))
        return self.env.step(options[0])

    def passes(self):
        self.choose("pass")
        return self.choose("pass")

    def capture(self, name="Pouty Poro"):
        u = self.place(name)
        self.choose("move", target=u.id, destination=0)
        self.assertEqual(self.g.phase, "showdown")
        self.passes()
        self.assertEqual(self.g.fields[0].controller, 0)

    def test_can_select_any_registered_field(self):
        for alias in DECK_ALIASES:
            for field in load_deck(alias).battlefields:
                with self.subTest(alias=alias, field=field):
                    validate_deck(with_field(alias, field))

    def test_monastery_spends_on_finalization_including_from_base(self):
        g = self.start(MONASTERY)
        buffed = self.place()
        enemy = self.place("Stalwart Poro", 1)
        buffed.buff = enemy.buff = True
        self.capture()
        self.assertFalse(g.chain)
        self.assertEqual({(a.kind, a.target) for a in g.legal_actions()},
                         {("spend_buff", buffed.id), ("decline", None)})
        self.choose("spend_buff", target=buffed.id)
        self.assertFalse(buffed.buff)
        self.assertTrue(enemy.buff)
        self.assertFalse(self.p.hand)
        self.assertEqual(g.chain[-1].name, MONASTERY)
        self.assertIsNone(g.chain[-1].target)
        self.passes()
        self.assertEqual(len(self.p.hand), 1)

    def test_monastery_decline_and_unaffordable_no_trigger(self):
        for available in (True, False):
            with self.subTest(available=available):
                g = self.start(MONASTERY)
                unit = self.place()
                unit.buff = available
                self.capture()
                if available:
                    self.choose("decline")
                self.assertEqual(unit.buff, available)
                self.assertFalse(self.p.hand)
                self.assertEqual(g.phase, "main")
                self.assertFalse(g.chain)

    def test_monastery_orders_with_sett(self):
        g = self.start(MONASTERY, "sett")
        source = self.place("Pit Rookie")
        source.buff = True
        self.capture("Cithria of Cloudfield")
        self.assertEqual(g.phase, "order")
        self.choose("order", card=MONASTERY)
        self.choose("spend_buff", target=source.id)
        self.assertEqual([x.name for x in g.chain], [MONASTERY, self.p.legend])
        self.passes()
        self.passes()
        self.assertEqual(len(self.p.hand), 1)

    def test_sigil_uses_exact_own_rune_at_resolution_and_never_adds_power(self):
        for spent in (False, True):
            with self.subTest(spent=spent):
                g = self.start(SIGIL, "missfortune")
                g.channel(1, 2)
                rune = self.p.runes[1]
                rune.ready = not spent
                deck = self.p.rune_deck.copy()
                self.capture("Mountain Drake")
                self.assertEqual(g.chain[-1].name, SIGIL)
                self.assertFalse(g.chain[-1].runes)
                self.passes()
                self.assertIsNone(g.priority)
                self.assertEqual([a.rune_uid for a in g.legal_actions()],
                                 [r.uid for r in self.p.runes])
                self.choose("recycle_rune", rune_uid=rune.uid)
                self.assertEqual(self.p.rune_deck, [rune.domain + " Rune", *deck])
                self.assertEqual(len(self.p.runes), 1)
                self.assertFalse(self.p.energy or self.p.power)
                self.assertEqual(next(e["rune"] for e in g.events
                                      if e["kind"] == "recycle_rune"), rune.uid)

    def test_sigil_can_lose_all_available_runes_in_response(self):
        g = self.start(SIGIL, "missfortune", manual=True)
        self.capture("Mountain Drake")
        for rune in list(self.p.runes):
            self.choose("add", source="power", rune_uid=rune.uid)
        self.assertEqual(len(self.p.runes), 0)
        self.passes()
        self.assertEqual(g.phase, "main")
        self.assertEqual(len(self.p.rune_deck), 12)
        self.assertEqual(self.p.power.total(), 2)

    def sanctum(self, top):
        g = self.start(SANCTUM, "kaisa")
        unit = self.place("Pouty Poro")
        for name in top:
            self.p.deck.remove(name)
        if len(top) < 2:
            self.p.trash.extend(self.p.deck)
            self.p.deck.clear()
        self.p.deck.extend(reversed(top))
        self.choose("move", target=unit.id, destination=0)
        self.passes()
        self.assertEqual(g.chain[-1].name, SANCTUM)
        _, _, _, _, info = self.passes()
        self.assertFalse(any(e["kind"] == "reveal" for e in info["events"]))
        return g

    def test_sanctum_all_five_outcomes_private_and_ordered(self):
        a, b = "Cleave", "Void Seeker"
        choices = [("keep", (a, b)), ("keep", (b, a)), ("recycle", (a,)),
                   ("recycle", (b,)), ("recycle", (a, b))]
        for kind, cards in choices:
            with self.subTest(choice=cards):
                g = self.sanctum((a, b))
                self.assertEqual(g.actor, 0)
                self.assertEqual([(x.kind, x.cards) for x in g.legal_actions()], choices)
                self.assertNotIn("deck", _view(g, 1)["players"][0])
                rest = self.p.deck[:-2]
                if kind == "keep":
                    expected = [*rest, *reversed(cards)]
                else:
                    recycled = list(cards)
                    rng = Random()
                    rng.setstate(g.rng.getstate())
                    rng.shuffle(recycled)
                    expected = [*recycled, *rest, *(c for c in (a, b) if c not in cards)]
                _, _, _, _, info = self.choose(kind, cards=cards)
                self.assertEqual(self.p.deck, expected)
                self.assertFalse(any("cards" in e or e.get("card") in (a, b)
                                     for e in info["events"]))

    def test_sanctum_empty_short_and_duplicate_tops(self):
        for top, count in [((), 0), (("Cleave",), 2), (("Cleave", "Cleave"), 3)]:
            with self.subTest(top=top):
                g = self.sanctum(top)
                self.assertEqual(self.q.points, 0)
                self.assertEqual(len(g.resolving), count)
                if count:
                    self.choose("recycle", cards=("Cleave",))
                self.assertEqual(g.phase, "main")

    def test_warrens_discard_before_draw_then_scrapheap_trigger(self):
        g = self.start(WARRENS)
        self.give("Scrapheap")
        self.capture()
        self.passes()
        self.assertEqual(g.phase, "resolve")
        self.choose("discard", card="Scrapheap")
        kinds = [e["kind"] for e in g.events]
        self.assertLess(kinds.index("discard"), kinds.index("draw"))
        self.assertIn("Scrapheap", self.p.trash)
        self.assertEqual(g.chain[-1].name, "Scrapheap")
        self.assertEqual(len(self.p.hand), 1)
        self.passes()
        self.assertEqual(len(self.p.hand), 2)

    def test_warrens_with_empty_hand_and_no_trigger_for_hold(self):
        g = self.start(WARRENS, "kaisa")
        self.capture()
        self.passes()
        self.assertEqual((len(self.p.hand), self.p.points), (1, 1))
        self.choose("end")
        self.choose("end")
        self.assertEqual((g.phase, self.p.points, len(self.p.hand)), ("main", 2, 2))

    def test_warrens_on_last_point_conquest_with_draw_instead(self):
        g = self.start(WARRENS)
        self.p.points = g.goal - 1
        self.capture()
        self.assertEqual(len(self.p.hand), 1)
        self.assertEqual(g.chain[-1].name, WARRENS)
        self.passes()
        self.choose("discard")
        self.assertEqual((len(self.p.hand), self.p.points), (1, g.goal - 1))

    def test_tree_triggers_above_spell_and_survives_counter(self):
        g = self.start(TREE, "yasuo")
        g.channel(0, 4)
        g.channel(1, 5)
        unit = self.place("Stalwart Poro", where=0)
        self.give("En Garde")
        self.give("En Garde")
        self.give("Defy", seat=1)
        self.choose("play", card="En Garde", target=unit.id)
        self.assertEqual([item.name for item in g.chain], ["En Garde", TREE])
        self.choose("pass")
        self.choose("play", card="Defy")
        self.passes()
        self.assertEqual([item.name for item in g.chain], [TREE])
        self.passes()
        self.assertEqual(len(self.p.hand), 2)
        self.choose("play", card="En Garde", target=unit.id)
        self.assertEqual([item.name for item in g.chain], ["En Garde"])
        self.passes()
        self.choose("end")
        self.assertFalse(g.tree_triggered)

    def test_tree_triggers_separately_for_both_players_in_one_showdown(self):
        g = self.start(TREE, "yasuo")
        g.channel(1, 3)
        self.give("En Garde")
        self.give("En Garde", seat=1)
        defender = self.place("Stalwart Poro", seat=1, where=0)
        attacker = self.place("Stalwart Poro")
        self.choose("move", target=attacker.id, destination=0)
        self.choose("play", card="En Garde", target=attacker.id)
        self.assertEqual(g.chain[-1].owner, 1)  # defending battlefield's controller
        self.assertEqual(g.actor, 1)
        self.choose("play", card="En Garde", target=defender.id)
        self.assertEqual(_view(g, 0)["fields"][0]["dreamed"], (0, 1))
        self.passes()
        self.assertEqual((len(self.p.hand), len(self.q.hand)), (0, 1))
        self.passes()
        self.passes()
        self.assertEqual((len(self.p.hand), len(self.q.hand)), (1, 1))

    def test_tree_two_separate_locations_one_multitarget_spell(self):
        g = self.start(TREE, second=TREE)
        first, second = self.place(where=0), self.place(where=1)
        self.give("Flash")
        self.choose("play", card="Flash", target=first.id, extra=(second.id,))
        self.assertEqual(g.phase, "order")
        self.choose("order", destination=1)
        self.assertEqual([x.location for x in g.chain[-2:]], [1, 0])
        self.passes()
        self.passes()
        self.assertEqual(len(self.p.hand), 2)

    def test_tree_duplicate_targets_on_same_field_draw_only_one(self):
        g = self.start(TREE)
        first, second = self.place(where=0), self.place(where=0)
        self.give("Flash")
        self.choose("play", card="Flash", target=first.id, extra=(second.id,))
        self.assertEqual([x.name for x in g.chain], ["Flash", TREE])

    def test_tree_ignores_costs_and_non_targets(self):
        g = self.start(TREE, "sett")
        cost = self.place("Pit Rookie", where=0)
        cost.buff = True
        target = self.place("Cithria of Cloudfield")
        self.give("Call to Glory")
        self.choose("play", card="Call to Glory", target=target.id, extra=(cost.id,))
        self.assertFalse(cost.buff)
        self.assertEqual([x.name for x in g.chain], ["Call to Glory"])
        self.assertFalse(g.tree_triggered)

    def test_facedown_disclosed_to_both_on_control_loss(self):
        g = self.start(TREE)
        unit = self.place(where=0)
        self.give("Fight or Flight")
        self.choose("hide", card="Fight or Flight", destination=0)
        self.assertFalse(any(e["kind"] == "reveal" for e in g.events))
        self.assertEqual(_view(g, 1)["fields"][0]["hidden"], ((None, 1),))
        self.choose("move", target=unit.id, destination=BASE)
        reveal, = [e for e in g.events if e["kind"] == "reveal"]
        self.assertEqual((reveal["player"], reveal["field"], reveal["cards"]),
                         (0, 0, ("Fight or Flight",)))
        self.assertIn("Fight or Flight", self.p.trash)
        self.assertFalse(g.fields[0].hidden)

    def test_victory_reveals_facedown_cards_but_truncation_does_not(self):
        for cap in (True, False):
            with self.subTest(cap=cap):
                g = self.start(TREE, "missfortune")
                self.place("Mountain Drake", where=0)
                self.place("Stalwart Poro", 1, 1)
                self.give("Fight or Flight")
                self.choose("hide", card="Fight or Flight", destination=0)
                if cap:
                    self.env.max_steps = self.env.steps + 1
                else:
                    self.q.points = g.goal - 1  # winning hold
                obs, _, done, truncated, info = self.choose("end")
                self.assertEqual((done, truncated), (not cap, cap))
                hidden, = obs["state"]["fields"][0]["hidden"]
                self.assertEqual(hidden, (None if cap else "Fight or Flight", 1))
                reveals = [(e["player"], e["field"], e["cards"]) for e in info["events"]
                           if e["kind"] == "reveal"]
                self.assertEqual(reveals, [] if cap else [(0, 0, ("Fight or Flight",))])

    def test_windswept_hillock_allows_ganking_only_while_here(self):
        g = self.start("Windswept Hillock", "kaisa", second=WARRENS)
        unit = self.place(where=0)
        self.choose("move", target=unit.id, destination=1)
        self.passes()
        self.passes()
        unit.ready = True
        options = [a.destination for a in g.legal_actions() if a.kind == "move"]
        self.assertEqual(options, [BASE])

    def test_both_obelisks_affect_each_first_turn_even_when_controlled(self):
        g = self.start("Obelisk of Power", "kaisa", second="Obelisk of Power")
        self.choose("order", destination=1)
        self.passes()
        self.passes()
        self.assertEqual(len(self.p.runes), 4)
        self.place(where=0)
        self.choose("end")
        self.assertEqual(g.chain[-1].owner, 0)
        self.passes()
        self.passes()
        self.assertEqual((len(self.p.runes), len(self.q.runes)), (4, 5))
        self.choose("end")
        self.assertEqual(len(self.p.runes), 6)
        self.assertEqual(g.phase, "main")

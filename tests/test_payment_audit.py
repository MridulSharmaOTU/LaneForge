"""Exhaustively compare small payments with independent source assignments."""

from collections import Counter
from copy import deepcopy
from itertools import permutations, product
import unittest

from tests.fixtures import load_deck
from game.engine import Duel
from game.payment import add, can_pay, pay, rune_options
from game.state import Action, Cost, Permanent, Player, Rune


def _possible(sources, domains, matching, tax, spell):
    """Try every way of assigning distinct power sources to the printed cost and tax."""
    for assignment in permutations(sources, matching + tax):
        if not spell and any(d == "Spell" for d, _ in assignment):
            continue
        if all(d in ("Any", "Spell") or d in domains for d, _ in assignment[:matching]):
            yield sum(recycles for _, recycles in assignment)


class PaymentAudit(unittest.TestCase):
    def test_matching_and_untyped_costs_against_assignment_oracle(self):
        # One slot per domain, each absent, exhausted, or ready. Include
        # unrestricted power, spell-only power, seals and an off-domain source.
        runes = (None, False, True)
        for fury, mind, pool, gear, spell, demand, tax in product(
            runes, runes, ((), ("Any",), ("Spell",), ("Fury", "Any"), ("Order", "Spell")),
            (False, True), (False, True), range(3), range(2),
        ):
            p = Player("Kai'Sa, Daughter of the Void", None, legend_ready=False)
            p.runes = [Rune(d, ready) for d, ready in (("Fury", fury), ("Mind", mind))
                       if ready is not None]
            p.power.update(pool)
            p.gear[1] = Permanent(1, "Seal of Rage", 0, ready=gear)
            sources = [(r.domain, True) for r in p.runes] + [(d, False) for d in pool]
            if gear:
                sources.append(("Fury", False))
            supply = sum(r.ready for r in p.runes)
            for domain in ("Fury", "Mind", "Fury|Mind", "None"):
                accepted = ("Fury", "Mind", "Order") if domain == "None" else domain.split("|")
                least = min(_possible(sources, accepted, demand, tax, spell), default=None)
                for energy in range(4):
                    cost = Cost(energy, domain, demand, tax, spell)
                    valid = least is not None and energy <= supply
                    if can_pay(p, cost) != valid:
                        self.fail(f"Affordability disagrees for {p!r}, {cost!r}")
                    if not valid:
                        continue
                    actual = deepcopy(p)
                    runes_before = actual.runes.copy()
                    pay(actual, cost)
                    # References include recycled runes so we can count each
                    # energy activation, even on a rune used for Power too.
                    self.assertEqual(supply - sum(r.ready for r in runes_before), energy)
                    self.assertEqual(actual.energy, 0)
                    self.assertEqual(len(actual.rune_deck), least)
                    spent = (Counter(pool) - actual.power)
                    spent.update(name.removesuffix(" Rune") for name in actual.rune_deck)
                    if gear and not actual.gear[1].ready:
                        spent["Fury"] += 1
                    self.assertEqual(spent.total(), demand + tax)
                    self.assertTrue(any(True for _ in _possible(
                        [(d, False) for d in spent.elements()], accepted, demand, tax, spell
                    )))
                    self.assertFalse(any(n < 0 for n in actual.power.values()))

    def test_only_the_selected_rune_leaves_play(self):
        p = Player("Lee Sin, Blind Monk", None)
        p.runes = [Rune("Body", uid=7), Rune("Body", uid=9), Rune("Calm", False, uid=10)]
        self.assertCountEqual(rune_options(p), [
            ("energy", "Body Rune", 7), ("power", "Body Rune", 7),
            ("energy", "Body Rune", 9), ("power", "Body Rune", 9),
            ("power", "Calm Rune", 10),
        ])
        add(p, "power", "Body Rune", rune_uid=9)
        self.assertEqual([r.uid for r in p.runes], [7, 10])
        self.assertTrue(p.runes[0].ready)
        add(p, "energy", "Body Rune", rune_uid=7)
        before = deepcopy(p)
        for mode, name, uid in (("power", "Body Rune", 9), ("energy", "Body Rune", 7),
                                ("power", "Calm Rune", 7)):
            with self.assertRaises(ValueError):
                add(p, mode, name, rune_uid=uid)
            self.assertEqual(p, before)
        add(p, "power", "Body Rune", rune_uid=7)
        self.assertEqual(p.energy, 1)
        self.assertEqual(p.power["Body"], 2)

    def test_sona_does_not_retarget_an_identical_rune_after_recycling(self):
        # CR 355, 359.3.e, 430. Declare targets first. Exhaust both in
        # response, then recycle one of them. A third exhausted copy with
        # the same domain must remain exhausted.
        deck = load_deck("leesin")
        g = Duel((deck, deck), seed=31, manual_add=True)
        for f in g.fields:
            f.name = "Grove of the God-Willow"
        for _ in range(2):
            g.apply(Action("mulligan"))
        seat = g.actor
        p = g.players[seat]
        g.channel(seat, 12)
        runes = [r for r in p.runes if r.domain == "Body"]
        a, b, c = runes[:3]
        name = "Sona, Harmonious"
        (p.hand if name in p.hand else p.deck).remove(name)
        g.units[g.next_id] = Permanent(g.next_id, name, seat, 0)
        g.next_id += 1
        g.fields[0].controller = seat
        g.apply(Action("end"))
        for r in (a, b):
            g.apply(Action("select_rune", name, rune_uid=r.uid))
        g.apply(Action("finish_targets", name))
        for r in (a, b, c):
            g.apply(Action("add", "Body Rune", "energy", rune_uid=r.uid))
        g.apply(Action("add", "Body Rune", "power", rune_uid=b.uid))
        self.assertEqual(g.actor, seat)
        self.assertEqual((p.energy, p.power["Body"]), (3, 1))
        self.assertEqual(g.chain[-1].runes, (a.uid, b.uid))
        g.apply(Action("pass"))
        g.apply(Action("pass"))
        self.assertTrue(a.ready)
        self.assertFalse(c.ready)
        self.assertNotIn(b.uid, [r.uid for r in p.runes])
        self.assertEqual(p.rune_deck, ["Body Rune"])
        self.assertEqual((p.energy, p.power.total()), (0, 0))
        g.check_invariants()

    def test_seals_generate_their_own_domains_once(self):
        for name, domain, other in (("Seal of Focus", "Calm", "Body"),
                                    ("Seal of Strength", "Body", "Calm")):
            p = Player("Lee Sin, Blind Monk", None)
            p.gear[1] = Permanent(1, name, 0, ready=True)
            self.assertFalse(can_pay(p, Cost(domain=other, power=1)))
            self.assertTrue(can_pay(p, Cost(domain=domain, power=1)))
            add(p, "power", name)
            self.assertEqual(p.power[domain], 1)
            self.assertFalse(can_pay(p, Cost(domain=domain, power=2)))
            pay(p, Cost(domain="Body|Calm", power=1))
            self.assertFalse(can_pay(p, Cost(any_power=1)))

    def test_universal_power_does_not_cancel_energy_or_restrictions(self):
        p = Player("Kai'Sa, Daughter of the Void", None)
        p.power.update({"Any": 2, "Spell": 1})
        self.assertFalse(can_pay(p, Cost(1)))
        self.assertFalse(can_pay(p, Cost(domain="Mind", power=2, any_power=1)))
        pay(p, Cost(domain="Mind", power=1, any_power=1))
        self.assertEqual(p.power, Counter(Spell=1))
        self.assertTrue(p.legend_ready)
        self.assertFalse(can_pay(p, Cost(any_power=1)))
        pay(p, Cost(domain="Fury", power=1, any_power=1, spell=True))
        self.assertFalse(p.legend_ready)
        self.assertEqual(p.power.total(), 0)

    def test_invalid_costs_fail_atomically(self):
        p = Player("Lee Sin, Blind Monk", None, runes=[Rune("Body")])
        p.power.update({"Any": 1})
        before = deepcopy(p)
        for cost in (Cost(domain="Invalid", power=1), Cost(-1), Cost(1.0), Cost(True),
                     Cost(domain="Body", power=0.5), Cost(any_power=-1)):
            with self.subTest(cost=cost):
                self.assertFalse(can_pay(p, cost))
                with self.assertRaises(ValueError):
                    pay(p, cost)
                self.assertEqual(p, before)

"""Check the training economy independently of policy sampling or model weights."""

import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.review_data import load_review
from game.rewards import (Ledger, RewardStream, load_config, net, point_key, review_units,
                          settled_rewards)


REPLAYS = Path(__file__).resolve().parents[1] / "examples" / "replays"
RESOURCES = REPLAYS.parents[1] / "resources"
EMPTY = ({}, {})


def board(points=(0, 0), hands=(4, 4), units=(), active=0):
    """Only the public data required by the ledger is present."""
    return dict(goal=8, fields=[dict(name="Reaver's Row"), dict(name="Targon's Peak")],
                turn_player=active,
                players=[dict(points=p, hand_size=h) for p, h in zip(points, hands)],
                units=[dict(owner=s, might=m, damage=d) for s, m, d in units])


def event(kind, player, turn=1, **data):
    return dict(kind=kind, player=player, turn=turn, **data)


class EconomyTests(unittest.TestCase):
    def test_penalty_presets_and_legacy_checkpoint_scales(self):
        normal = load_config()
        control = load_config(RESOURCES / "rewards-outcome.json")
        reduced = load_config(RESOURCES / "rewards-tempered.json")
        self.assertEqual(normal["overcommit"], 2)
        for k, v in normal.items():
            self.assertEqual(control[k], 100 if k == "win" else 0)
            self.assertAlmostEqual(reduced[k], v / 5 if k in {"energy", "power", "overcommit"} else v)
        for preset in (normal, control, reduced):
            old = {k: v for k, v in preset.items() if k != "overcommit"}
            self.assertAlmostEqual(load_config(old)["overcommit"], preset["overcommit"])

    def test_defaults_and_partial_overrides_are_independent(self):
        weights = load_config()
        for key in ("energy", "might", "damage", "cards"):
            self.assertEqual(weights[key], 1)
        self.assertEqual(weights["power"], 1.5)
        self.assertEqual([weights[f"point_{n}"] for n in range(1, 7)], [1, 1, 1, 2, 2, 3])
        weights["energy"] = 14
        with TemporaryDirectory() as folder:
            path = Path(folder) / "weights.json"
            overrides = {"combat": 4.5, "might": 0}
            path.write_text(json.dumps(overrides), encoding="utf-8")
            self.assertEqual(load_config(path), load_config(overrides))
            self.assertEqual(load_config(str(path)), load_config() | overrides)
        self.assertEqual(load_config()["energy"], 1)

    def test_invalid_weights_are_rejected_and_tiny_win_stays_finite(self):
        for config in ([], {"typo": 1}, {"win": 0}, {"power": True}, {"power": "2"},
                       {"might": -1}, {"energy": math.nan}, {"cards": math.inf}, {"combat": 1e101}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                load_config(config)
        stream = RewardStream({"win": 5e-324})
        self.assertEqual(stream.step(EMPTY), (0, 0))
        for pair in [({"energy": 1, "penultimate": 1}, {}), ({"win": 1}, {})]:
            self.assertTrue(all(map(math.isfinite, stream.step(pair))))

    def test_points_shift_for_automatic_arena_points_and_extra_climb_points(self):
        for goal, arenas, expected in (
            (8, 0, [1, 2, 3, 4, 5, 6]), (8, 1, [1, 2, 3, 4, 6]), (8, 2, [1, 2, 3, 6]),
            (9, 0, [1, 2, 3, 4, 5, 5, 6]), (9, 1, [1, 2, 3, 4, 5, 6]),
            (10, 0, [1, 2, 3, 4, 5, 5, 5, 6]),
        ):
            with self.subTest(goal=goal, arenas=arenas):
                tiers = [point_key(score, goal, arenas) for score in range(arenas + 1, goal + 2)]
                self.assertEqual(tiers, [f"point_{n}" for n in expected] + [None] * 3)

    def test_net_is_signed_and_ordinary_omits_only_outcome_credits(self):
        weights = load_config({"win": 30, "penultimate": 15, "combat": 2})
        pair = (dict(energy=2, power=3, cards=-1, combat=1, win=1, penultimate=1),
                dict(might=2, damage=3, cards=1))
        self.assertEqual(net(pair, weights, ordinary=True), 1.5)
        self.assertEqual(net(pair, weights), 46.5)
        self.assertEqual(net(pair[::-1], weights), -46.5)

    def test_spending_does_not_outweigh_the_game_and_credit_is_transferred_once(self):
        for seat in (0, 1):
            for advance, fraction in ((0, 0), (50, .5), (200, .75)):
                stream = RewardStream({"win": 100, "penultimate": advance})
                sign = 1 if seat == 0 else -1
                rewards = []
                for row in ({"power": -10_000}, {"penultimate": 1}, {"win": 1}):
                    pair = (row, {}) if seat == 0 else ({}, row)
                    reward = stream.step(pair)
                    self.assertEqual(reward[0], -reward[1])
                    rewards.append(reward[0])
                self.assertEqual(rewards, [sign * -.25, sign * fraction, sign * (1 - fraction)])
                self.assertGreater(sign * sum(rewards), 0)


class LedgerTests(unittest.TestCase):
    def test_payment_is_spent_cost_not_floating_energy_or_recycled_rune_count(self):
        ledger = Ledger(board())
        self.assertEqual(ledger.entries, [EMPTY])
        self.assertEqual(ledger.step(board(), [event("mulligan", 0), event("add", 0)]), EMPTY)
        pair = ledger.step(board(hands=(5, 3)), [
            event("payment", 1, energy=3, power=1, any_power=2, recycled=(7,)),
            event("payment", 1, energy=0, power=0, any_power=1),
            event("return", 0), event("empty_pools", None),
        ])
        self.assertEqual(pair, ({"cards": 1}, {"energy": 3, "power": 4, "cards": -1}))

    def test_damage_healing_and_end_of_turn_board_deltas_do_not_double_count(self):
        ledger = Ledger(board())
        boosted = board(units=[(0, 9, 1), (1, 4, 20)])
        self.assertEqual(ledger.step(boosted, []), ({"damage": 4}, {"damage": 1}))
        self.assertEqual(ledger.step(boosted, []), EMPTY)
        # The expiration snapshot can differ from both the boosted unit and
        # the next decision's board. Later beginning effects must wait.
        after = board(units=[(0, 5, 0), (1, 2, 0)], active=1)
        events = [event("heal_all", None), event("expire", None, might=(5, 0)),
                  event("phase", 1, turn=2, phase="beginning")]
        self.assertEqual(ledger.step(after, events), ({"damage": -4, "might": 5}, {"damage": -1}))
        expiration = event("expire", None, turn=2, might=(5, 2))
        self.assertEqual(ledger.step(after, [expiration]), ({}, {"might": 2}))
        self.assertEqual(ledger.step(after, [expiration]), EMPTY)
        self.assertEqual(ledger.step(board(), [event("expire", None, might=(0, 0))]),
                         ({"might": -5}, {"might": -2}))

    def test_only_winning_a_combat_counts_as_combat(self):
        ledger = Ledger(board())
        events = [event("showdown_result", 0), event("combat_result", None),
                  event("control", 0), event("combat_result", 1)]
        self.assertEqual(ledger.step(board(), events), ({}, {"combat": 1}))

    def test_penultimate_is_contingent_on_that_players_next_turn(self):
        for turn, winner, confirmed in ((5, 0, False), (6, 1, False), (7, 0, True), (9, 0, False)):
            with self.subTest(turn=turn, winner=winner):
                ledger = Ledger(board(points=(6, 7)))
                first = ledger.step(board(points=(7, 7)), [
                    event("score", 0, turn=5, points=1, field=0, method="conquer")])
                self.assertEqual(first, EMPTY)
                self.assertEqual(ledger.settled(), [EMPTY, EMPTY])
                ledger.step(board(points=(8, 7) if winner == 0 else (7, 8), active=winner), [
                    event("phase", winner, turn=turn, phase="scoring"),
                    event("score", winner, turn=turn, points=1, field=0, method="hold"),
                    event("victory", winner, turn=turn),
                ])
                settled = ledger.settled()
                self.assertEqual(settled[1], ({"penultimate": 1}, {}) if confirmed else EMPTY)
                self.assertEqual(settled[-1][winner], {"win": 1})
                self.assertEqual(ledger.settled(), settled)
                self.assertEqual(first, EMPTY)

    def test_burn_out_credits_opponent_and_can_set_up_their_immediately_following_turn(self):
        ledger = Ledger(board(points=(0, 6)))
        ledger.step(board(points=(0, 7)), [event("burn_out", 0, points=1)])
        ledger.step(board(points=(0, 8), active=1), [
            event("phase", 1, turn=2, phase="scoring"),
            event("score", 1, turn=2, points=1, field=1, method="hold"),
            event("victory", 1, turn=2),
        ])
        self.assertEqual(ledger.settled(), [EMPTY, ({}, {"penultimate": 1}), ({}, {"win": 1})])

    def test_compressed_burn_out_cannot_confirm_an_immediate_penultimate(self):
        ledger = Ledger(board(points=(0, 5)))
        ledger.step(board(points=(0, 8)), [event("burn_out", 0, points=3), event("victory", 1)])
        self.assertEqual(ledger.settled(), [EMPTY, ({}, {"point_6": 1, "win": 1})])


class CaptureCostTests(unittest.TestCase):
    def push(self, *, double=False, energy=2, power=2, goal=8):
        opening = board(points=(goal - 2, 4))
        opening["goal"] = goal
        if double:
            opening["fields"][1]["controller"] = 0
        ledger = Ledger(opening)
        # An earlier unrelated play, then a paid opener and a second payment
        # in the actual showdown. Defender spending belongs to the defender.
        ledger.step(opening, [event("payment", 0, energy=9, power=0, any_power=0),
                              event("priority", 0, window="main")])
        ledger.step(opening, [event("payment", 0, energy=energy, power=0, any_power=0),
                              event("priority", 1, window="chain")])
        ledger.step(opening, [event("showdown", 0, field=0),
                              event("payment", 1, energy=6, power=1, any_power=0)])
        ledger.step(opening, [event("payment", 0, energy=0, power=power // 2,
                                    any_power=power - power // 2)])
        ledger.step(opening, [event("control", 0, field=0),
                              event("score", 0, field=0, points=1, method="conquer")])
        self.assertFalse(ledger.excess)
        self.assertIsNone(ledger.confirmed)
        return ledger

    def finish(self, ledger, *, holds=0, loss=False, clear_before=False):
        clear = [event("control", None, field=1)] if clear_before else []
        ledger.step(board(), clear + [event("phase", 1, 2, phase="awaken")])
        if loss:
            ledger.step(board(), [event("victory", 1, 2)])
            return
        ledger.step(board(), [event("phase", 0, 3, phase="scoring")])
        if holds:
            ledger.step(board(), [event("score", 0, 3, points=1, method="hold", field=i)
                                  for i in range(holds)] + [event("victory", 0, 3)])
        else:
            # First conquest gives a draw, second awards the winning point.
            ledger.step(board(), [event("score", 0, 3, points=0, method="conquer", field=0)])
            ledger.step(board(), [event("score", 0, 3, points=1, method="conquer", field=1),
                                  event("victory", 0, 3)])

    def test_decisive_hold_is_worth_full_setup_even_after_expensive_commitment(self):
        for goal in (8, 9, 10):
            for double in (False, True):
                ledger = self.push(double=double, goal=goal)
                self.finish(ledger, holds=1)
                self.assertEqual(ledger.confirmed, (0, 5))
                self.assertEqual(ledger.settled()[5][0], {"penultimate": 1})
                self.assertFalse(ledger.excess)

    def test_unneeded_high_spend_is_charged_to_its_own_choices(self):
        for loss in (False, True):
            ledger = self.push(energy=3)
            self.finish(ledger, loss=loss)
            self.assertIsNone(ledger.confirmed)
            settled = ledger.settled()
            self.assertEqual(settled[1], ({"energy": 9}, {}))
            self.assertEqual(settled[2], ({"energy": 3, "overcommit": -1}, {}))
            self.assertEqual(settled[3], ({}, {"energy": 6, "power": 1}))
            self.assertEqual(settled[4], ({"power": 2, "overcommit": -3}, {}))
            self.assertEqual(net(settled[2], load_config()) + net(settled[4], load_config()), -2)
            self.assertEqual(settled[-1][int(loss)], {"win": 1})
            self.assertEqual(ledger.entries[-1][0]["overcommit"], -4)
            self.assertEqual(ledger.settled(), settled)
            for preset in (None, RESOURCES / "rewards-tempered.json", RESOURCES / "rewards-outcome.json"):
                live = RewardStream(preset)
                total = sum(live.step(pair)[0] for pair in ledger.entries)
                rewards = settled_rewards(ledger, preset)
                self.assertAlmostEqual(total, sum(a for a, _ in rewards))
                self.assertTrue(all(a == -b for a, b in rewards))
                self.assertGreaterEqual(total * (-1 if loss else 1), .75)
            self.assertTrue(all(a == 0 for a, _ in rewards[:-1]))
            self.assertEqual(rewards[-1][int(loss)], 1.)

    def test_control_at_handoff_protects_double_threat_even_if_broken(self):
        for holds, loss in ((2, False), (0, False), (0, True)):
            ledger = self.push(double=True)
            self.finish(ledger, holds=holds, loss=loss)
            self.assertTrue(ledger.pending[0].double_threat)
            self.assertIsNone(ledger.confirmed)
            self.assertFalse(ledger.excess)
        ledger = self.push(double=True)
        self.finish(ledger, clear_before=True)
        self.assertFalse(ledger.pending[0].double_threat)
        self.assertEqual(ledger.excess, [(0, 4, 3)])

    def test_cheap_capture_and_immediate_winning_pair_are_exempt(self):
        for energy, power in ((0, 0), (2, 0), (0, 1)):
            ledger = self.push(energy=energy, power=power)
            self.finish(ledger)
            self.assertFalse(ledger.excess)
            self.assertIsNone(ledger.confirmed)
        ledger = self.push()
        ledger.step(board(), [event("score", 0, points=1, method="conquer", field=1),
                              event("victory", 0)])
        self.assertFalse(ledger.excess)
        self.assertIsNone(ledger.confirmed)

    def test_next_turn_burn_out_is_not_a_hold(self):
        ledger = self.push()
        ledger.step(board(), [event("phase", 0, 3, phase="draw"),
                              event("burn_out", 1, 3, points=1), event("victory", 0, 3)])
        self.assertIsNone(ledger.confirmed)


class ReplayRewardTests(unittest.TestCase):
    def test_real_double_conquest_and_single_hold_take_different_routes(self):
        trained = REPLAYS.parents[1] / "learning" / "economy" / "replays"
        for name, step, earned in (("kaisa-vs-sett", 165, 0), ("annie-vs-sett", 246, 1)):
            frames = load_review(trained / f"{name}.jsonl")["frames"]
            units = review_units(frames)
            self.assertEqual(units[step][1].get("penultimate", 0), earned)
            self.assertEqual(units[-1][1]["win"], 1)

    def replay(self, name):
        frames = load_review(REPLAYS / f"{name}.jsonl")["frames"]
        units = review_units(frames)
        self.assertEqual(len(units), len(frames))
        ledger = Ledger(frames[0]["state"])
        for i, frame in enumerate(frames[1:], 1):
            ledger.step(frame["state"], frame["events"])
            self.assertEqual(ledger.points, [p["points"] for p in frame["state"]["players"]], i)
        self.assertEqual(units, ledger.settled())
        live, settled = RewardStream(None), RewardStream(None)
        self.assertAlmostEqual(sum(live.step(p)[0] for p in ledger.entries),
                               sum(settled.step(p)[0] for p in units))
        return units

    def test_arena_climb_and_next_turn_hold_in_annie_vs_yi(self):
        units = self.replay("annie-vs-masteryi")
        self.assertEqual(units[4], ({"cards": 1}, {}))  # automatic Arena point
        self.assertEqual(units[19], ({"point_1": 1}, {}))
        self.assertEqual(units[110][0], {"cards": 1, "point_6": 1, "penultimate": 1})
        self.assertEqual(units[158][0], {"might": -4, "win": 1})

    def test_double_climb_draw_instead_and_delayed_win_in_yi_vs_miss_fortune(self):
        units = self.replay("masteryi-vs-missfortune")
        self.assertEqual(units[57][1], {"energy": 2, "power": 3, "cards": -1})
        self.assertEqual(units[59][0], {"cards": 1})  # return to hand
        self.assertEqual(units[120][0], {"might": 8})  # Deadbloom loses temporary +8
        self.assertEqual(units[191][0], {"cards": 1, "point_6": 1})  # eighth of ten
        self.assertEqual(units[268][0], {"cards": 1, "combat": 1})  # conquest awards a draw
        self.assertEqual(units[297][0], {"win": 1})
        self.assertFalse(any("penultimate" in row for pair in units for row in pair))

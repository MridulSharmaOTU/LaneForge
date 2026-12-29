"""Prevent completed games and mandatory choices from masquerading as active play."""

from collections import Counter
import unittest

from game.activity import _decision, _events, _seat_summary, _verify, audit
from game.env import RiftboundEnv
from game.policy import Policy
from game.train import run_games
from tests.fixtures import load_deck


class ActivityTests(unittest.TestCase):
    def test_only_committed_moves_and_non_token_entries_count(self):
        seats = Counter(), Counter()
        _decision(seats[1], {"actions": [{"kind": "end"}, {"kind": "move"}]}, 1)
        self.assertEqual(seats[1]["committed_moves"], 0)
        _events(seats, (
            {"kind": "move", "units": [1, 3, 7], "player": 1},
            {"kind": "enter", "category": "Unit", "player": 1, "token": True},
            {"kind": "enter", "category": "Gear", "player": 1, "token": False},
            {"kind": "enter", "category": "Unit", "player": 0, "token": False},
            {"kind": "showdown", "combat": True, "player": 1},
            {"kind": "combat_result", "player": None},
            {"kind": "score", "player": 0, "method": "conquer", "points": 0},
            {"kind": "score", "player": 1, "method": "hold", "points": 1},
        ), standard_move=True)
        # A movement effect like Charm is not a voluntary move by the target.
        _events(seats, ({"kind": "move", "units": [2], "player": 0},), standard_move=False)
        self.assertEqual(seats[0]["committed_moves"], 0)
        self.assertEqual(seats[1]["committed_moves"], 1)
        self.assertEqual(seats[1]["units_moved"], 3)
        self.assertEqual(seats[1]["combats_initiated"], 1)
        self.assertEqual(seats[1]["combats_won"] + seats[0]["combats_won"], 0)
        self.assertEqual(seats[0]["units_entered"], 1)
        self.assertEqual(seats[1]["units_entered"], 0)
        self.assertEqual(seats[1]["tokens_entered"], 1)
        self.assertEqual(seats[0]["conquers"], 1)
        self.assertEqual(seats[0]["battlefield_points"], 0)
        self.assertEqual(seats[1]["battlefield_points"], 1)

    def test_debug_detects_fabricated_actions(self):
        unit = dict(id=1, owner=0, name="Daring Poro", token=False, ready=True, location=-1)
        empty = dict(player=0, state=dict(units=[], moving=[]))
        present = dict(player=0, state=dict(units=[unit], moving=[]))
        play = dict(kind="play", card=unit["name"])
        entry = dict(kind="enter", uid=1, player=0, card=unit["name"], category="Unit", token=False)
        _verify(empty, play, present, [entry])
        with self.assertRaisesRegex(AssertionError, "entries"):
            _verify(empty, play, empty, [entry])
        with self.assertRaisesRegex(AssertionError, "unit play"):
            _verify(empty, play, empty, [])
        move = dict(kind="move", target=1, destination=0)
        event = dict(kind="move", player=0, units=[1], destination=0)
        with self.assertRaisesRegex(AssertionError, "exhaust"):
            _verify(present, move, present, [event])

    def test_passes_without_options_do_not_count_as_declined_plays(self):
        counts = Counter()

        def decide(kinds, index=0, chain=False, fight=False):
            state = dict(chain=[{}] if chain else [], showdown={"stage": "open"} if fight else None)
            actions = [{"kind": k} for k in kinds]
            _decision(counts, {"actions": actions, "state": state}, index)

        decide(["end"])
        decide(["pass"], fight=True)
        decide(["pass", "activate"], 1, fight=True)
        decide(["pass", "play"], chain=True)
        decide(["pass", "play"], 1, chain=True, fight=True)
        decide(["assign"])
        windows = _seat_summary([counts])["windows"]
        self.assertEqual(windows["focus"]["forced_passes"], 1)
        self.assertEqual(windows["focus"]["opportunities"], 1)
        self.assertEqual(windows["focus"]["acted"], 1)
        self.assertEqual(windows["main"]["opportunities"], 0)
        self.assertEqual(windows["priority"]["optional_passes"], 1)
        self.assertEqual(windows["priority"]["opportunities"], 2)
        self.assertEqual(windows["showdown_priority"]["opportunities"], 1)
        self.assertEqual(windows["showdown_priority"]["acted"], 1)

    def test_completed_control_is_inactive_while_policy_takes_actions(self):
        env = RiftboundEnv((load_deck("darius"), load_deck("kaisa")), debug=True)
        policy, _ = run_games(env, games=3, seed=1, learning_rate=0.05)
        original = list(policy.weights)
        result = audit(env, policy, games=3, seed=1001)
        _, expected = run_games(env, seed=1001, games=3, policy=policy)
        self.assertEqual(policy.weights, original)
        real, control = result["policy"], result["all_pass"]
        self.assertEqual(real["decisions"], expected["decisions"])
        self.assertEqual([s["wins"] for s in real["seats"]], expected["wins"])
        self.assertGreater(real["games"]["both_played_units_and_moved"], 0)
        self.assertGreater(real["games"]["with_combat"], 0)
        self.assertGreater(real["games"]["battlefield_win"], 0)
        self.assertEqual(control["games"]["both_inactive"], 3)
        self.assertEqual(control["games"]["burn_out_win"], 3)
        self.assertEqual(control["games"]["both_played_units_and_moved"], 0)
        self.assertEqual(sum(s["inactive_losses_with_options"] for s in control["seats"]), 3)
        for seat in control["seats"]:
            self.assertEqual(seat["no_play_despite_offer"], 3)
            self.assertEqual(seat["no_move_despite_offer"], 0)
            self.assertEqual(seat["per_game"]["units_entered"]["total"], 0)
            self.assertEqual(seat["per_game"]["committed_moves"]["max"], 0)
            self.assertGreater(seat["windows"]["main"]["opportunities"], 0)

    def test_time_limit_during_setup_gives_no_opportunity_or_win(self):
        env = RiftboundEnv(max_steps=1)
        policy = Policy.uniform(env.reset(seed=1))
        result = audit(env, policy, games=1, seed=1)
        for cohort in (result["policy"], result["all_pass"]):
            self.assertEqual(cohort["games"]["truncated"], 1)
            for seat in cohort["seats"]:
                self.assertEqual(seat["inactive_with_options"], 0)
                self.assertEqual(seat["inactive_without_options"], 1)
                self.assertEqual(seat["inactive_losses_without_options"], 0)
                self.assertEqual(seat["wins"], 0)
        with self.assertRaises(ValueError):
            audit(env, policy, games=0, seed=1)

"""Packaging and independent checks for match replays."""

import unittest

from game.match import registration
from game.review_checks import _runes, _timing, audit_setup
from game.review_data import load_review
from game.review_html import DEMO, build_games
from tests.test_review_html import payload


class MatchReviewTests(unittest.TestCase):
    def setUp(self):
        game = load_review(DEMO[0])
        game["frames"] = game["frames"][:2]
        game["match"] = dict(
            id="match-a", number=1, players=game["decks"][::-1], score=[0, 0],
            chooser=0, starter=1, fields=[field["name"] for field in
                                          reversed(game["frames"][0]["state"]["fields"])],
            swaps=[{"in": {}, "out": {}}, {"in": {}, "out": {}}],
            seen=[[], []], unused=[list(registration(n).plan) for n in game["decks"][::-1]],
            choices=[dict(phase="start", player=0, action={"kind": "second"},
                          evaluation=[0.53, 0.42])],
        )
        self.game = game

    def test_bundle_preserves_stable_ids_and_local_estimates(self):
        game = self.game
        estimate = dict(actor=game["frames"][1]["actor"], game=0.6, match=0.54)
        game["frames"][1]["evaluation"] = estimate
        saved, = payload(build_games(iter([game])))["games"]
        self.assertEqual(saved["match"], game["match"])
        self.assertEqual(saved["frames"][1]["evaluation"], estimate)
        self.assertFalse(saved["warnings"])
        self.assertNotIn("warnings", game)
        with self.assertRaises(ValueError):
            build_games([game, game])
        with self.assertRaises(ValueError):
            build_games([])
        estimate["game"] = float("nan")
        with self.assertRaises(ValueError):
            build_games([game])

    def test_unused_fields_follow_each_player_and_swaps_match_the_deal(self):
        game = self.game
        m = game["match"]
        previous = dict(m, fields=["Zaun Warrens", "Zaun Warrens"])
        # The second stable player started and won. The first stable player
        # can choose to go second again and bring in a card from reserve.
        history = [(previous, 0)]
        m.update(number=2, score=[0, 1], seen=[["Cleave"], ["Gust"]])
        for fields in m["unused"]:
            fields.remove("Zaun Warrens")
        m["swaps"][0] = {"in": {"Smoke Screen": 1}, "out": {"Pouty Poro": 1}}
        self.assertIn("sideboard", audit_setup(game, history)[0])
        deck = game["frames"][0]["state"]["players"][1]["deck"]
        deck[deck.index("Pouty Poro")] = "Smoke Screen"
        self.assertEqual(audit_setup(game, history), [])
        m["unused"][0].append("Zaun Warrens")
        self.assertIn("488.5", audit_setup(game, history)[0])
        self.assertIn("488.6", audit_setup(game, [(previous, 1)])[0])

    def test_sigil_recycles_chosen_rune_without_payment(self):
        before = dict(players=[dict(rune_ids=(4, 7), runes=(("Calm", True), ("Body", False)),
                                    rune_deck=["Calm Rune"])])
        after = dict(players=[dict(rune_ids=(4,), runes=(("Calm", True),),
                                   rune_deck=["Calm Rune", "Body Rune"])])
        event = dict(player=0, kind="recycle_rune", rune=7, domain="Body")
        issues = []
        _runes(before, after, [event], issues.append)
        self.assertEqual(issues, [])
        after["players"][0]["rune_deck"].reverse()
        _runes(before, after, [event], issues.append)
        self.assertIn("CR 417", issues[0])
        issues.clear()
        _runes(before, after, [dict(event, rune=8)], issues.append)
        self.assertIn("CR 417", issues[0])

    def test_extra_turns_and_second_players_first_channel(self):
        issues = []
        before = dict(turn_phase="main", extra_turns=[0])
        next_turn = dict(turn_phase="awaken", extra_turns=[])
        events = [dict(kind="phase", phase="ending"), dict(kind="phase", phase="expiration"),
                  dict(kind="heal_all"), dict(kind="expire"), dict(kind="empty_pools"),
                  dict(kind="phase", phase="awaken", player=0)]
        _timing(dict(events=events, state=next_turn), before, issues.append, 488)
        self.assertEqual(issues, [])
        events[-1]["player"] = 1
        _timing(dict(events=events, state=next_turn), before, issues.append, 488)
        self.assertIn("CR 734", issues[0])

        for turn, seat, counts, amount in [(2, 0, (2, 0), 2), (3, 1, (2, 1), 3)]:
            issues.clear()
            events = [dict(kind="phase", phase="channel", player=seat, turn=turn),
                      dict(kind="channel", requested=amount, player=seat, ready=True)]
            frame = dict(events=events, state=dict(turn_phase="channel", turns_taken=counts))
            _timing(frame, dict(turn_phase="scoring"), issues.append, 488)
            self.assertEqual(issues, [])
            events[-1]["requested"] = 5 - amount
            _timing(frame, dict(turn_phase="scoring"), issues.append, 488)
            self.assertIn("488.7", issues[0])

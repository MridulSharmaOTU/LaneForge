import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.env import RiftboundEnv
from game.replay import _event, main, replay
from game.train import run_games
from tests.fixtures import FIXTURES


def trace(limit):
    decks = (str(FIXTURES / "decks" / "darius.json"),) * 2
    output = io.StringIO()
    print(json.dumps(dict(seed=43, decks=decks, max_steps=limit)), file=output)
    env = RiftboundEnv(decks=decks, max_steps=limit)
    run_games(env, games=1, seed=43, trace=output)
    return output.getvalue()


class ReplayTests(unittest.TestCase):
    def test_complete_game_reports_real_plays_and_result(self):
        raw = trace(3000)
        log = replay(io.StringIO(raw))
        rows = [json.loads(line) for line in raw.splitlines()]
        self.assertIn("Turn", log)
        self.assertIn("Scores in P0–P1 order", log)
        self.assertIn(f"P{rows[-1]['winner']} wins", log)
        self.assertIn(f"Verified {len(rows) - 2} decisions", log)
        plays = [r["action"] for r in rows[1:-1] if r["action"]["kind"] == "play"]
        self.assertTrue(plays)
        for action in plays:
            self.assertIn(f"plays {action['card']}", log)
        for phrase in ("enters ready", "enters exhausted", "wins combat", "triggers",
                       "controls", "conquers", "holds", "(+1)"):
            self.assertIn(phrase, log)
        self.assertNotIn("priority (chain)", log)

    def test_detailed_log_splits_automatic_events_at_turn_boundaries(self):
        raw = trace(3000)
        log = replay(io.StringIO(raw), detailed=True)
        opening, first, second, _ = log.split("Turn  ", 3)
        self.assertNotIn("Awaken", opening)
        for turn, count in [(first, 2), (second, 3)]:
            expected = ("Awaken", "Beginning", "Scoring", "Channel", f"channels {count} ready",
                        "Draw", "draws 1", "Main", "Ending", "Expiration", "Heal all units",
                        "Turn effects expire")
            position = -1
            for phrase in expected:
                position = turn.index(phrase, position + 1)
            self.assertEqual(turn.count("Awaken"), 1)
        for phrase in ("exhaust runes", "recycle runes", "Focus", "priority (showdown)",
                       "priority (chain)", "passes", "assigns", "simultaneous combat damage"):
            self.assertIn(phrase, log)

    def test_no_result_and_last_point_draw_are_not_reported_as_wins(self):
        fields = ["Grove", "Peak"]
        no_result = dict(kind="combat_result", player=None, field=1, reason="recall")
        draw = dict(kind="score", player=0, field=0, method="conquer", points=0)
        for detailed in (False, True):
            self.assertIn("No Result (recall)", _event(no_result, fields, detailed))
            self.assertIn("conquers Grove (draw instead)", _event(draw, fields, detailed))

    def test_time_limit_and_trace_boundaries(self):
        raw = trace(1)
        self.assertIn("Step limit reached", replay(io.StringIO(raw)))
        no_result = raw.rsplit("\n", 2)[0] + "\n"
        for invalid, reason in (
            ("", "header"),
            ("[]", "JSON object"),
            ('{"seed":true}', "line 1"),
            ('{"seed":1,"seed":2}', "duplicate"),
            (no_result, "missing the result"),
            (raw + "{}\n", "follows the final result"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                replay(io.StringIO(invalid))

    def test_tampered_decision_or_result_is_rejected(self):
        header, decision, result = trace(1).splitlines()
        for key, value in (
            ("index", -1), ("index", True), ("index", 999), ("seed", 0),
            ("player", False), ("turn", 1), ("legal_count", 0), ("action", {"kind": "end"}),
        ):
            row = json.loads(decision)
            row[key] = value
            raw = "\n".join([header, json.dumps(row), result])
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, "line 2"):
                replay(io.StringIO(raw))
        bad_result = dict(json.loads(result), winner=1)
        with self.assertRaisesRegex(ValueError, "line 3.*winner"):
            replay(io.StringIO("\n".join((header, decision, json.dumps(bad_result)))))

    def test_invalid_cli_trace_exits_without_printing_partial_log(self):
        stderr, stdout = io.StringIO(), io.StringIO()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "game.jsonl"
            path.write_text(trace(1).rsplit("\n", 2)[0] + "\ninvalid")
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
                with self.assertRaises(SystemExit) as error:
                    main([str(path)])
        self.assertNotEqual(error.exception.code, 0)
        self.assertIn("line 3", stderr.getvalue())
        self.assertEqual(stdout.getvalue(), "")

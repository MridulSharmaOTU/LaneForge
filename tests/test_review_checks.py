"""Independent audit checks should pinpoint the first broken decision."""

from copy import deepcopy
from pathlib import Path
import unittest

from game.review_checks import audit_frames
from game.review_data import load_review


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ReviewCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = load_review(EXAMPLES / "rivalry.jsonl")["frames"]

    def setUp(self):
        self.frames = deepcopy(self.game)

    def event(self, index, kind):
        return next(e for e in self.frames[index]["events"] if e["kind"] == kind)

    def flagged(self, index, code):
        self.assertIn("CR " + code, " ".join(audit_frames(self.frames).get(index, [])))

    def test_no_warnings_in_verified_examples(self):
        self.assertEqual(audit_frames(self.frames), {})
        self.assertEqual(self.game, self.frames)
        for name in ("duel", "showcase"):
            frames = load_review(EXAMPLES / f"{name}.jsonl")["frames"]
            self.assertEqual(audit_frames(frames), {})

    def test_setup_and_turn_order(self):
        self.frames[0]["state"]["fields"][0]["provided_by"] = 1
        self.frames[1]["state"]["players"][0]["hand"].clear()
        self.event(4, "channel")["requested"] = 2
        self.event(4, "draw")["count"] = 2
        self.flagged(0, "487")
        self.flagged(1, "117")
        self.flagged(4, "315.3")
        self.flagged(4, "315.4")

    def test_priority_opening_focus_and_movements(self):
        self.frames[7]["state"]["priority"] = self.frames[7]["actor"]
        self.frames[10]["state"]["units"][0]["ready"] = False
        self.event(11, "focus")["player"] = 1
        self.event(11, "move")["destination"] = 0
        self.flagged(7, "338")
        self.flagged(11, "144.2")
        self.flagged(11, "345")
        self.flagged(11, "144.3")

    def test_payment_and_channel(self):
        self.event(2, "channel")["domains"] = ("Body", "Body")
        self.event(17, "payment")["recycled"] = ()
        self.event(26, "payment")["exhausted"] = (999,)
        self.flagged(2, "431")
        self.flagged(17, "417")
        self.flagged(26, "415")

    def test_scoring_and_combat(self):
        self.frames[13]["events"].append(self.event(13, "score"))
        self.frames[25]["events"].remove(self.event(25, "heal_all"))
        self.frames[102]["state"]["units"][0]["damage"] = 1
        self.flagged(13, "472")
        self.flagged(13, "469")
        self.flagged(25, "317.2, 468")
        self.flagged(102, "317.2, 468")

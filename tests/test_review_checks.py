"""Independent audit checks should pinpoint the first broken decision."""

from copy import deepcopy
import unittest

from game.env import RiftboundEnv
from game.review_checks import audit_frames
from game.review_data import _snapshot
from tests.fixtures import review_fixture


class ReviewCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = review_fixture("rivalry")["frames"]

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
            frames = review_fixture(name)["frames"]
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

    def record(self, env, *kinds):
        self.frames = [dict(state=_snapshot(env.game, env.observe()))]
        for kind in kinds:
            obs = env.observe()
            index = next(i for i, a in enumerate(obs["actions"]) if a["kind"] == kind)
            after, _, _, _, info = env.step(index)
            self.frames.append(dict(state=_snapshot(env.game, after), actor=obs["player"],
                                    action=obs["actions"][index], events=list(info["events"])))

    def test_arena_point_precedes_scoring_and_is_distinct_from_a_conquest(self):
        env = RiftboundEnv(("annie", "kaisa"), debug=True)
        env.reset(seed=4)
        self.record(env, "mulligan", "mulligan", "pass", "pass")
        self.assertEqual(audit_frames(self.frames), {})
        self.event(4, "bonus_point")["player"] = 1
        self.flagged(4, "315.2")
        self.flagged(4, "469")
        self.frames[4]["events"].remove(self.event(4, "bonus_point"))
        self.flagged(4, "315.2")

    def test_sett_saves_a_defender_then_awakens_and_rechannels_the_paid_rune(self):
        # Start inside an end-of-turn fight from Dazzling Aurora. The save
        # finishes combat, expires the turn and opens the next one in one step.
        env = RiftboundEnv(("masteryi", "sett"), debug=True)
        env.reset(seed=3)
        env.step(0)
        env.step(0)
        g = env.game
        for p in g.players:
            p.deck.extend(p.hand)
            p.hand.clear()
        g.channel(1, 12, ready=False)
        g.fields[1].controller = 1
        g.players[1].deck.remove("Daring Poro")
        g.enter("Daring Poro", 1, 1, ready=True).buff = True
        g.players[0].deck.remove("Deadbloom Predator")
        g.enter("Deadbloom Predator", 0, 1, ready=False)
        g.turn_phase = "ending"
        g._advance()
        self.record(env, "pass", "pass", "assign", "assign", "save")
        self.assertEqual(self.frames[4]["state"]["phase"], "replacement")
        self.assertEqual(self.event(5, "channel")["count"], 1)
        self.assertEqual(set(audit_frames(self.frames)), {0})  # This excerpt omits the opening deal.
        self.frames[5]["events"].remove(self.event(5, "heal_all"))
        self.flagged(5, "317.2, 468")
        self.event(5, "payment")["recycled"] = ()
        self.flagged(5, "417")
        self.flagged(5, "431")

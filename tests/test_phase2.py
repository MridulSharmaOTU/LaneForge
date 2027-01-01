"""Information sets, delayed outcome labels, replay verification and resumable PPO."""

from copy import deepcopy
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from game.match import Match
from game.state import Item
from tests.test_match import opening, choose, finish

if find_spec("numpy"):
    import numpy as np

    from game import phase2
    from game.match_review import verify
    from game.phase_model import CONTEXT, INDEX, SLOT, Model
    from game.phase_play import metrics, rollout

PAIR = ("annie", "kaisa")


@unittest.skipUnless(find_spec("numpy"), "Phase 2 requires NumPy")
class PhaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = Model()
        cls.trace, cls.stats = rollout(PAIR, 117, cls.model, True, record=True)

    def test_launcher_continuous_and_strict_cuda(self):
        args = phase2.parse([])
        self.assertIsNone(args.hours)
        self.assertIsNone(args.rounds)
        self.assertEqual(args.device, "cuda")
        self.assertEqual(args.review_count, 30)
        with patch("os.cpu_count", return_value=24):
            self.assertEqual(phase2.parse([]).workers, 10)
        with patch.object(phase2.accelerator, "select", side_effect=RuntimeError("no CUDA")):
            with self.assertRaisesRegex(RuntimeError, "no CUDA"):
                phase2.main(["--check-gpu"])
        root = Path(__file__).resolve().parents[1]
        self.assertIn("-m game.phase2 %*", (root/"train.cmd").read_text())
        self.assertIn("-m game.overnight %*", (root/"train-bo1.cmd").read_text())
        self.assertIn("--review-only", (root/"review.cmd").read_text())

    def test_knowledge_before_and_after_disclosure(self):
        m = opening(starter=1)
        o = m.observe()
        d = self.model.predict(o)
        private = m.duel.game.players[1]
        private.deck.reverse()
        private.rune_deck.reverse()
        private.hand[:] = ["Challenge"]*4
        # Rebuild the view without running the deck-conservation assertion
        # for this deliberately impossible private hand.
        m.duel.debug = False
        m.current = m.duel.observe()
        e = self.model.predict(m.observe())
        for name in ("state", "actions", "prior", "probabilities", "win"):
            np.testing.assert_array_equal(getattr(d, name), getattr(e, name))
        self.assertEqual(len(d.probabilities), len(o["actions"]))
        self.assertAlmostEqual(float(d.probabilities.sum()), 1., places=5)
        self.assertTrue((d.win == .5).all())
        m._remember([dict(kind="reveal", player=1, turn=0, zone="hand",
                          cards=("Challenge", "Challenge"))], m.current["state"])
        x, _, _ = self.model.encode(m.observe())
        self.assertEqual(x[SLOT["last_enemy_hand"]+INDEX["Challenge"]], 2.)
        self.assertEqual(x[SLOT["seen_enemy"]+INDEX["Challenge"]], 1.)
        self.assertEqual(x[SLOT["prior_enemy"]+INDEX["Challenge"]], 0.)
        finish(m, 1)
        choose(m, "first")
        choose(m, "board_done")
        x, a, prior = self.model.encode(m.observe())
        self.assertEqual(x[SLOT["prior_enemy"]+INDEX["Challenge"]], 1.)
        self.assertEqual(x[SLOT["last_enemy_hand"]+INDEX["Challenge"]], 0.)
        self.assertEqual(len(np.unique(a, axis=0)), len(prior))

    def test_two_identical_units_identify_threatened_copy(self):
        m = opening()
        choose(m, "mulligan")
        choose(m, "mulligan")
        g = m.duel.game
        p = g.players[1]
        p.deck.extend(p.hand)
        p.hand.clear()
        for _ in range(2):
            p.deck.remove("Pouty Poro")
            unit = g.enter("Pouty Poro", 1, 0, False)
        g.fields[0].controller = 1
        p.deck.remove("Retreat")
        p.hand.append("Retreat")
        g.channel(1, 6)
        g.chain.append(Item(0, "Void Seeker", target=unit.id, spell_id=1))
        g.actor = m.actor = 1
        m.duel.debug = False  # synthetic spell
        m.current = m.duel.observe()
        o = m.observe()
        x, a, _ = self.model.encode(o)
        rows = [row for row, act in zip(a, o["actions"]) if act.get("card") == "Retreat"]
        self.assertEqual([r[CONTEXT+1] for r in rows], [0, 1])
        self.assertEqual(x[SLOT["top_targets"]+INDEX["Pouty Poro"]], 1.)

    def test_outcomes_assigned_by_stable_seat_and_correct_game(self):
        batch, counts = rollout(PAIR, 117, self.model, True)
        self.assertEqual(counts["games"], 3)
        self.assertGreater(counts["plays"], 0)
        self.assertGreater(counts["moves"], 0)
        self.assertGreater(counts["swaps"], 0)
        env = Match(PAIR, learn_fields=True)
        o = env.reset(117)
        decisions = []
        for row in self.trace["steps"]:
            if len(o["actions"]) > 1:
                decisions.append((o["player"], o["number"], row["index"], len(o["actions"])))
            o = env.step(row["index"])[0]
        self.assertEqual(env.wins, self.trace["score"])
        np.testing.assert_array_equal(batch[0], [d[3] for d in decisions])
        np.testing.assert_array_equal(batch[1], [d[2] for d in decisions])
        np.testing.assert_array_equal(batch[5], [[p == env.history[n-1].winner, p == env.winner]
                                                 for p, n, *_ in decisions])
        self.assertTrue((batch[5][:, 0] != batch[5][:, 1]).any())
        self.assertTrue((batch[4] == .5).all())

    def test_cap_discards_all_samples_and_wrong_opener_is_filtered_only_for_review(self):
        for kw in [dict(max_steps=1), dict(record=True, max_steps=1), dict(validate=True, max_steps=1)]:
            batch, counts = rollout(PAIR, 117, self.model, True, **kw)
            self.assertIsNone(batch)
            self.assertEqual(counts["truncated"], 1)
        trace, _ = rollout(PAIR, 117, self.model, True, record=True, require_opener=1)
        self.assertIsNone(trace)

    def test_replay_verifies_each_setup_and_final_score(self):
        trace = json.loads(json.dumps(self.trace))
        games = verify(trace)
        self.assertEqual(len(games), 3)
        for i, game in enumerate(games):
            m = game["match"]
            self.assertEqual(m["number"], i+1)
            self.assertEqual(m["score"][0]+m["score"][1], i)
            self.assertEqual(sum(row["phase"]=="start" for row in m["choices"]), 1)
            self.assertEqual(len(m["unused"][0]), 3-i)
            self.assertEqual(game["decks"][0], PAIR[m["starter"]])
            if i:
                self.assertEqual(m["chooser"], 1-(games[i-1]["match"]["starter"] ^ games[i-1]["winner"]))
                self.assertTrue(any(m["seen"]))
        for phase in ("battlefield", "start", "board_in", "board_out", "play"):
            bad = deepcopy(trace)
            next(row for row in bad["steps"] if row["phase"] == phase)["action"]["kind"] = "bad"
            with self.assertRaisesRegex(ValueError, "legal menu"):
                verify(bad)
        for change in [dict(score=[0,2]), dict(steps=trace["steps"][:-1]), dict(winner=0)]:
            with self.assertRaisesRegex(ValueError, "match result"):
                verify({**trace, **change})

    def test_validation_calibration(self):
        checks, counts = rollout(PAIR, 111, self.model, validate=True)
        data = metrics([checks])
        self.assertEqual(data["decisions"], counts["choices"])
        self.assertGreater(data["pregame"], 0)
        for head in ("game","match"):
            self.assertEqual(data[head]["brier"], .25)
            self.assertEqual(data[head]["calibration"][0]["count"], data["decisions"])


@unittest.skipUnless(find_spec("numpy") and find_spec("torch"), "PyTorch learner")
class LearningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import torch
        cls.addClassCleanup(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)
        cls.batch, _ = rollout(PAIR, 102, Model())

    def test_cuda_check_updates_both_heads(self):
        import torch
        if not torch.cuda.is_available():
            self.skipTest("No CUDA device")
        phase2.check_gpu()

    def test_forward_and_sparse_batch_against_numpy(self):
        import torch
        from game.phase_train import Learner, forward, _batch
        m = Model()
        learner = Learner(m, "cpu")
        learner.update([self.batch], 8, epochs=1)
        self.assertTrue(m.params["actor"].any())
        self.assertTrue(m.params["heads"].any(axis=0).all())
        for obs in [Match(PAIR, learn_fields=True).reset(10), opening().observe()]:
            d = m.predict(obs)
            with torch.no_grad():
                scores, values = forward(learner.w, torch.tensor(d.state[None]), torch.tensor(d.actions),
                                         torch.tensor(d.prior), torch.zeros(len(d.prior), dtype=torch.long))
                np.testing.assert_allclose(scores.softmax(0), d.probabilities, atol=1.e-6)
                np.testing.assert_allclose(values[0].sigmoid(), d.win, atol=1.e-6)
        (x, a, _, _), starts, counts, _ = _batch([self.batch]*2, "cpu")
        for arr in (x, a):
            left, right = arr.chunk(2)
            self.assertTrue(torch.equal(left, right))
        self.assertEqual(len(a), starts[-1]+counts[-1])
        bad = list(self.batch)
        bad[1] = bad[0]
        with self.assertRaisesRegex(ValueError, "legal menu"):
            _batch([tuple(bad)], "cpu")

    def test_resume_optimizer_and_recovery(self):
        from game.phase_train import Learner
        with TemporaryDirectory() as path:
            root = Path(path)
            args = phase2.parse(["--out",path,"--learn-fields"])
            m, state, opt, _ = phase2.start(args)
            learner = Learner(m, "cpu", opt)
            updates = learner.update([self.batch], 1, epochs=1)["updates"]
            state.update(round=1, totals=dict(matches=30), next_seed=phase2.FIRST_SEED+30, updates=updates)
            phase2.save(root, state, learner, rotate=False)
            restored, meta, opt, recovered = phase2.start(phase2.parse(["--out",path]))
            self.assertFalse(recovered)
            self.assertTrue(meta["learn_fields"])
            resumed = Learner(restored, "cpu", opt)
            for runner in (learner,resumed):
                runner.update([self.batch], 2, epochs=1)
            for k in m.params:
                np.testing.assert_array_equal(restored.params[k], m.params[k])
            state.update(round=2, totals=dict(matches=60), next_seed=phase2.FIRST_SEED+60, updates=2*updates)
            phase2.save(root, state, learner, rotate=True)
            self.assertEqual(phase2.load_saved(root)[1]["round"], 2)
            (root/"policy.npz").write_bytes(b"truncated")
            _, meta, _, recovered = phase2.load_saved(root)
            self.assertTrue(recovered)
            self.assertEqual(meta["round"], 1)
            with patch.object(phase2, "registration_key", return_value="different"):
                with self.assertRaisesRegex(ValueError, "decks have changed"):
                    phase2.load_saved(root)

"""Check the learning path, independently from simulator conformance tests."""

from copy import deepcopy
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from game.env import EconomyEnv, RiftboundEnv
from game.rewards import settled_rewards
from tests.test_demonstrations import clip

try:
    import numpy as np
except ImportError:
    np = None
else:
    from game.deep import Adam, DeepPolicy, Sample, _batch, _softmax, agreement
    from game.encoding import encode
    from game.learn import assign_credit, clone, rollout


class EconomyEnvTests(unittest.TestCase):
    def test_online_agrees_with_batch_and_does_not_change_actions(self):
        a = EconomyEnv()
        b = RiftboundEnv()
        x, y = a.reset(123), b.reset(123)
        self.assertEqual(x, y)
        total = 0.
        rng = Random(5)
        while x["actions"]:
            i = rng.randrange(len(x["actions"]))
            x, r, done, truncated, info = a.step(i)
            y, sparse, ended, cut, vanilla = b.step(i)
            self.assertEqual((x, done, truncated), (y, ended, cut))
            self.assertEqual(vanilla["events"], info["events"])
            self.assertEqual(r[0], -r[1])
            total += r[0]
            if not done:
                self.assertEqual(sparse, (0., 0.))
                self.assertIsNone(info["confirmed_setup"])
        self.assertTrue(done)
        self.assertAlmostEqual(total, sum(z[0] for z in settled_rewards(a.ledger, a.weights)))
        self.assertGreater(total * sparse[0], 0.)
        a.reset(1)
        self.assertEqual(len(a.ledger.entries), 1)
        self.assertEqual(a.stream.balance, 0)


@unittest.skipIf(np is None, "Install requirements.txt for deep learning")
class LearningTests(unittest.TestCase):
    def setUp(self):
        self.model = DeepPolicy(12)
        self.obs = RiftboundEnv().reset(17)
        self.rng = Random(3)

    def test_truncation_is_excluded(self):
        samples, stats = rollout(EconomyEnv(max_steps=5), self.model, 20)
        self.assertFalse(samples)
        self.assertEqual(stats["truncated"], 1)
        self.assertEqual(stats["finished"], 0)

    def test_each_seat_gets_own_intervals_and_loser_can_have_good_choices(self):
        # Terminal loss after many choices. A positive short-term surprise
        # earns a positive advantage despite the eventual negative return.
        picks = [Sample(None, 0, 1., -.8) for _ in range(42)]
        first = [(1, picks[0])] + [(t, picks[t]) for t in range(3, 42)]
        other = [(2, picks[1]), (4, picks[2])]
        rewards = [(0, 0), (.1, -.1), (.1, -.1)] + [(0, 0)] * 38 + [(-1, 1)]
        assigned = assign_credit((first, other), rewards)
        self.assertEqual(len(assigned), 42)
        self.assertAlmostEqual(picks[0].target, -.8)
        self.assertGreater(picks[0].advantage, 0)
        self.assertAlmostEqual(picks[1].target, .9)
        self.assertEqual(picks[2].target, 1)
        self.assertLess(picks[-1].advantage, 0)

    def test_setup_reaches_earlier_choices_without_taxing_immediate_finish(self):
        def decisions(fraction):
            history = [[(t, Sample(None, 0)) for t in range(1, 7)] for _ in (0, 1)]
            rewards = [(0, 0)] * 6 + [(1, -1)]
            assign_credit(history, rewards, (0, 2), fraction)
            return history

        base, adjusted = decisions(0.), decisions(.5)
        for seat, sign in [(0, 1), (1, -1)]:
            for (t, a), (_, b) in zip(base[seat], adjusted[seat]):
                self.assertEqual(a.target, b.target)
                self.assertEqual(a.target, sign)
                if t > 2:
                    self.assertEqual(a.advantage, b.advantage)
                else:
                    self.assertGreater(sign * (b.advantage - a.advantage), 0)
            self.assertEqual(adjusted[seat][-1][1].advantage, sign)

    def test_failed_capture_reduces_advantage_at_actual_flash_payment(self):
        from unittest.mock import patch
        from game.overnight_state import BASE

        model = DeepPolicy.load(BASE)

        def sample(cost):
            env = EconomyEnv(("kaisa", "annie"), config={"overcommit": cost})
            with patch("game.learn.assign_credit", wraps=assign_credit) as credit:
                _, counts = rollout(env, model, 100065)
            self.assertEqual(counts["overcommitted_captures"], 1)
            self.assertEqual(env.ledger.excess, [(1, 128, 1.)])
            self.assertEqual(env.ledger.pending[1].index, 134)
            history, rewards, *_ = credit.call_args.args
            return dict(history[1]), rewards

        before, raw = sample(0)
        after, charged = sample(2)
        self.assertEqual({t: s.choice for t, s in before.items()},
                         {t: s.choice for t, s in after.items()})
        self.assertEqual(raw[:128], charged[:128])
        self.assertLess(charged[128][1], raw[128][1])
        self.assertLess(after[128].advantage, before[128].advantage)
        self.assertLess(after[128].target, before[128].target)

    def test_mulligan_modes_and_destination_are_distinguishable(self):
        from game.decisions import _position
        from game.encoding import EXTRA
        from game.env import FEATURE_NAMES

        obs = RiftboundEnv(("kaisa", "yasuo")).reset(1)
        menu = encode(obs, self.model.prior)
        self.assertEqual(len({tuple(a) for a in menu.actions}), len(obs["actions"]))
        # The Qiyana trigger is a real menu with two modes on these lists.
        from game.abilities import resolution_choices
        from game.env import _features, _describe
        from game.state import Item
        env = RiftboundEnv(("sett", "yasuo"))
        obs = env.reset(1)
        modes = tuple(resolution_choices(env.game, Item(0, "Qiyana, Victorious", "trigger")))
        obs.update(actions=tuple(map(_describe, modes)), features=_features(obs["state"], 0, modes))
        rows = encode(obs, self.model.prior).actions
        self.assertFalse(np.array_equal(*rows))
        for i, kind in enumerate(("draw", "channel")):
            self.assertEqual(rows[i, len(FEATURE_NAMES) + EXTRA.index(kind)], 1)

        _, obs, _, _ = _position("masteryi-vs-missfortune", 2113, 269)
        for f in obs["state"]["fields"]:
            f["controller"] = None
        acts = [a for a in obs["actions"] if a["kind"] == "move"]
        obs.update(actions=tuple(acts), features=(obs["features"][1],) * 2)
        rows = encode(obs, self.model.prior).actions
        self.assertFalse(np.array_equal(*rows))

    def test_ragged_batches_agree_with_individual_probabilities(self):
        samples, stats = rollout(EconomyEnv(), self.model, 28)
        self.assertEqual(stats["finished"], 1)
        batch = _batch(samples)
        logits, values, _ = self.model._forward(*batch[:3], batch[4])
        p = _softmax(logits, batch[3], batch[4])
        np.testing.assert_allclose(np.add.reduceat(p, batch[3]), 1.)
        np.testing.assert_allclose(p[batch[-1]], [s.probability for s in samples])
        np.testing.assert_allclose(values, [s.value for s in samples])
        self.assertTrue(all(len(s.menu.prior) > 1 for s in samples))

    def test_checkpoint_and_seed_reproduce_actual_training(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "trained.npz"
            runs = []
            for _ in range(2):
                m = DeepPolicy(10)
                samples, stats = rollout(EconomyEnv(), m, 7)
                self.assertGreater(stats["plays"], 0)
                self.assertGreater(stats["moves"], 0)
                before = m.probabilities(self.obs)
                Adam(m, .002, 7).train(samples, epochs=2, batch_size=16)
                after = m.probabilities(self.obs)
                self.assertNotEqual(before, after)
                self.assertTrue(np.isfinite(after).all())
                runs.append(after)
                m.save(path)
                self.assertEqual(DeepPolicy.load(path).probabilities(self.obs), after)
            self.assertEqual(*runs)
            m.params["h"][0, 0] = float("nan")
            m.save(path)
            with self.assertRaises(ValueError):
                DeepPolicy.load(path)

    def test_different_opponent_hands_and_future_draws_are_indistinguishable(self):
        env = RiftboundEnv()
        obs = env.reset(45)
        self.assertEqual(obs["player"], 0)
        env.game.players[1].hand.reverse()
        env.game.players[1].hand[0], env.game.players[1].deck[0] = (
            env.game.players[1].deck[0], env.game.players[1].hand[0])
        env.game.players[0].deck.reverse()
        a, b = (encode(x, self.model.prior) for x in (obs, env.observe()))
        np.testing.assert_array_equal(a.state, b.state)
        np.testing.assert_array_equal(a.actions, b.actions)
        np.testing.assert_array_equal(a.prior, b.prior)

    def test_gradient_check_for_ppo_and_imitation_including_clipping(self):
        m = self.model
        samples, _ = rollout(EconomyEnv(), m, 1)
        samples = samples[:5]
        samples[0].advantage = 1
        samples[0].probability *= .25
        m.params["logit"][:] = .025
        m.params["value"][:] = .03
        for imitate in (True, False):
            _, grads = m.gradients(samples, imitate=imitate)
            for k, w in m.params.items():
                idx = np.unravel_index(np.argmax(np.abs(grads[k])), w.shape)
                old = w[idx]
                h = 1.e-5
                w[idx] = old + h
                plus = m.gradients(samples, imitate=imitate)[0]
                w[idx] = old - h
                minus = m.gradients(samples, imitate=imitate)[0]
                w[idx] = old
                self.assertAlmostEqual(grads[k][idx], (plus - minus) / (2 * h), places=6,
                                       msg=f"{k}, imitation={imitate}")

    def test_imitation_only_uses_training_split(self):
        train = clip()
        validation = deepcopy(train)
        validation.update(match_id="fixture-v", split="validation")
        validation["positions"][0]["action"] = {"kind": "end"}
        with TemporaryDirectory() as work:
            path = Path(work) / "study.jsonl"
            path.write_text(json.dumps(train) + "\n" + json.dumps(validation))
            args = dict(seed=1, rate=.005, epochs=12)
            with self.assertRaisesRegex(ValueError, "eligible"):
                clone(self.model, path, **args)
            samples, report = clone(self.model, path, include_synthetic=True, **args)
            self.assertEqual(report["provenance"]["pro_samples"]["train"], 0)
            self.assertEqual(len(samples["train"]), 1)
            self.assertLess(report["after"]["train"]["nll"], report["before"]["train"]["nll"])
            path.write_text(json.dumps(train))
            second = DeepPolicy(12)
            clone(second, path, include_synthetic=True, **args)
            self.assertEqual(agreement(second, samples["train"]), report["after"]["train"])


@unittest.skipIf(np is None, "Install requirements.txt for branch analysis")
class BranchTests(unittest.TestCase):
    def test_condition_on_one_deal_and_sample_fresh_legal_continuations(self):
        from game.branches import analyze

        trace = Path(__file__).resolve().parents[1] / "examples/replays/masteryi-vs-missfortune.jsonl"
        model = DeepPolicy(4)
        result = analyze(trace, 269, model, samples=4, indices=[1])
        self.assertEqual(result["player"], 0)
        self.assertEqual(result["options"][0]["action"]["kind"], "move")
        self.assertEqual(result["options"][0]["completed"], 4)
        self.assertEqual(result, analyze(trace, 269, model, samples=4, indices=[1]))
        with self.assertRaises(ValueError):
            analyze(trace, 269, model, samples=4, indices=[9999])


if __name__ == "__main__":
    unittest.main()

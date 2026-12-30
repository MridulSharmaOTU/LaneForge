"""Checks for a fresh start, interrupted rounds and device-independent recovery."""

from collections import Counter
from contextlib import redirect_stdout
from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from game import accelerator
if find_spec("numpy"):
    import numpy as np

    from game import overnight
    from game.deep import DeepPolicy
    from game.env import EconomyEnv
    from game.learn import rollout
    from game.overnight_state import FIRST_DEAL, exclusive, start


class DeviceTests(unittest.TestCase):
    def test_auto_recovers_cpu_mode_skips_probe_and_required_cuda_fails(self):
        with patch.object(accelerator, "_torch", side_effect=OSError("driver")), \
                redirect_stdout(StringIO()):
            self.assertEqual(accelerator.select("auto"), "cpu")
            with self.assertRaisesRegex(RuntimeError, "driver"):
                accelerator.select("cuda")
        with patch.object(accelerator, "_torch", return_value="RTX 4070") as probe, \
                redirect_stdout(StringIO()):
            self.assertEqual(accelerator.select("cpu"), "cpu")
            probe.assert_not_called()
            self.assertEqual(accelerator.select("auto"), "cuda")

    def test_windows_installer_uses_private_python_and_verified_wheel(self):
        with patch("importlib.util.find_spec", return_value=None), \
                patch.dict(accelerator.os.environ, LF_UV="local-uv"), \
                patch.object(accelerator.sys, "platform", "win32"), \
                patch.object(accelerator, "_detect_nvidia", return_value=True), \
                patch.object(accelerator.subprocess, "run", side_effect=OSError("offline")) as uv, \
                redirect_stdout(StringIO()):
            self.assertEqual(accelerator.select("auto"), "cpu")
            command, = uv.call_args.args
            self.assertIn(accelerator.sys.executable, command)
            self.assertIn("win_amd64.whl#sha256=", command[-1])


@unittest.skipUnless(find_spec("numpy"), "Requires the learning dependencies")
class SessionTests(unittest.TestCase):
    def test_hold_trial_is_separate_and_subsequent_starts_use_own_checkpoint(self):
        args = overnight.parse(["--continue-trial"])
        self.assertEqual(args.out, Path("runs/hold-trial"))
        self.assertEqual(overnight.parse([]).out, Path("runs/overnight"))
        a = start(self.out, continue_trial=True)
        self.assertEqual(a.next_seed, 101800)
        self.assertEqual(a.totals["finished"], 1800)
        self.assertEqual(a.weights["overcommit"], 2)
        self.play(a)
        a.save(self.out)
        self.same(a, start(self.out, continue_trial=True))

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "training run"
        self.out.mkdir()

    def play(self, state, device="cpu"):
        opt = state.optimizer
        samples, stats = rollout(EconomyEnv(), state.model, state.next_seed)
        _, used = overnight._update(opt, samples, device, strict=False)
        # Shrink wall time by simulating just the first deal here. Tests of
        # full 30-game scheduling and packed transfers live in test_selfplay_pool.
        state.rounds += 1
        stats["games"] = 30
        state.totals.update(stats)
        return used

    def same(self, left, right):
        self.assertEqual(left.describe(), right.describe())
        self.assertEqual(left.optimizer.rng.bit_generator.state, right.optimizer.rng.bit_generator.state)
        for a, b in ((left.model.params, right.model.params),
                     (left.optimizer.m, right.optimizer.m), (left.optimizer.v, right.optimizer.v)):
            for key in a:
                np.testing.assert_array_equal(a[key], b[key])

    def test_exact_resume_with_optimizer_rng_and_policy_compatibility(self):
        a = start(self.out, {"power": .75})
        self.play(a)
        a.save(self.out)
        b = start(self.out)
        self.assertEqual(b.next_seed, FIRST_DEAL + 30)
        self.assertEqual(b.weights["power"], .75)
        self.same(a, b)
        self.play(a)
        self.play(b)
        self.same(a, b)
        b.save(self.out)
        self.same(b, start(self.out))
        model = DeepPolicy.load(self.out / "policy.npz")
        for key in a.model.params:
            np.testing.assert_array_equal(model.params[key], a.model.params[key])
        with self.assertRaisesRegex(ValueError, "weights differ"):
            start(self.out, {"power": 1.5})

    def test_damaged_newest_snapshot_recovers_previous_and_preserves_it(self):
        state = start(self.out)
        for _ in range(2):
            self.play(state)
            state.save(self.out)
        path = self.out / "policy.npz"
        path.write_bytes(path.read_bytes()[:256])
        previous = self.out / "previous.npz"
        complete = previous.read_bytes()
        with redirect_stdout(StringIO()):
            recovered = start(self.out)
        self.assertEqual(recovered.rounds, 1)
        self.play(recovered)
        recovered.save(self.out)
        self.assertEqual(previous.read_bytes(), complete)
        self.same(start(self.out), state)
        path.write_bytes(b"corrupt")
        previous.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "preserved"):
            start(self.out)
        self.assertEqual(path.read_bytes(), b"corrupt")

    def test_exclusive_writer_and_failed_atomic_save(self):
        with exclusive(self.out):
            with self.assertRaises(RuntimeError), exclusive(self.out):
                self.fail("concurrent writer")
        with exclusive(self.out):
            state = start(self.out)
            self.play(state)
            state.save(self.out)
            self.play(state)
            with patch("game.overnight_state.np.savez", side_effect=OSError("full")):
                with self.assertRaises(OSError):
                    state.save(self.out)
            self.assertEqual(start(self.out).rounds, 1)

    def test_best_model_and_newest_checkpoint_remain_separate(self):
        state = start(self.out)
        self.play(state)
        state.measure(Counter(wins=103, games=180, active_games=180))
        state.save(self.out)
        best = state.model.params["s"].copy()
        self.play(state)
        state.measure(Counter(wins=92, games=180, active_games=180))
        state.save(self.out)
        state = start(self.out)
        self.assertEqual(state.best["round"], 1)
        self.assertEqual(state.validation["round"], 2)
        np.testing.assert_array_equal(DeepPolicy.load(self.out / "best.npz").params["s"], best)
        self.assertFalse(np.array_equal(state.model.params["s"], best))

    def test_cuda_error_retries_this_batch_once_on_cpu(self):
        a, b = start(self.out), start(self.out)
        self.play(a)
        with patch("game.torch_ppo.train", side_effect=RuntimeError("device lost")), \
                redirect_stdout(StringIO()):
            self.assertEqual(self.play(b, "cuda"), "cpu")
        self.same(a, b)

    def test_windows_defaults_and_short_timed_session(self):
        with patch.object(overnight.os, "cpu_count", return_value=24):
            defaults = overnight.parse([])
        self.assertEqual((defaults.hours, defaults.workers, defaults.device), (8., 10, "auto"))
        args = overnight.parse(["--out", str(self.out), "--hours", "1e-8", "--no-eval",
                                "--device", "cpu", "--workers", "1", "--no-review"])
        with redirect_stdout(StringIO()):
            trained = overnight.run(args)
        self.assertEqual(trained.rounds, 1)
        self.assertEqual(trained.totals["games"], 30)
        self.assertGreater(trained.totals["plays"], 0)
        status = json.loads((self.out / "status.json").read_text())
        self.assertEqual(status["stage"], "complete")
        self.assertEqual(status["next_seed"], FIRST_DEAL + 30)
        self.same(trained, start(self.out))

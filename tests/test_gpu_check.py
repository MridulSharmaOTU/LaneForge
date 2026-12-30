"""The launcher GPU probe must use strict CUDA without opening a training run."""

from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

if find_spec("numpy"):
    import numpy as np

    from game import accelerator, overnight, torch_ppo


@unittest.skipUnless(find_spec("numpy"), "Requires the learning dependencies")
class GPUCheckTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(TemporaryDirectory())) / "training run"
        self.args = overnight.parse(["--check-gpu", "--out", str(self.out)])
        self.log = self.enterContext(redirect_stdout(StringIO()))
        self.torch = Mock(__version__="2.8.0+cu126", __spec__=Mock())
        self.torch.version.cuda = "12.6"
        self.torch.cuda.get_device_name.return_value = "NVIDIA GeForce RTX 4070"
        self.torch.cuda.get_device_properties.return_value.total_memory = 12 * 2**30
        self.torch.ones.return_value = np.ones((2, 2))
        self.enterContext(patch.dict(sys.modules, torch=self.torch))

    def tearDown(self):
        self.assertFalse(self.out.exists())

    def test_managed_install_and_one_update(self):
        def simulate_cuda(opt, samples, *, device, **kwargs):
            self.assertEqual(device, "cuda")
            self.assertEqual(len(samples), 1)
            return opt.train(samples, **kwargs)

        with patch("importlib.util.find_spec", return_value=None), \
                patch.dict(accelerator.os.environ, LF_UV="local-uv"), \
                patch.object(sys, "platform", "win32"), \
                patch.object(accelerator, "_detect_nvidia", return_value=True), \
                patch.object(accelerator.subprocess, "run") as uv, \
                patch.object(torch_ppo, "train", side_effect=simulate_cuda) as train:
            overnight.run(self.args)
        uv.assert_called_once()
        train.assert_called_once()
        self.torch.ones.assert_called_once_with((2, 2), device="cuda")
        for detail in ("RTX 4070", "PyTorch 2.8.0", "CUDA 12.6", "12.0 GiB VRAM",
                       "GPU check passed"):
            self.assertIn(detail, self.log.getvalue())

    def test_cpu_only_build_cannot_pass(self):
        self.torch.version.cuda = None
        with self.assertRaisesRegex(RuntimeError, "no CUDA support"):
            overnight.run(self.args)
        self.torch.ones.assert_not_called()
        self.assertNotIn("Training device: CPU", self.log.getvalue())

    def test_failed_or_skipped_update_cannot_pass(self):
        for error, reason in ((RuntimeError("device lost"), "device lost"),
                              (None, "did not update")):
            with patch.object(torch_ppo, "train", side_effect=error), \
                    self.assertRaisesRegex(RuntimeError, reason):
                overnight.run(self.args)
        self.assertNotIn("GPU check passed", self.log.getvalue())

    def test_explicit_cpu_request_never_triggers_install(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            overnight.parse(["--check-gpu", "--device", "cpu"])

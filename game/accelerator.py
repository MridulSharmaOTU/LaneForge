"""Probe the local training device. Only train.cmd manages optional dependencies."""

import os
from pathlib import Path
import shutil
import subprocess
import sys


# Official Windows x64 Python 3.12 wheel. Referencing the wheel directly avoids
# choosing between similarly named distributions on different package indexes.
TORCH_WHEEL = (
    "https://download.pytorch.org/whl/cu126/torch-2.8.0%2Bcu126-cp312-cp312-win_amd64.whl"
    "#sha256=f6c79eac0018f9d131479ee1b7a68edb030619a316bfbc69275043aa4f338e4c"
)


def _detect_nvidia():
    tool = shutil.which("nvidia-smi")
    if not tool:
        tool = Path(os.getenv("ProgramFiles", r"C:\Program Files")) / (
            "NVIDIA Corporation/NVSMI/nvidia-smi.exe")
        if not tool.is_file():
            return False
    probe = subprocess.run([tool, "--query-gpu=name", "--format=csv,noheader"],
                           capture_output=True, timeout=15)
    return probe.returncode == 0 and bool(probe.stdout.strip())


def _torch():
    from importlib.util import find_spec
    if find_spec("torch") is None:
        uv = os.environ.get("LF_UV")
        if sys.platform != "win32" or not uv:
            raise RuntimeError("PyTorch unavailable. The Windows launcher can install it automatically.")
        if not _detect_nvidia():
            raise RuntimeError("No accessible NVIDIA GPU found by nvidia-smi.")
        print("NVIDIA GPU detected. Installing the PyTorch CUDA 12.6 build once (several GB).",
              flush=True)
        subprocess.run([uv, "pip", "install", "--no-config", "--python", sys.executable,
                        "--only-binary", ":all:", "torch @ " + TORCH_WHEEL],
                       check=True, timeout=2700)
    import torch
    if not torch.version.cuda:
        raise RuntimeError(f"PyTorch {torch.__version__} has no CUDA support. "
                           "Install a CUDA-enabled PyTorch build.")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable. Check the NVIDIA driver.")
    x = torch.ones((2, 2), device="cuda")
    if (x @ x)[0, 0].item() != 2.0:
        raise RuntimeError("CUDA arithmetic check failed")
    return torch.cuda.get_device_name(0)


def select(request):
    if request != "cpu":
        try:
            name = _torch()
            print(f"Training device: {name} (PyTorch CUDA).")
            return "cuda"
        except (RuntimeError, ImportError, OSError, subprocess.SubprocessError, AssertionError) as error:
            if request == "cuda":
                raise RuntimeError(f"CUDA required but initialization failed: {error}") from error
            print(f"CUDA setup skipped or failed: {error}")
    print("Training device: CPU (NumPy).")
    return "cpu"


def check_gpu():
    """Test the managed CUDA backend on a disposable policy and a legal decision."""
    from random import Random

    from . import torch_ppo
    from .deep import Adam, DeepPolicy
    from .env import RiftboundEnv

    try:
        device = select("cuda")
        import torch

        memory = torch.cuda.get_device_properties(0).total_memory / 2**30
        print(f"PyTorch {torch.__version__} | CUDA {torch.version.cuda} | {memory:.1f} GiB VRAM",
              flush=True)

        model = DeepPolicy()
        opt = Adam(model, rate=.0002, seed=42)
        sample = model.sample(RiftboundEnv().reset(42), Random(42))
        # Force a gradient through both heads, which start at zero.
        sample.advantage = sample.target = 1.
        torch_ppo.train(opt, [sample], epochs=1, batch_size=1, device=device)
        if opt.t != 1 or not all(model.params[k].any() for k in ("logit", "value")):
            raise RuntimeError("The PPO step did not update both policy and value weights.")
    except (RuntimeError, ImportError, OSError, ArithmeticError, AssertionError) as error:
        raise RuntimeError(f"GPU check failed: {error}\n"
                           "Run nvidia-smi to verify the GPU and update your NVIDIA driver "
                           "if needed.") from error
    print("GPU check passed: one CUDA PPO update completed. No checkpoint written.")

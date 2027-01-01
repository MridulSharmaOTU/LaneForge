# Overnight training on Windows

This guide covers the earlier BO1 experiment. For continuous best-of-three training with `train.cmd`, use [the Phase 2 guide](PHASE2.md).

Extract the entire ZIP to a local folder you can write to, such as a short path in your user directory. In File Explorer, open the extracted folder, type `powershell` in the address bar and press Enter. Run one command or double-click **train-bo1.cmd**.

```powershell
.\train-bo1.cmd
```

The console prints the selected training device, worker count, games per second and time remaining. Wait for the first completed round to confirm startup. Keep the console open. The launcher requests that Windows stay awake while training. The monitor can turn off. Manual sleep, closing a laptop lid, shutting down or a Windows restart can interrupt the run.

## Check the RTX 4070

The following commands are optional. The first checks whether the NVIDIA driver sees the card. The second checks the private Python environment used for training and performs one real CUDA PPO update on a disposable model. It exits without opening a run or changing any checkpoints.

```powershell
nvidia-smi
.\train-bo1.cmd --check-gpu
```

Expect the name **NVIDIA GeForce RTX 4070**, the installed PyTorch and CUDA versions, available hardware capacity in GiB, and **GPU check passed**. The CUDA version shown by the driver can differ from the one PyTorch uses. A driver listing alone cannot confirm that PyTorch can train.

Use `.\train-bo1.cmd --device cuda` to start the overnight run and stop on any GPU failure. A console line with **CUDA  round** confirms a completed update. The `device` field in `runs\overnight\status.json` records the most recent training device. Normal `.\train-bo1.cmd` allows CPU fallback. To watch usage, run `nvidia-smi -l 2` in a separate PowerShell window. Expect mostly CPU activity between brief GPU updates.

## First launch

The launcher targets 64-bit Windows 10 and 11. It downloads a pinned uv package from PyPI, verifies its SHA-256 digest, and uses uv to install managed Python 3.12 and NumPy 2.3.5 from [requirements.txt](requirements.txt). For an NVIDIA GPU it also downloads PyTorch 2.8.0 with CUDA 12.6 from the official PyTorch server. The initial download can take several minutes. Allow several GB of disk space for downloads and installation. No separate CUDA toolkit, system Python, administrator installation or PowerShell policy change is required. The private environment and cache live in `%LOCALAPPDATA%\LaneForge\runtime-v1`. Keep the NVIDIA driver current.

On a 24-thread Ryzen 9 9900 the default is ten simulation workers, each with one numerical-library thread. They play 30 best-of-one games per round, covering every starting order of the six Origins decks. The RTX 4070 handles batches of PPO updates. GPU usage will be intermittent because legal game simulation and individual action selection run on the CPU. The network is small. GPU acceleration does not guarantee a speedup over CPU training.

If CUDA setup or an update fails in automatic mode, a console message identifies the problem. Training switches to NumPy on the CPU. A failed GPU update leaves the original weights and optimizer state intact, so the same round can be retried. If the console reports CPU unexpectedly, check the NVIDIA driver, internet connection, disk space and the Microsoft Visual C++ x64 runtime. The `--device cuda` option makes a CUDA failure stop the run instead of falling back.

## What happens overnight

The first run starts from [the economy model](learning/economy/policy.npz) trained on the six lists. It trains with the [revised reward schedule](LEARNING.md), including the decisive hold test and the excess spending adjustment. The supplied starting policy predates this change. No pro data is used. Overnight training uses a fresh Adam optimizer with learning rate 0.0002, three epochs per round and minibatches of 512 choices. It starts at shuffle seed 100000. Every subsequent run in the same output folder restores the saved model, moments, optimizer step, random generator, reward weights and next deal. GPU and CPU numerical results can differ.

**Upgrading a previous run.** Existing checkpoints retain their saved weights and optimizer. New games use the updated hold test. Old default, tempered and win-only checkpoints receive excess spending weights of 2, 0.4 and 0 respectively. Historical counts remain in the totals. Use a separate folder such as `.\train-bo1.cmd --out runs\new-rules` for an independent run and clean counters.

**Continue the supplied 1,800-game trial.** Run the following command to continue from the included [trial model](learning/hold-v2/policy.npz), optimizer and next deal (101800). This uses `runs\hold-trial` for all output, leaving the supplied example intact. Use the same command again to resume your own progress in that folder.

```powershell
.\train-bo1.cmd --continue-trial --device cuda
```

Each invocation adds **eight hours** by default. The timer starts after setup. The current round finishes before stopping. Every 15 minutes and at normal completion, the trainer checks the latest policy against the original economy checkpoint on 90 fixed validation deals. It exchanges seats to play 180 games each time. The validation results never feed the PPO updates. The best score helps select a checkpoint. Measuring playing strength requires separate games. Longer runs can regress. The trainer keeps both the latest and highest-scoring models.

The first round, roughly every minute thereafter, and the end of a run produce a resumable checkpoint. A second copy retains the preceding save. If the latest file is damaged, relaunching recovers the previous checkpoint when possible. Press **Ctrl+C once** to finish the current round and save early. This skips the morning export. Closing the window abruptly loses work since the last save. Reopen the same folder and run the same command to continue. No automatic restart after a reboot is configured.

## Morning files

All paths below are relative to `runs\overnight` by default or `runs\hold-trial` for the supplied trial.

| File | Contents |
|---|---|
| `policy.npz` | Latest model plus all state needed to resume training |
| `best.npz` | Policy with the most wins on the validation deals, after a complete check |
| `previous.npz` | Previous resumable checkpoint after a second save |
| `status.json` and `progress.jsonl` | Current counts and progress history, including validation results |
| `rewards.json` | Reward weights used for this run |
| `morning\review.html` | 30 new games played by the latest model, with both starting orders |
| `morning\rewards.html` | Interactive reward breakdown for the same games |
| `morning\manifest.json` | Seeds, scores, model round and selected rule-check warnings |
| `morning\policy.npz` | Portable copy of the policy used in the viewer |

The final checks and replay export take additional time. The output is saved before those steps. A new morning export preserves the preceding review in `morning.previous`. The viewer prefers active games with combat and records retries in the manifest. Validation uses every scheduled deal. Both model files load with `DeepPolicy.load(...)`. To continue on another computer, copy the whole extracted folder including `runs\overnight` and run the launcher there.

## Optional commands

Each line is a separate alternative. The short test uses a different output folder. Use a fresh folder to start an independent experiment or change rewards. Editing a run’s exported JSON does not change its checkpoint.

```powershell
.\train-bo1.cmd --rounds 1 --out runs\test
.\train-bo1.cmd --hours 10
.\train-bo1.cmd --workers 6 --device cpu
.\train-bo1.cmd --config rewards.json --out runs\custom
.\train-bo1.cmd --config resources\rewards-tempered.json --out runs\tempered
.\train-bo1.cmd --config resources\rewards-outcome.json --out runs\outcome
.\train-bo1.cmd --help
```

The Python entry point is `python -m game.overnight` in an already prepared environment. Its default is automatic device selection. The Windows launcher handles dependency installation. Use `--no-eval` to skip validation or `--no-review` to omit the HTML export.

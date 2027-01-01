# Train a best-of-three Riftbound evaluator on Windows 11

Extract the entire download to a writable local folder, separate from earlier versions. Open that folder in File Explorer, type `powershell` in the address bar and press Enter. Run this command to start or resume.

```powershell
.\train.cmd
```

The first launch downloads a private Python 3.12 runtime, NumPy 2.3.5 and the official Windows PyTorch 2.8 CUDA 12.6 build. Allow several GB of free space and keep the PC plugged in. The launcher uses the NVIDIA driver and manages dependencies under `%LOCALAPPDATA%\LaneForge\runtime-v1`. A separate CUDA toolkit is unnecessary. The default requires working CUDA. An installation or device error stops the command with a diagnostic.

On a 24-thread Ryzen 9 9900 the default is ten simulation workers. They resolve game rules and choose legal actions on the CPU. The RTX 4070 updates the network in batches. GPU utilization will rise during learning and fall during game generation, validation and replay export. The trainer requests that Windows stay awake while running. Normal display sleep is fine.

**There is no default time limit.** Press **Ctrl+C once** and leave the window open until the current round finishes and the save is confirmed. Allow an ongoing validation or replay export to finish. A second interrupt or a forced shutdown can lose unsaved work. Run the same command again to resume. Each run has an exclusive writer lock.

## Verify the GPU

```powershell
nvidia-smi
.\train.cmd --check-gpu
```

The first command should list your RTX 4070. The second prints the device, PyTorch version, CUDA build and VRAM, generates a disposable match, and checks that a CUDA optimizer update changes the actor and both outcome heads. Look for **GPU check passed**. This check leaves your model untouched. Update the Windows NVIDIA driver if the card or CUDA fails detection. In training, a completed **CUDA round** confirms an actual update.

## Choose a starting point

Use one of the following commands for a new folder. The first three use the same default output folder. Pick one before the initial launch. For a second experiment, supply another `--out` path, then use that path when resuming and reviewing.

| Goal | PowerShell |
|---|---|
| Start the standard run or resume its checkpoint | `.\train.cmd` |
| Continue the supplied 360-match BO3 pilot, including its optimizer | `.\train.cmd --continue-trial` |
| Start from your own older BO1 deep policy | `.\train.cmd --init "C:\My old run\policy.npz"` |
| Let the policy choose among all remaining registered fields | `.\train.cmd --learn-fields --out runs\field-study` |
| Run a one-round GPU smoke test in a separate folder | `.\train.cmd --rounds 1 --out runs\test` |
| Run six CPU workers for another two hours | `.\train.cmd --workers 6 --hours 2` |
| Test the PyTorch path on CPU | `.\train.cmd --device cpu --rounds 1 --out runs\cpu-test` |

Use `--init` only for the first launch of a new run. To resume, omit it. A BO1 import uses the frozen policy as a starting preference for play decisions. The default imports [the hold-v2 policy](learning/hold-v2/policy.npz). New game and match estimates start at 50%. The optional pilot already has trained estimates and uses the submitted field plan. Existing BO1 runs, reward experiments and flags remain separate. [The earlier launcher](OVERNIGHT.md) is now `train-bo1.cmd`.

## Watch a match

Open **LaneForge-BO3-Replays.html** for the bundled pilot. To make new replays from your own latest saved round, run the command below. It works in a second PowerShell window while training continues. Wait until the first checkpoint exists and avoid running two exports to the same folder at once.

```powershell
.\review.cmd
```

Open **runs\phase2\review\review.html** in a current browser. The page is self-contained. The matchup title lists the Game 1 starter first. Each individual game places its own starter at the bottom. The score follows the players through seat changes. Use **Setup & sideboard** to see the roll winner or previous loser, play or draw choice, battlefield, private changes from Game 1, and cards publicly seen in earlier games. Expand **Setup decisions & win estimates** for the order of decisions. Game 3 appears after a 1–1 split. Use the arrow keys to step through decisions and Shift with arrows to move by turns.

**Game** and **Match** show the acting player's estimates immediately before that decision. The perspective changes with the actor. These numbers can be poorly calibrated, particularly early in training or on forced decisions. They do not score the available alternatives. The offline viewer can show private hands, deck order and both sideboards. Training uses only the acting player's observation. **Flag setup** and **Flag decision** save review notes. Export flags before closing. Flags never update the model automatically.

A review generates a fresh match for each of the 30 directed pairings. To show both opening orders, it resamples setup before mulligans until the first listed deck starts. It accepts both sweeps and deciders. Training and validation have no opener filter. The archive at [learning/phase2-pilot/matches.jsonl](learning/phase2-pilot/matches.jsonl) holds the recorded pilot review choices. Exported reviews are separate from training trajectories.

| Task | PowerShell |
|---|---|
| Review the separate field study | `.\review.cmd --out runs\field-study` |
| Quickly export three matches | `.\review.cmd --review-count 3` |
| Review latest versus the best validation checkpoint | `.\review.cmd --against runs\phase2\best.npz` |
| Review latest versus the pilot | `.\review.cmd --against learning\phase2-pilot\policy.npz` |

With `--against`, the latest policy controls the first listed deck for the whole match. Open `comparison\review.html` under the run folder. These games are for inspection. The fixed Game 1 opener makes them unsuitable for estimating an unbiased head-to-head win rate.

## What the learner sees

[The match environment](game/match.py) implements the six registrations and [field plans](resources/bo3.json). Each round samples 30 matches, one per ordered pair of different decks. It trains one shared actor with two evaluation outputs. The acting player's observation includes the score, revealed legends and champions, their own registration and changes, prior fields and public card disclosures. During play it includes the current board, private hand, allowed looks and legal menu. The encoder uses a summary of that information, including previous sightings and the last public hand reveal. Repeated sightings can refer to the same card. Opponent swaps, unexposed hands, future draws, seeds and viewer data stay outside the model.

The [match rules](RULES.md) define the setup order, including format assumptions. The standard run uses your labeled field plans. With `--learn-fields`, the labels give a starting preference and the model can explore all legal fields. Both modes learn play or draw, private exchanges, mulligans and in-game decisions. Initial preferences favor going first and gradually favor ending sideboarding after more exchanges. There is no prescribed matchup guide.

[Self-play](game/phase_play.py) records every non-forced decision against the legal menu available at that moment. A match reaching the 3,000-decision safety limit in any game is excluded from learning. Its attempted actions and exclusion remain visible in the counters. A sweep stops with two games. For a player who loses Game 1 but wins the match, Game 1 decisions receive game target 0 and match target 1. The next game's starting seat cannot change that attribution.

[The learner](game/phase_train.py) makes three shuffled passes over the round, using minibatches of up to 512 decisions and AdamW. The actor uses clipped PPO with eventual match outcome minus the pre-update match estimate, normalized across decisions. Binary cross-entropy trains both outcome heads. This gives early decisions credit for later results. BO1 energy weights and seventh-point bonuses are absent from this training objective. A single lost game cannot establish that a particular choice was wrong. This phase learns from sampled lines. Exhaustive search, counterfactual move rankings, pro-game supervision, deck construction and a calibrated opponent card distribution remain future work.

## Check progress and recover a run

The default folder is **runs\phase2**. Keep a copy of this folder before changing versions.

| File | Meaning |
|---|---|
| `policy.npz` | Latest complete save, including policy, evaluator, BO1 base, optimizer, deck fingerprint and next training seed |
| `previous.npz` | Previous valid save, used automatically if the latest is unreadable |
| `status.json` | Live round, saved round, device, counts, loss and latest validation |
| `progress.jsonl` | Append-only progress events. Training, validation and stopping can share a round number |
| `best.npz` | Inference copy with the lowest observed validation match Brier score |
| `review\manifest.json`, `matches.jsonl`, `review.html` | Latest review summary, decisions and offline viewer |

Checkpoints are written after the first round, at round boundaries about every minute, before scheduled validation or export, and on graceful stopping. After interruption, `saved_round` and the loaded checkpoint determine where training resumes. The previous round's policy is retained during replacement. If recovering an older save, progress events may repeat a round. A different deck registration or incompatible feature layout requires a new run.

By default, validation runs after the first round, every 25 rounds and at a requested time or round limit. Each check uses 30 fresh matches excluded from training. The **Brier score** is mean squared probability error across non-forced decisions. Lower is better. Compare against `reference_brier` for a 50% game estimate and a match estimate of 25%, 50% or 75% based on the score. Calibration groups predictions and reports actual outcomes within each group. Decisions in the same match are correlated. A low score on one batch does not establish playing strength or convergence.

The viewer refreshes every 100 rounds and at a requested time or round limit. Ctrl+C saves training without requesting another export. Run `review.cmd` afterward. Customize frequencies with `--eval-every` and `--review-every` in rounds, using 0 to disable either. Save a copy of a review before the next refresh if you want to keep it.

## Pilot evidence

The bundled checkpoint was trained on CPU for 12 rounds. It completed **360 matches, 871 games, 68,937 non-forced choices and 1,574 exchanges** with zero truncations. The final 30 fresh validation matches gave per-decision Brier scores of 0.182 for games and 0.164 for matches. Reference scores were 0.250 and 0.212. See [the pilot status](learning/phase2-pilot/status.json) for counts and calibration. The independent replay set contains 21 sweeps and 9 deciders. This short test verifies the workflow. Hardware-specific speed and CUDA behavior still require a run on your PC.

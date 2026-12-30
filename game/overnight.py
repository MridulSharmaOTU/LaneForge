"""Run a timed, automatically resumable, six-deck self-play session."""

import argparse
from contextlib import contextmanager
from datetime import datetime
import json
import math
import os
from pathlib import Path
import signal
import time

# Also runs for the spawned Windows worker interpreter, before any NumPy import.
if __name__ in ("__main__", "__mp_main__"):
    for setting in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
                    "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS"):
        os.environ[setting] = "1"

import numpy as np

from . import accelerator
from .deep import DeepPolicy
from .overnight_state import BASE, exclusive, start, write_json
from .selfplay_pool import SelfPlayPool


VALIDATION_SEED = 10**12
REVIEW_SEED = 2 * 10**12
BATCH = 512
EPOCHS = 3
SAVE_SECONDS = 60
EVAL_SECONDS = 900


def worker_count():
    # Leave two physical cores free on a 12-core, 24-thread Ryzen 9 9900.
    logical = os.cpu_count() or 1
    return min(10, max(1, logical // 2))


@contextmanager
def awake():
    """Temporarily request system availability. Display sleep remains enabled."""
    active = False
    if os.name == "nt":
        import ctypes
        set_state = ctypes.windll.kernel32.SetThreadExecutionState
        active = set_state(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
        if not active:
            print("Windows could not inhibit idle sleep. Check your power settings.")
    try:
        yield
    finally:
        if active:
            set_state(0x80000000)


@contextmanager
def stop_signal():
    stop = [False]

    def on_interrupt(signum, frame):
        if stop[0]:
            raise KeyboardInterrupt
        stop[0] = True
        print("\nStopping at the next round boundary. Press Ctrl+C again to exit immediately.")

    original = signal.signal(signal.SIGINT, on_interrupt)
    try:
        yield stop
    finally:
        signal.signal(signal.SIGINT, original)


def _update(opt, samples, device, strict):
    if not samples:
        raise RuntimeError("No training decisions in this round")
    advantages = np.array([s.advantage for s in samples])
    mean, scale = float(advantages.mean()), max(.01, float(advantages.std()))
    for sample in samples:
        sample.advantage = (sample.advantage - mean) / scale
    if device == "cuda":
        from .torch_ppo import train
        try:
            loss = train(opt, samples, epochs=EPOCHS, batch_size=BATCH)
            return loss, device
        except (RuntimeError, ArithmeticError, OSError, ImportError) as exc:
            if strict:
                raise
            # torch_ppo only commits after a complete, finite set of updates.
            print(f"GPU training failed: {exc}\nRetrying this round on CPU and staying on CPU.")
    return opt.train(samples, epochs=EPOCHS, batch_size=BATCH), "cpu"


def _validate(state, pool):
    print("Checking 180 games against the starting model, swapping seats on every deal.", flush=True)
    counts = pool.evaluate(state.model, DeepPolicy.load(BASE), VALIDATION_SEED, rounds=3)
    state.measure(counts)
    print(f"Validation: {counts['wins']}/{counts['games']} wins, "
          f"{counts['active_games']} active, {counts['truncated']} timeouts.", flush=True)


def _run(args, state, pool, device, stop):
    out = args.out
    first_round = state.rounds
    first_games = state.totals["games"]
    now = time.monotonic()
    began = last_save = last_eval = now
    last_log = now - 60
    end = began + args.hours * 3600 if args.rounds is None else None
    session = dict(workers=args.workers, started=datetime.now().isoformat(timespec="seconds"),
                   starting_round=first_round, target_rounds=args.rounds,
                   hours=None if args.rounds else args.hours)
    print("Press Ctrl+C once to finish the current round and save. "
          "Rerun the launcher to continue.", flush=True)

    def report(stage):
        elapsed = time.monotonic() - began
        record = dict(**state.describe(), **session, stage=stage, device=device,
                      session_seconds=round(elapsed, 2), updated=datetime.now().isoformat(timespec="seconds"))
        write_json(out / "status.json", record)
        with (out / "progress.jsonl").open("a", encoding="utf-8") as log:
            print(json.dumps(record, allow_nan=False, separators=(",", ":")), file=log)

    while True:
        samples, counts = pool.collect(state.model, state.next_seed)
        loss, device = _update(state.optimizer, samples, device, args.device == "cuda")
        state.rounds += 1
        state.totals.update(counts)
        del samples
        now = time.monotonic()
        completed = state.rounds - first_round
        finished = (completed >= args.rounds if end is None else now >= end)
        if now - last_log >= 30 or finished or stop[0]:
            speed = (state.totals["games"] - first_games) / max(.001, now - began)
            remaining = (f"{args.rounds - completed} round{'s' if args.rounds - completed != 1 else ''}" if end is None else
                         f"{max(0, end - now) / 3600:.2f} hours")
            print(f"{datetime.now():%H:%M:%S}  {device.upper()}  round {state.rounds:,}  "
                  f"{state.totals['games']:,} games  {speed:.1f} games/s  "
                  f"{state.totals['truncated']} timeouts  loss {loss:.4f}  {remaining} left",
                  flush=True)
            last_log = now
        evaluate = not args.no_eval and not stop[0] and (finished or now - last_eval >= EVAL_SECONDS)
        if completed == 1 or now - last_save >= SAVE_SECONDS or finished or stop[0] or evaluate:
            state.save(out)
            report("training")
            last_save = now
        if evaluate:
            _validate(state, pool)
            # The optimizer and seeds are unchanged by a validation run.
            state.save(out, rotate=False)
            last_eval = time.monotonic()
            report("validated")
        if stop[0] or finished or (end is not None and time.monotonic() >= end):
            report("stopped" if stop[0] else "complete")
            return


def run(args):
    if args.check_gpu:
        return accelerator.check_gpu()
    out = args.out.resolve()
    args.out = out
    with exclusive(out), awake():
        state = start(out, args.config, continue_trial=args.continue_trial)
        write_json(out / "rewards.json", state.weights)
        print(f"Output: {out}")
        if state.rounds:
            print(f"Resuming after {state.rounds:,} rounds. Next deal: {state.next_seed}.")
        else:
            print("Starting from the trained Origins economy model. All six decks are in rotation.")
        device = accelerator.select(args.device)
        print(f"CPU simulation workers: {args.workers}. Each round covers 30 ordered matchups.",
              flush=True)
        with stop_signal() as stop, SelfPlayPool(args.workers, state.weights) as pool:
            _run(args, state, pool, device, stop)
        print(f"After {state.totals['finished']:,} completed games, model saved to {out / 'policy.npz'}.",
              flush=True)
        if not stop[0] and not args.no_review:
            from .morning import publish
            print("Building the 30-game review and reward tuner...", flush=True)
            info = publish(out, state.model, REVIEW_SEED + 3000 * state.rounds, state.weights, state.rounds)
            print(f"Open {out / 'morning/review.html'} ({info['warnings']} flagged decisions).")
        return state


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument("--hours", type=float, default=8., help="hours for this session (default 8)")
    duration.add_argument("--rounds", type=int, help="instead run this many more 30-game rounds")
    parser.add_argument("--workers", type=int, default=worker_count())
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--check-gpu", action="store_true",
                        help="test one CUDA PPO update and exit without opening a training run")
    parser.add_argument("--config", type=Path, help="reward weights for a new training run")
    parser.add_argument("--out", type=Path, help="run folder (default runs/overnight)")
    parser.add_argument("--continue-trial", action="store_true",
                        help="continue the bundled 1,800-game hold trial in runs/hold-trial")
    parser.add_argument("--no-eval", action="store_true", help="skip validation games")
    parser.add_argument("--no-review", action="store_true", help="skip export of 30 review games")
    args = parser.parse_args(argv)
    if args.continue_trial and (args.out or args.config):
        parser.error("--continue-trial uses its own run folder and saved rewards")
    if args.out is None:
        args.out = Path("runs/hold-trial" if args.continue_trial else "runs/overnight")
    if args.check_gpu and args.device == "cpu":
        parser.error("--check-gpu cannot be combined with --device cpu")
    if not math.isfinite(args.hours * 3600) or args.hours <= 0:
        parser.error("--hours must be positive and finite")
    if args.rounds is not None and args.rounds < 1:
        parser.error("--rounds must be positive")
    if not 1 <= args.workers <= 30:
        parser.error("--workers must be in 1..30")
    return args


if __name__ == "__main__":
    try:
        run(parse())
    except (RuntimeError, OSError, ValueError, ArithmeticError) as error:
        raise SystemExit(f"Training error: {error}") from error
    except KeyboardInterrupt:
        raise SystemExit("Interrupted. Run the same command again to resume the last saved round.")

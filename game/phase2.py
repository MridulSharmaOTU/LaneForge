"""Continuous BO3 self-play. One CPU simulation pool, one batched PyTorch learner."""

import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zipfile import BadZipFile

if __name__ in ("__main__", "__mp_main__"):
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
                "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS"):
        os.environ[key] = "1"

import numpy as np

from . import accelerator
from .benchmark import PAIRS
from .deep import DeepPolicy
from .decks import DECK_ALIASES
from .match import registration
from .overnight import awake, stop_signal, worker_count
from .overnight_state import _replace, exclusive, write_json
from .phase_model import BASE, Model
from .phase_play import Simulator, rollout

FIRST_SEED = 5_000_000
CHECK_SEED = 10**12
REVIEW_SEED = 2*10**12
VERSION = 1
SAVE_SECONDS = 60
PILOT = BASE.parents[1] / "phase2-pilot" / "policy.npz"


def registration_key():
    return sha256(repr(tuple(map(registration, DECK_ALIASES))).encode()).hexdigest()


def prepare(device):
    # Install only inside the private Windows runtime. Use the same verified
    # CUDA wheel even if a Windows user wants one CPU-only diagnostic round.
    if (find_spec("torch") is None and sys.platform == "win32" and
            os.getenv("LF_UV") and device == "cpu"):
        subprocess.run([os.environ["LF_UV"], "pip", "install", "--no-config", "--python",
                        sys.executable, "--only-binary", ":all:", "torch @ " + accelerator.TORCH_WHEEL],
                       check=True, timeout=2700)
    if device == "cuda":
        accelerator.select("cuda")
    import torch
    if device == "cuda":
        print(f"PyTorch {torch.__version__} | CUDA {torch.version.cuda} | "
              f"{torch.cuda.get_device_properties(0).total_memory/2**30:.1f} GiB VRAM")
        torch.set_float32_matmul_precision("high")
    else:
        print(f"Training device: CPU (PyTorch {torch.__version__}).")
    torch.set_num_threads(1)


def check_gpu():
    from .phase_train import Learner
    m = Model()
    batch, counts = rollout(PAIRS[0], 321, m)
    learner = Learner(m, "cuda")
    learner.update([batch], 9, epochs=1)
    if not m.params["actor"].any() or not np.all(m.params["heads"].any(axis=0)):
        raise RuntimeError("CUDA failed to update the policy and both estimators")
    print(f"GPU check passed. Updated the actor and both win estimates from "
          f"{counts['games']} games on a disposable model. No checkpoint written.")


def _read(path, *, resume):
    # Keep file handles short, especially if a review is exported on Windows.
    with np.load(BytesIO(path.read_bytes()), allow_pickle=False) as arrays:
        m = Model.from_arrays(arrays)
        meta = json.loads(arrays["session"].item())
        if meta["registration"] != registration_key():
            raise ValueError("Registered decks have changed. Start a separate run.")
        if (meta["version"] != VERSION or type(meta["round"]) is not int or meta["round"] < 1
                or type(meta["learn_fields"]) is not bool
                or meta["totals"]["matches"] != meta["round"] * len(PAIRS)
                or meta["next_seed"] != FIRST_SEED + meta["totals"]["matches"]):
            raise ValueError("Inconsistent Phase 2 checkpoint")
        opt = {}
        if resume:
            for key, weights in m.params.items():
                for tag in ("step", "exp_avg", "exp_avg_sq"):
                    name = f"opt_{key}_{tag}"
                    a = arrays[name]
                    if (a.shape != (() if tag == "step" else weights.shape)
                            or a.dtype != np.float32 or not np.isfinite(a).all()
                            or (tag == "exp_avg_sq" and (a < 0).any())
                            or (tag == "step" and float(a) != meta["updates"])):
                        raise ValueError(f"Invalid optimizer state {name}")
                    opt[name] = a
    return m, meta, opt


def load_saved(out, *, resume=True):
    errors = []
    for name in ("policy.npz", "previous.npz"):
        try:
            result = _read(out/name, resume=resume)
        except (OSError, ValueError, TypeError, KeyError, EOFError, BadZipFile) as exc:
            errors.append(f"{name} ({exc})")
            continue
        if errors:
            print(f"Recovered the previous checkpoint. {errors[0]}")
        return (*result, bool(errors))
    raise ValueError("No valid Phase 2 checkpoint. " + " / ".join(errors))


def start(args):
    out = args.out
    if (out/"policy.npz").exists() or (out/"previous.npz").exists():
        m, state, moments, recovered = load_saved(out)
        if args.continue_trial and not state.get("pilot"):
            raise ValueError("A different run already exists. Choose a new --out folder for the pilot.")
        if args.init or (args.learn_fields is not None and args.learn_fields != state["learn_fields"]):
            raise ValueError("This run already has a saved policy and field mode. Use a new --out folder.")
        print(f"Resuming round {state['round']+1} at deal {state['next_seed']}.")
        return m, state, moments, recovered
    if any(p.name not in (".training.lock", "policy.npz.tmp") for p in out.iterdir()):
        raise ValueError("No snapshot in a nonempty folder. Preserve it and choose a fresh --out folder.")
    if args.continue_trial:
        m, state, opt = _read(PILOT, resume=True)
        state["pilot"] = True
        # Keep the trial read-only. Carry its best inference snapshot into the new run.
        if state["best"] and state["best"]["round"] == state["round"]:
            _replace(out/"best.npz", lambda f: np.savez(f, session=json.dumps(state), **m.arrays()))
        _replace(out/"policy.npz", lambda f: np.savez(f, session=json.dumps(state), **m.arrays(), **opt))
        print(f"Continuing from the bundled BO3 pilot after {state['totals']['finished']} matches.")
        return m, state, opt, False
    path = args.init or BASE
    m = Model(DeepPolicy.load(path))
    state = dict(version=VERSION, registration=registration_key(), round=0, totals={},
                 next_seed=FIRST_SEED, updates=0,
                 learn_fields=bool(args.learn_fields), initial_policy=path.name,
                 validation=None, best=None)
    print(f"Initializing from BO1 policy {path}. The two new outcome heads start at 50%.")
    return m, state, None, False


def save(out, state, learner, *, rotate):
    path = out/"policy.npz"
    if rotate and path.exists():
        _replace(out/"previous.npz", lambda f: f.write(path.read_bytes()))
    arrays = {**learner.model.arrays(), **learner.moments()}
    if any(not np.isfinite(v).all() for k,v in arrays.items() if k != "schema"):
        raise ArithmeticError("Refusing to write nonfinite parameters")
    _replace(path, lambda f: np.savez(f, session=json.dumps(state, allow_nan=False), **arrays))


def evaluate(pool, model, state, out):
    tests, c = pool.collect(model, CHECK_SEED + state["round"]*len(PAIRS), validate=True)
    state["validation"] = dict(round=state["round"], matches=c["finished"],
                               truncated=c["truncated"], **tests)
    brier = tests["match"]["brier"]
    print(f"Validation on {c['finished']} fresh matches | Brier scores (lower is better) "
          f"game {tests['game']['brier']:.4f} | match {brier:.4f}", flush=True)
    if not c["truncated"] and (not state["best"] or brier < state["best"]["match_brier"]):
        state["best"] = dict(round=state["round"], match_brier=brier)
        _replace(out/"best.npz", lambda f: np.savez(f, session=json.dumps(state), **model.arrays()))


def review(args, model, state):
    from .match_review import export
    root = args.out / ("comparison" if args.against else "review")
    other = Model.load(args.against) if args.against else None
    print("Generating new matches with frozen weights and verifying the decisions...", flush=True)
    with exclusive(root):
        result = export(root, model, REVIEW_SEED+state["round"]*5000, state["learn_fields"],
                        count=args.review_count, opponent=other, round_number=state["round"])
    print(f"{result['games']} games across {result['matches']} matches. Open {root/'review.html'}",
          flush=True)


def train(args):
    from .phase_train import Learner
    with exclusive(args.out), awake():
        m, state, opt, recovered = start(args)
        learner = Learner(m, args.device, opt)
        totals = Counter(state["totals"])
        first = state["round"]
        start_time = time.monotonic()
        saved_round, last_save = first, start_time
        print(f"Output: {args.out} | {args.workers} CPU workers | "
              f"battlefields: {'learned' if state['learn_fields'] else 'registered plan'}")
        print("Ctrl+C once saves at the round boundary. Run the same command to resume.", flush=True)

        def report(stage):
            row = dict(**state, stage=stage, saved_round=saved_round,
                       updated=datetime.now().isoformat(timespec="seconds"),
                       device=args.device, workers=args.workers)
            write_json(args.out/"status.json", row)
            with (args.out/"progress.jsonl").open("a", encoding="utf-8") as history:
                summary = {k: row[k] for k in ("round","updated","stage","device","updates","totals","loss")}
                if row["validation"] and row["validation"]["round"] == row["round"]:
                    summary["validation"] = row["validation"]
                print(json.dumps(summary, allow_nan=False), file=history)

        def checkpoint():
            nonlocal saved_round, last_save, recovered
            if state["round"] == saved_round:
                return
            save(args.out, state, learner, rotate=not recovered)
            recovered = False
            saved_round, last_save = state["round"], time.monotonic()

        with stop_signal() as stop, Simulator(args.workers, state["learn_fields"]) as pool:
            while True:
                parts, stats = pool.collect(m, state["next_seed"])
                step = learner.update(parts, state["next_seed"])
                del parts
                totals.update(stats)
                state["totals"] = dict(totals)
                state["round"] += 1
                state["next_seed"] += len(PAIRS)
                state["updates"] += step["updates"]
                state["loss"] = step["loss"]
                state["bce"] = step["bce"]
                n = state["round"]
                elapsed = time.monotonic()-start_time
                final = bool(args.rounds and n-first >= args.rounds or
                             args.hours and elapsed >= args.hours*3600)
                refresh = args.review_every and n % args.review_every == 0
                validate = args.eval_every and (n == 1 or n % args.eval_every == 0 or final)
                if n == 1 or stop[0] or final or validate or refresh or time.monotonic()-last_save >= SAVE_SECONDS:
                    checkpoint()
                report("training")
                print(f"{args.device.upper()} round {n} | {totals['finished']:,} complete matches | "
                      f"{totals['games']:,} games | {totals['swaps']:,} swaps | "
                      f"{totals['truncated']} excluded | prediction loss {step['bce']:.4f} | "
                      f"{(n-first)*30/max(.01,elapsed):.2f} matches/s", flush=True)
                if not stop[0] and validate:
                    evaluate(pool, m, state, args.out)
                    save(args.out, state, learner, rotate=False)
                    report("validated")
                if stop[0] or final:
                    checkpoint()
                    report("stopped" if stop[0] else "complete")
                    break
                if refresh:
                    try:
                        review(args, m, state)
                    except (RuntimeError, OSError) as exc:
                        print(f"Review export deferred: {exc}. Run review.cmd after training.")
                    if stop[0]:
                        report("stopped")
                        break
        if args.review_every and not stop[0]:
            review(args, m, state)
        print(f"Saved {args.out/'policy.npz'}. Run review.cmd to export from the latest save.")


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-gpu", action="store_true", help="test actual CUDA updates and exit")
    mode.add_argument("--review-only", action="store_true", help="export matches without training")
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument("--rounds", type=int, help="stop after this many additional 30-match rounds")
    duration.add_argument("--hours", type=float, help="optional time limit for this session")
    parser.add_argument("--out", type=Path, default=Path("runs/phase2"))
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--continue-trial", action="store_true", help="continue the shipped BO3 pilot")
    source.add_argument("--init", type=Path, help="import a BO1 checkpoint into a new run")
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--workers", type=int, default=worker_count())
    parser.add_argument("--learn-fields", action="store_true", default=None,
                        help="learn field choices using submitted preferences as priors")
    parser.add_argument("--eval-every", type=int, default=25, help="rounds per validation, 0 disables")
    parser.add_argument("--review-every", type=int, default=100, help="rounds per viewer refresh, 0 disables")
    parser.add_argument("--review-count", type=int, default=30)
    parser.add_argument("--against", type=Path, help="compare with a second Phase 2 model in review-only mode")
    args = parser.parse_args(argv)
    args.out = args.out.resolve()
    if args.continue_trial and args.learn_fields:
        parser.error("The bundled trial uses fixed fields. Use --learn-fields in a fresh run.")
    if args.hours is not None and (not np.isfinite(args.hours) or args.hours <= 0):
        parser.error("Expected a positive duration")
    if args.rounds is not None and args.rounds < 1:
        parser.error("Expected a positive number of rounds")
    if not 1 <= args.workers <= 30 or not 1 <= args.review_count <= 30:
        parser.error("Choose between 1 and 30 workers and review matches")
    if min(args.eval_every, args.review_every) < 0 or args.against and not args.review_only:
        parser.error("Invalid intervals or comparison mode")
    return args


def main(argv=None):
    args = parse(argv)
    if args.review_only:
        if not any((args.out/p).exists() for p in ("policy.npz", "previous.npz")):
            raise ValueError(f"No saved model in {args.out}. Run train.cmd and wait for the first round.")
        model, state, _, _ = load_saved(args.out, resume=False)
        review(args, model, state)
        return
    prepare(args.device if not args.check_gpu else "cuda")
    if args.check_gpu:
        check_gpu()
    else:
        train(args)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ArithmeticError, ImportError, KeyError, ValueError,
            subprocess.SubprocessError) as error:
        raise SystemExit(f"Phase 2 stopped: {error}") from error
    except KeyboardInterrupt:
        raise SystemExit("Interrupted. Resume from the last saved round.")

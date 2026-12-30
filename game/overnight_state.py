"""Round-boundary snapshots, loadable as ordinary LaneForge policies."""

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from io import BytesIO
import json
import os
from pathlib import Path
import time
from zipfile import BadZipFile

import numpy as np

from .benchmark import PAIRS
from .deep import Adam, DeepPolicy, FORMAT, SCHEMA
from .rewards import load_config

BASE = Path(__file__).resolve().parents[1] / "learning/economy/policy.npz"
HOLD_TRIAL = BASE.parents[1] / "hold-v2/policy.npz"
FIRST_DEAL = 100_000
VERSION = 1
RATE = .0002


@contextmanager
def exclusive(out):
    """Local OS lock, automatically released if the program exits or crashes."""
    out.mkdir(exist_ok=True, parents=True)
    with (out / ".training.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                if not lock.tell():
                    lock.write(b"0")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise RuntimeError(f"Cannot lock {out}. Is another training session running?") from e
        yield


def _replace(path, writer):
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("wb") as stream:
        writer(stream)
        stream.flush()
        os.fsync(stream.fileno())
    # A Windows virus scanner or a reader can hold a very short sharing lock.
    for delay in (0., .05, .1, .25, .5, 1.):
        if delay:
            time.sleep(delay)
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if os.name != "nt" or delay == 1.:
                raise


def write_json(path, obj):
    raw = (json.dumps(obj, indent=2, allow_nan=False) + "\n").encode()
    _replace(path, lambda f: f.write(raw))


@dataclass
class State:
    optimizer: Adam
    weights: dict
    rounds: int = 0
    totals: Counter = field(default_factory=Counter)
    validation: dict = field(default_factory=dict)
    best: dict = field(default_factory=dict)
    best_params: dict = field(default_factory=dict)
    recovered: bool = False

    @property
    def model(self):
        return self.optimizer.model

    @property
    def next_seed(self):
        return FIRST_DEAL + len(PAIRS) * self.rounds

    def describe(self):
        return dict(version=VERSION, reward_version=2, rounds=self.rounds, totals=dict(self.totals),
                    next_seed=self.next_seed, updates=self.optimizer.t, rate=self.optimizer.rate,
                    weights=self.weights, validation=self.validation, best=self.best)

    def measure(self, counts):
        self.validation = dict(round=self.rounds, games=counts["games"], wins=counts["wins"],
                               active=counts["active_games"], truncated=counts["truncated"],
                               plays=counts["card_plays"], moves=counts["committed_moves"])
        if not counts["truncated"] and (not self.best or counts["wins"] > self.best["wins"]):
            self.best = self.validation.copy()
            self.best_params = {k: v.copy() for k, v in self.model.params.items()}

    def save(self, out, *, rotate=True):
        options = self.describe()
        options["rng"] = self.optimizer.rng.bit_generator.state
        arrays = dict(self.model.params)
        for tag, group in (("m", self.optimizer.m), ("v", self.optimizer.v),
                           ("best", self.best_params)):
            arrays.update({f"{tag}_{k}": a for k, a in group.items()})
        if not all(np.isfinite(a).all() for a in arrays.values()):
            raise ArithmeticError("Refusing to replace checkpoint with nonfinite weights")
        # previous.npz is never the sole good file during an interrupted save.
        path = out / "policy.npz"
        if rotate and path.exists() and not self.recovered:
            _replace(out / "previous.npz", lambda f: f.write(path.read_bytes()))
        _replace(path, lambda f: np.savez(
            f, format=FORMAT, schema=SCHEMA, prior=self.model.prior, **arrays,
            overnight=json.dumps(options, allow_nan=False)))
        self.recovered = False
        if self.best and (self.best["round"] == self.rounds or not (out / "best.npz").exists()):
            self.export_best(out)

    def export_best(self, out):
        _replace(out / "best.npz", lambda f: np.savez_compressed(
            f, format=FORMAT, schema=SCHEMA, prior=self.model.prior, **self.best_params))


def _restore(path):
    # Read once, closing the Windows file handle even if the archive is truncated.
    snapshot = path.read_bytes()
    model = DeepPolicy.load(BytesIO(snapshot))
    with np.load(BytesIO(snapshot), allow_pickle=False) as data:
        meta = json.loads(data["overnight"].item())
        if not isinstance(meta, dict) or meta["version"] != VERSION or meta["rate"] != RATE:
            raise ValueError("Unsupported overnight training version")
        opt = Adam(model, RATE, FIRST_DEAL)
        opt.t = meta["updates"]
        opt.rng.bit_generator.state = meta["rng"]
        state = State(opt, load_config(meta["weights"]), meta["rounds"], Counter(meta["totals"]),
                      meta["validation"], meta["best"])
        if (not isinstance(state.best, dict) or not isinstance(state.validation, dict)
                or state.next_seed != meta["next_seed"] or state.totals["games"] != len(PAIRS) * state.rounds
                or state.rounds < 1 or opt.t < 1):
            raise ValueError("Inconsistent training counters")
        groups = [("m", opt.m), ("v", opt.v)]
        if state.best:
            groups.append(("best", state.best_params))
        for tag, group in groups:
            for name, p in model.params.items():
                x = data[f"{tag}_{name}"]
                if x.shape != p.shape or x.dtype != p.dtype or not np.isfinite(x).all():
                    raise ValueError(f"Invalid {tag} array {name}")
                group[name] = x
    return state


def start(out, config=None, *, continue_trial=False):
    current, previous = out / "policy.npz", out / "previous.npz"
    if not current.exists() and not previous.exists():
        if any(f.name not in {".training.lock", "rewards.json", "status.json", "policy.npz.tmp"}
               for f in out.iterdir()):
            raise ValueError(f"No checkpoint in nonempty folder {out}. Use a new --out folder.")
        if continue_trial:
            return _restore(HOLD_TRIAL)
        defaults = out / "rewards.json"
        if config is None and defaults.exists():
            config = defaults
        weights = {key: float(value) for key, value in load_config(config).items()}
        return State(Adam(DeepPolicy.load(BASE), RATE, FIRST_DEAL), weights)
    errors = []
    for path in (current, previous):
        try:
            state = _restore(path)
        except (ValueError, OSError, TypeError, KeyError, EOFError, BadZipFile) as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        if config is not None and load_config(config) != state.weights:
            raise ValueError("Reward weights differ from this run. Use --out with a new folder.")
        if path == previous:
            print(f"Could not load {current.name}. Recovered round {state.rounds} from {path.name}.")
            state.recovered = True
        if state.best:
            state.export_best(out)
        return state
    raise ValueError("Checkpoint recovery failed. Original files preserved. " + " / ".join(errors))

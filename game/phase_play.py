"""Self-play trajectories. Train on complete matches and validate on separate deals."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from random import Random
import signal

import numpy as np

from .benchmark import PAIRS
from .match import Match
from .phase_model import Model


def _sparse(array):
    indices = np.flatnonzero(array)
    return indices.astype(np.int32), array.ravel()[indices]


def rollout(decks, seed, model, learn_fields=False, *, record=False, validate=False,
            opponent=None, max_steps=3000, require_opener=None):
    env = Match(decks, learn_fields=learn_fields, debug=record, max_steps=max_steps)
    obs = env.reset(seed)
    policies = (model, opponent or model)
    # The opponent's hidden number of swap decisions must not advance the
    # player's sampling stream. Shuffle, setup and gameplay use distinct RNGs.
    streams = {(s, g, pre): Random(f"decisions/{seed}/{s}/{g}/{pre}")
               for s in (0, 1) for g in range(1, 4) for pre in (False, True)}
    stats = Counter(matches=1, truncated=0)
    samples = []
    trace = []
    while obs["actions"]:
        p = obs["player"]
        n = obs["number"]
        setup = obs["phase"] != "play"
        forced = len(obs["actions"]) == 1
        if not forced or record:
            d = policies[p].predict(obs)
            k = 0 if forced else int(streams[p, n, setup].choices(
                range(len(d.prior)), weights=d.probabilities.tolist())[0])
            if record:
                trace.append(dict(phase=obs["phase"], player=p, index=k, action=obs["actions"][k],
                                  evaluation=d.win.astype(float).tolist()))
            elif not forced:
                samples.append((p, n, d, k, setup, obs["score"]))
        else:
            k = 0
        action = obs["actions"][k]
        kind = action["kind"]
        stats["decisions"] += 1
        stats["plays"] += kind == "play"
        stats["moves"] += kind == "move"
        stats["swaps"] += kind == "board_in"
        stats["chose_second"] += kind == "second"
        obs, _, done, truncated, info = env.step(k)
        if record and n == 1 and setup and env.phase == "play" and require_opener is not None:
            if env.starter != require_opener:
                return None, stats  # stratify offline reviews only, before any mulligan
        if "game_winner" in info:
            stats["games"] += 1
        if truncated:
            stats["truncated"] += 1
            return None, stats
    assert done and len(env.history) in (2, 3)
    stats["sweeps"] = int(len(env.history) == 2)
    stats["finished"] = 1
    if record:
        return dict(players=list(decks), seed=seed, learn_fields=learn_fields, steps=trace,
                    score=env.wins, winner=env.winner), stats
    stats["choices"] = len(samples)
    if not samples:
        return None, stats
    # No bootstrap at a game boundary. The game head sees that game's
    # outcome. The match head AND actor target the eventual match result.
    targets = np.array([[env.history[g-1].winner == p, env.winner == p]
                        for p, g, *_ in samples], dtype=np.float32)
    predictions = np.stack([d.win for _, _, d, *_ in samples])
    if validate:
        return (targets, predictions,
                np.array([.5 + .25*(score[p]-score[1-p]) for p, _, _, _, _, score in samples]),
                np.array([pre for _, _, _, _, pre, _ in samples])), stats
    widths = np.array([len(d.prior) for _, _, d, *_ in samples])
    choices = np.array([k for _, _, _, k, *_ in samples])
    return (widths, choices, np.concatenate([d.prior for _, _, d, *_ in samples]),
            np.array([d.probabilities[k] for _, _, d, k, *_ in samples]),
            predictions, targets, _sparse(np.stack([d.state for _, _, d, *_ in samples])),
            _sparse(np.vstack([d.actions for _, _, d, *_ in samples]))), stats


def metrics(data):
    """Descriptive per-decision calibration, not independent win-rate trials."""
    target, pred, baseline, setup = (np.concatenate(v) for v in zip(*data, strict=True))
    result = dict(decisions=len(pred), pregame=int(setup.sum()))
    for i, name in enumerate(("game", "match")):
        y = target[:, i].astype(float)
        p = np.clip(pred[:, i].astype(float), 1.e-7, 1.-1.e-7)
        bins = []
        for j in range(10):
            use = (p*10).astype(int) == j
            if use.any():
                bins.append(dict(count=int(use.sum()), predicted=float(p[use].mean()),
                                 observed=float(y[use].mean())))
        ref = baseline if i else .5
        result[name] = dict(brier=float(np.mean((y-p)**2)),
                            reference_brier=float(np.mean((y-ref)**2)),
                            log_loss=-float(np.mean(y*np.log(p)+(1-y)*np.log1p(-p))),
                            calibration=bins)
    return result


def _init_worker():
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def _group(task):
    model, jobs, learn_fields, validate = task
    return [(i, *rollout(pair, seed, model, learn_fields, validate=validate))
            for i, pair, seed in jobs]


class Simulator:
    """CPU workers only import NumPy. One frozen policy per group of matches."""

    def __init__(self, workers, learn_fields):
        self.workers = workers
        self.learn_fields = learn_fields
        self.pool = None

    def __enter__(self):
        if self.workers > 1:
            self.pool = ProcessPoolExecutor(self.workers, mp_context=get_context("spawn"),
                                            initializer=_init_worker)
        return self

    def __exit__(self, *exc):
        if self.pool is not None:
            self.pool.shutdown(cancel_futures=True)

    def collect(self, model: Model, seed, *, validate=False):
        jobs = [(i, pair, seed+i) for i, pair in enumerate(PAIRS)]
        tasks = [(model, jobs[i::self.workers], self.learn_fields, validate)
                 for i in range(min(self.workers, len(jobs)))]
        groups = self.pool.map(_group, tasks) if self.pool else map(_group, tasks)
        rows, totals = [], Counter()
        for _, batch, counts in sorted(row for group in groups for row in group):
            totals.update(counts)
            if batch is not None:
                rows.append(batch)
        if not rows:
            raise RuntimeError("No complete matches. Check the simulator before continuing.")
        return (metrics(rows) if validate else rows), totals

"""CPU workers for a frozen PPO round and matched, seat-swapped evaluation."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import signal

import numpy as np

from .benchmark import PAIRS
from .compare import _trial
from .decks import DECK_ALIASES
from .deep import Sample
from .encoding import ACTION, DECKS, Menu
from .env import EconomyEnv, RiftboundEnv
from .learn import rollout
from .rewards import load_config


# The validated lists are immutable. Avoid reading deck files on every task.
_LISTS = dict(zip(DECK_ALIASES, DECKS, strict=True))


def _init_worker():
    # The parent owns interruption, checkpointing and pool shutdown.
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def _pack(samples):
    """Collapse thousands of small array objects and sparse legal-action rows.

    Send only nonzero features, preserving their original precision. Menu widths
    vary by decision. The actor's private observations stay in the simulator.
    """
    if not samples:
        return None
    actions = np.vstack([x.menu.actions for x in samples])
    indices = np.flatnonzero(actions)
    return (np.stack([x.menu.state for x in samples]),
            np.concatenate([x.menu.prior for x in samples]),
            indices, actions.ravel()[indices],
            [(len(x.menu.prior), x.choice, x.probability, x.value, x.advantage, x.target)
             for x in samples])


def _unpack(data):
    if data is None:
        return
    states, priors, indices, values, choices = data
    actions = np.zeros((len(priors), ACTION), dtype=values.dtype)
    actions.ravel()[indices] = values
    start = 0
    for state, (size, *fields) in zip(states, choices, strict=True):
        stop = start + size
        yield Sample(Menu(state, actions[start:stop], priors[start:stop]), *fields)
        start = stop


def _play(task):
    decks, seed, model, weights = task
    return rollout(EconomyEnv(decks, config=weights), model, seed)


def _play_packed(task):
    samples, stats = _play(task)
    return _pack(samples), stats


def _evaluate(task):
    decks, seed, model, opponent = task
    env = RiftboundEnv(decks)
    result = _trial(env, (model, opponent), seed, 0)
    result.update(_trial(env, (opponent, model), seed, 1))
    return result


def _schedule(first_seed, model, other):
    for offset, (a, b) in enumerate(PAIRS):
        yield (_LISTS[a], _LISTS[b]), first_seed + offset, model, other


class SelfPlayPool:
    """Reuse processes, never policies. Every request sends current CPU weights.

    Configure single-threaded BLAS before importing NumPy in the parent. The
    main entry point must be guarded by if __name__ == "__main__" for spawn.
    """

    def __init__(self, workers, weights):
        if type(workers) is not int or workers < 1:
            raise ValueError("workers must be a positive integer")
        self.workers = workers
        self.weights = load_config(weights)
        self._executor = None

    def __enter__(self):
        if self.workers > 1:
            if self._executor is not None:
                raise RuntimeError("Pool is already open")
            self._executor = ProcessPoolExecutor(
                max_workers=min(self.workers, len(PAIRS)), mp_context=get_context("spawn"),
                initializer=_init_worker)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=True)
            self._executor = None

    def _map(self, fn, tasks):
        if self.workers == 1:
            return map(fn, tasks)
        if self._executor is None:
            raise RuntimeError("Use SelfPlayPool as a context manager")
        # map yields in schedule order even when games complete out of order.
        return self._executor.map(fn, tasks)

    def collect(self, model, first_seed):
        """Run one full set of ordered matchups, excluding truncated samples."""
        samples, stats = [], Counter()
        serial = self.workers == 1
        tasks = _schedule(first_seed, model, self.weights)
        for game, summary in self._map(_play if serial else _play_packed, tasks):
            stats.update(summary)
            samples.extend(game if serial else _unpack(game))
        return samples, stats

    def evaluate(self, model, opponent, first_seed, rounds=1):
        """Play both seats on each fixed deal and return counts for model."""
        if type(rounds) is not int or rounds < 1:
            raise ValueError("rounds must be a positive integer")
        totals = Counter()
        for r in range(rounds):
            tasks = _schedule(first_seed + r * len(PAIRS), model, opponent)
            for counts in self._map(_evaluate, tasks):
                totals.update(counts)
        return totals

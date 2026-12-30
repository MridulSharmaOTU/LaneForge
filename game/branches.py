"""Offline review of win frequencies after alternative legal moves on one deal."""

import argparse
from copy import deepcopy
import json
from math import sqrt
import os
from pathlib import Path
from random import Random

if __name__ == "__main__":
    os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"

from .deep import DeepPolicy
from .env import RiftboundEnv
from .replay import replay


def _interval(wins, n):
    """Wilson interval for policy sampling uncertainty conditional on the deal."""
    z = 1.96
    rate = wins / n
    center = rate + z * z / (2 * n)
    margin = z * sqrt((rate * (1 - rate) + z * z / (4 * n)) / n)
    return [max(0., (center - margin) / (1 + z*z/n)),
            min(1., (center + margin) / (1 + z*z/n))]


def _position(trace, decision):
    with Path(trace).open(encoding="utf-8") as f:
        replay(f)
        f.seek(0)
        header, *steps, outcome = map(json.loads, f)
    if not 1 <= decision <= len(steps):
        raise ValueError(f"Decision must be between 1 and {len(steps)}")
    env = RiftboundEnv(tuple(header["decks"]), max_steps=header["max_steps"])
    obs = env.reset(header["seed"])
    for row in steps[:decision - 1]:
        obs = env.step(row["index"])[0]
    return env, obs, steps[decision - 1]["index"], header, outcome


def _continue(env, choice, model, seed):
    # The branch retains the actual unseen hands, deck order and shuffle RNG.
    # Sampling streams vary across repetitions and are paired across alternatives.
    rng = (Random(f"branch/{seed}/0"), Random(f"branch/{seed}/1"))
    while True:
        obs, _, ended, cut, info = env.step(choice)
        if ended or cut:
            return info["winner"], cut
        choice = model.choose(obs, rng[obs["player"]])


def analyze(trace, decision, model, *, samples=100, seed=50000, indices=None):
    """Analyze a frozen policy. These results never go into training or live decisions."""
    if samples < 1:
        raise ValueError("samples must be positive")
    env, obs, recorded, header, actual = _position(trace, decision)
    actor = obs["player"]
    p = model.probabilities(obs)
    if indices is None:
        indices = range(len(p))
    if not indices or any(i < 0 or i >= len(p) for i in indices):
        raise ValueError("Expected legal zero-based action indices")
    options = []
    for i in dict.fromkeys(indices):
        wins = truncated = 0
        for run in range(samples):
            winner, cut = _continue(deepcopy(env), i, model, seed + run)
            wins += winner == actor
            truncated += cut
        complete = samples - truncated
        options.append(dict(index=i, action=obs["actions"][i], policy_probability=p[i],
                            wins=wins, completed=complete, truncated=truncated,
                            win_rate=wins / complete if complete else None,
                            ci95=_interval(wins, complete) if complete else None))
    return dict(decks=header["decks"], deal=header["seed"], decision=decision, turn=obs["turn"],
                player=actor, recorded=recorded, recorded_winner=actual["winner"],
                conditional_on="Fixed deal and hidden zones. Only continuation policy samples vary.",
                seed=seed, samples_per_action=samples, options=options)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--decision", type=int, required=True, help="one-based viewer decision")
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--seed", type=int, default=50000)
    parser.add_argument("--indices", nargs="+", type=int, help="zero-based menu indices, default all")
    args = parser.parse_args()
    try:
        report = analyze(args.trace, args.decision, DeepPolicy.load(args.model),
                         samples=args.samples, seed=args.seed, indices=args.indices)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

"""Reproduce the three matchups, with one shared model and a matched passive control."""

import argparse
import json
from pathlib import Path

from .activity import audit
from .env import RiftboundEnv
from .train import run_games


PAIRS = (("darius", "kaisa"), ("leesin", "kaisa"), ("leesin", "darius"))


def train_pairs(*, games: int, seed: int, learning_rate: float = 0.05):
    """Alternate matchups every episode, assigning a unique seed to each game."""
    if games < 1:
        raise ValueError("games per matchup must be positive")
    envs = [RiftboundEnv(decks=pair, debug=True) for pair in PAIRS]
    totals = [dict(decks=pair, games=0, wins=[0, 0], decisions=0, draws=0,
                   terminated=0, truncated=0) for pair in PAIRS]
    policy = None
    for offset in range(len(envs) * games):
        i = offset % len(envs)
        policy, result = run_games(envs[i], games=1, seed=seed + offset,
                                   policy=policy, learning_rate=learning_rate)
        for k in ("games", "decisions", "draws", "terminated", "truncated"):
            totals[i][k] += result[k]
        for seat in (0, 1):
            totals[i]["wins"][seat] += result["wins"][seat]
    return policy, dict(first_seed=seed, games=games * len(envs), learning_rate=learning_rate,
                        matchups=totals)


def write_report(path: Path, result: dict) -> None:
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/benchmark"))
    parser.add_argument("--train", type=int, default=300, help="training games per matchup")
    parser.add_argument("--test", type=int, default=250, help="evaluation games per matchup per cohort")
    args = parser.parse_args()
    if min(args.train, args.test) < 1:
        parser.error("--train and --test must be positive")
    args.out.mkdir(exist_ok=True, parents=True)
    policy, stats = train_pairs(games=args.train, seed=1)
    policy.save(args.out / "policy.json")
    write_report(args.out / "train.json", stats)
    print(json.dumps(stats), flush=True)
    start = max(1001, stats["games"] + 1)
    for i, pair in enumerate(PAIRS):
        env = RiftboundEnv(pair, debug=True)
        result = audit(env, policy, games=args.test, seed=start + i * args.test)
        result["decks"] = pair
        write_report(args.out / f"activity-{'-'.join(pair)}.json", result)
        print(*pair, result["policy"]["games"], flush=True)


if __name__ == "__main__":
    main()

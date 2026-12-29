"""Train six independent policies and record both directions of every BO1 pairing."""

import argparse
from io import StringIO
from itertools import permutations
import json
from pathlib import Path

from .activity import audit
from .decks import DECK_ALIASES
from .env import FEATURE_NAMES, RiftboundEnv
from .policy import Policy
from .train import run_games


PAIRS = tuple(permutations(DECK_ALIASES, 2))
# Soft starting preferences only. Every legal action (including passing) remains
# available and all weights are trained from terminal, zero-sum results.
PRIOR = {
    "move": 0.7, "end": -0.65, "unit": 0.55, "printed_might": 0.5,
    "accelerate": 0.5, "from_hidden": 0.3, "attack_open_field": 0.8,
    "withdraw_last_unit": -1.4, "helps_friendly_or_hurts_enemy": 1.8,
    "hits_already_lethal": -2.5, "friendly_spell": -2.5, "enemy_spell": 0.8,
    "save": 1, "readies_friendly_rune": 2.0, "readies_enemy_rune": -2.0,
    "rune_exhausted": 0.5, "friendly_rune": 0.8, "decline": -0.5,
}


def train_pairs(*, games: int, seed: int, learning_rate: float = 0.05):
    """One episode per directed pair per round, alternating which deck starts."""
    if games < 1:
        raise ValueError("games per matchup must be positive")
    envs = [RiftboundEnv(decks=pair, debug=True) for pair in PAIRS]
    totals = [dict(decks=pair, games=0, wins=[0, 0], decisions=0, draws=0,
                   terminated=0, truncated=0) for pair in PAIRS]
    policies = {d: Policy([PRIOR.get(k, 0.) for k in FEATURE_NAMES]) for d in DECK_ALIASES}
    for offset in range(len(envs) * games):
        i = offset % len(envs)
        a, b = PAIRS[i]
        _, result = run_games(envs[i], games=1, seed=seed + offset, policy=policies[a],
                              opponent=policies[b], learning_rate=learning_rate)
        for k in ("games", "decisions", "draws", "terminated", "truncated"):
            totals[i][k] += result[k]
        for seat in (0, 1):
            totals[i]["wins"][seat] += result["wins"][seat]
    stats = dict(first_seed=seed, games=games * len(envs), learning_rate=learning_rate,
                 games_per_model=2 * (len(DECK_ALIASES) - 1) * games, initial_weights=PRIOR,
                 features=FEATURE_NAMES, matchups=totals)
    return policies, stats


def write_report(path: Path, result: dict) -> None:
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def record_pair(out: Path, pair, models, seed: int) -> dict:
    """First held-out game with ordinary play from both seats and at least one combat.

    Use disjoint seeds for retries, without filtering by winner. No edits to
    the actions, deck order or priority of the game that is selected.
    """
    env = RiftboundEnv(pair, debug=True)
    for attempt in range(100):
        game_seed = seed + attempt * len(PAIRS)
        trace = StringIO()
        print(json.dumps(dict(decks=pair, seed=game_seed, max_steps=env.max_steps)), file=trace)
        _, result = run_games(env, games=1, seed=game_seed, policy=models[0],
                              opponent=models[1], trace=trace)
        if result["truncated"]:
            continue
        rows = [json.loads(line) for line in trace.getvalue().splitlines()[1:-1]]
        plays = [sum(r["player"] == seat and r["action"]["kind"] == "play"
                     for r in rows) for seat in (0, 1)]
        moves = [sum(r["player"] == seat and r["action"]["kind"] == "move"
                     for r in rows) for seat in (0, 1)]
        if min(plays) < 2 or min(moves) < 1 or not any(
            r["action"]["kind"] == "assign" for r in rows
        ):
            continue
        filename = "-vs-".join(pair) + ".jsonl"
        (out / filename).write_text(trace.getvalue(), encoding="utf-8")
        return dict(decks=pair, battlefields=[f.name for f in env.game.fields],
                    seed=game_seed, attempts=attempt+1, file=filename, winner=env.game.winner,
                    scores=[p.points for p in env.game.players], turns=env.game.turn,
                    decisions=len(rows), plays=plays, moves=moves)
    raise RuntimeError(f"No complete, active example for {pair} after 100 games")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/benchmark"))
    parser.add_argument("--train", type=int, default=60, help="training games per ordered matchup")
    parser.add_argument("--test", type=int, default=10, help="held-out games per ordered matchup per cohort")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    if min(args.train, args.test) < 1:
        parser.error("--train and --test must be positive")
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    folder = out / "models"
    policies, stats = train_pairs(games=args.train, seed=args.seed)
    for name, policy in policies.items():
        policy.save(folder / f"{name}.json")
    write_report(out / "train.json", stats)
    print("Training games", stats["games"], flush=True)
    frozen = {name: Policy.load(folder / f"{name}.json") for name in policies}
    start = args.seed + stats["games"]
    replay_seed = start + len(PAIRS) * args.test
    (out / "replays").mkdir(exist_ok=True)
    manifest = [record_pair(out / "replays", pair, tuple(frozen[d] for d in pair),
                            replay_seed + i) for i, pair in enumerate(PAIRS)]
    write_report(out / "manifest.json", dict(replays=manifest))
    print("Recorded games", len(manifest), flush=True)
    evaluation = []
    for i, pair in enumerate(PAIRS):
        env = RiftboundEnv(pair, debug=True)
        result = audit(env, tuple(frozen[d] for d in pair),
                       games=args.test, seed=start + i * args.test)
        result["decks"] = pair
        evaluation.append(result)
        print(*pair, result["policy"]["games"], flush=True)
    write_report(out / "evaluation.json", dict(matchups=evaluation))


if __name__ == "__main__":
    main()

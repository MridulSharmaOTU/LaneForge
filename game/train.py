"""Seeded two-seat self-play with optional undiscounted REINFORCE updates."""

import argparse
from contextlib import nullcontext
import json
import math
from pathlib import Path
from random import Random
from typing import TextIO

from .policy import Policy


def run_games(
    env,
    *,
    games: int,
    seed: int,
    policy: Policy | None = None,
    opponent: Policy | None = None,
    learning_rate: float | None = None,
    trace: TextIO | None = None,
) -> tuple[Policy, dict]:
    """Run consecutive seeds. Omit learning_rate to freeze the policy.

    Unless an opponent is supplied both seats share weights. The trace includes private choices
    of both seats and is intended for offline review of the first game only.
    """
    if games < 1:
        raise ValueError("games must be positive")
    training = learning_rate is not None
    if training and (learning_rate <= 0 or not math.isfinite(learning_rate)):
        raise ValueError("learning_rate must be finite and positive")
    stats = dict(
        games=games, seed=seed, decisions=0, terminated=0,
        truncated=0, wins=[0, 0], draws=0,
    )
    for game in range(games):
        game_seed = seed + game
        obs = env.reset(seed=game_seed)
        rng = Random(f"policy/{game_seed}")  # Independent of the deck shuffle.
        if policy is None:
            policy = Policy.uniform(obs)
        models = (policy, opponent or policy)
        if training:
            eligibility = [[0.0] * len(policy.weights) for _ in range(2)]
            gradients = {m: [0.0] * len(m.weights) for m in models}
        while True:
            seat = obs["player"]
            index = models[seat].choose(obs, rng, eligibility=eligibility[seat] if training else None)
            stats["decisions"] += 1
            if trace is not None and game == 0:
                record = dict(
                    seed=game_seed, turn=obs["turn"], player=seat,
                    legal_count=len(obs["actions"]), index=index,
                    action=obs["actions"][index],
                )
                print(json.dumps(record), file=trace)
            obs, rewards, terminated, truncated, info = env.step(index)
            if training:
                # Apply each reward to all preceding decisions by that seat.
                # This is the same sum as weighting each action by its future
                # return. A single player may make many decisions in a row.
                for model, reward, history in zip(models, rewards, eligibility, strict=True):
                    if reward:
                        for j, value in enumerate(history):
                            gradients[model][j] += reward * value
            if terminated or truncated:
                break

        winner = info["winner"]
        if trace is not None and game == 0:
            result = dict(terminated=terminated, truncated=truncated, winner=winner)
            print(json.dumps(result), file=trace)
        if truncated:
            stats["truncated"] += 1
            continue  # A time limit is neither a draw nor a learning target.
        stats["terminated"] += 1
        if winner is None:
            stats["draws"] += 1
        else:
            stats["wins"][winner] += 1
        if training:
            for model, gradient in gradients.items():
                model.update(gradient, learning_rate)
    return policy, stats


def main():
    from .env import RiftboundEnv

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("train", "evaluate"))
    parser.add_argument("--decks", nargs=2, default=("annie", "kaisa"))
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--max-steps", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--debug", action="store_true",
                        help="check zone, resource and control invariants after every decision")
    parser.add_argument(
        "--checkpoint", type=Path, default=Path("policy.json"),
        help="train writes a fresh model here, evaluate loads it (default policy.json)",
    )
    parser.add_argument("--opponent-checkpoint", type=Path,
                        help="evaluation only, use a separate checkpoint for the second deck")
    parser.add_argument("--learning-rate", type=float, help="training only, default 0.05")
    parser.add_argument(
        "--trace", type=Path, help="write first game as JSONL, including private choices",
    )
    args = parser.parse_args()
    train = args.mode == "train"
    if train and args.opponent_checkpoint:
        parser.error("--opponent-checkpoint is for evaluation. Use game.benchmark to train six models")
    if not train and args.learning_rate is not None:
        parser.error("--learning-rate applies only to training")
    if args.trace and any(path and path.resolve() == args.trace.resolve()
                          for path in (args.checkpoint, args.opponent_checkpoint)):
        parser.error("use different paths for --checkpoint and --trace")
    rate = args.learning_rate if args.learning_rate is not None else 0.05
    if args.games < 1 or args.max_steps < 1:
        parser.error("--games and --max-steps must be positive")
    if rate <= 0 or not math.isfinite(rate):
        parser.error("--learning-rate must be finite and positive")
    env = RiftboundEnv(decks=tuple(args.decks), max_steps=args.max_steps, debug=args.debug)
    policy = None if train else Policy.load(args.checkpoint)
    opponent = Policy.load(args.opponent_checkpoint) if args.opponent_checkpoint else None
    if args.trace:
        args.trace.parent.mkdir(parents=True, exist_ok=True)
    with (args.trace.open("w", encoding="utf-8") if args.trace else nullcontext()) as trace:
        if trace is not None:
            config = dict(decks=args.decks, seed=args.seed, max_steps=args.max_steps)
            print(json.dumps(config), file=trace)
        policy, stats = run_games(
            env, games=args.games, seed=args.seed, policy=policy, opponent=opponent,
            learning_rate=rate if train else None, trace=trace,
        )
    if train:
        policy.save(args.checkpoint)
    print(json.dumps(stats))


if __name__ == "__main__":
    main()

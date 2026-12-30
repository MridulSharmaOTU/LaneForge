"""Learn from legal decisions via optional behavior cloning and self-play PPO."""

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
from random import Random

# Small, ragged matrices run faster with one BLAS worker.
if __name__ == "__main__":
    os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"

import numpy as np

from .benchmark import PAIRS, record_pair
from .deep import Adam, DeepPolicy, agreement, labeled
from .env import EconomyEnv
from .rewards import load_config, settled_rewards


def _write(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def assign_credit(histories, rewards, setup=None, fraction=0.):
    """Advance time only at that seat's real decisions. No forced-action gradients.

    Include automatic effects and the other seat's actions until the next choice.
    Return a blend of short GAE and Monte Carlo advantages. The critic predicts
    the entire remaining shaped return, without discounting the victory.
    """
    samples = []
    for seat, history in enumerate(histories):
        stop = len(rewards)
        future = following = gae = 0.
        for lag, (t, sample) in enumerate(reversed(history)):
            immediate = sum(r[seat] for r in rewards[t:stop])
            future += immediate
            gae = immediate + following - sample.value + .94 * gae
            # Restore a fraction of the *discounted-away* terminal signal at
            # the setup interval, then propagate to earlier choices. Leave
            # every later decision (including immediate victory) and the
            # critic's return target untouched. Equivalent to moving part of
            # the terminal reward only for traces that reach the setup.
            if setup and t <= setup[1] < stop:
                sign = 1 if setup[0] == seat else -1
                gae += sign * fraction * (1 - .94**lag)
            sample.target = future
            sample.advantage = .8 * gae + .2 * (future - sample.value)
            following, stop = sample.value, t
        samples.extend(sample for _, sample in history)
    return samples


def rollout(env, model, seed):
    obs = env.reset(seed)
    rng = Random(f"policy/{seed}")
    history = ([], [])
    stats = Counter(games=1)
    rewards = [(0., 0.)]
    while True:
        if len(obs["actions"]) > 1:
            sample = model.sample(obs, rng)
            history[obs["player"]].append((env.steps + 1, sample))
            index = sample.choice
        else:
            index = 0
        kind = obs["actions"][index]["kind"]
        stats["plays"] += kind == "play"
        stats["moves"] += kind == "move"
        obs, reward, done, truncated, info = env.step(index)
        rewards.append(reward)
        if done or truncated:
            break
    stats["steps"] = env.steps
    if truncated:
        stats["truncated"] = 1
        return [], stats
    stats["finished"] = 1
    stats["first_wins"] = int(info["winner"] == 0)
    stats["confirmed_setups"] = int(env.ledger.confirmed is not None)
    stats["double_threats"] = sum(p.double_threat for p in env.ledger.pending if p)
    stats["overcommitted_captures"] = len({seat for seat, _, _ in env.ledger.excess})
    if env.ledger.excess:
        # Apply the charge to the decisions that spent the resources. Leaving
        # it at victory would train later, unrelated choices to avoid the cost.
        # assign_credit already moves the setup portion of the terminal signal.
        rewards = settled_rewards(env.ledger, env.weights, move_setup=False)
    samples = assign_credit(history, rewards, env.ledger.confirmed, abs(env.stream.advanced))
    stats["choices"] = len(samples)
    for pair in env.ledger.entries:
        for counts in pair:
            for name, n in counts.items():
                stats["units_" + name] += n
    return samples, stats


def learn(model, *, rounds, seed, weights, rate=.001, epochs=3, debug=False, progress=None):
    envs = [EconomyEnv(pair, config=weights, debug=debug) for pair in PAIRS]
    optim = Adam(model, rate, seed)
    history = []
    total = Counter(truncated=0)
    for r in range(rounds):
        samples = []
        stats = Counter()
        for i, env in enumerate(envs):
            game, summary = rollout(env, model, seed + r * len(PAIRS) + i)
            samples.extend(game)
            stats.update(summary)
        total.update(stats)
        if not samples:
            raise ValueError("No completed games with decisions")
        advantages = np.array([s.advantage for s in samples])
        mean, scale = float(advantages.mean()), max(.01, float(advantages.std()))
        for s in samples:
            s.advantage = (s.advantage - mean) / scale
        mse = float(np.mean([(s.value - s.target)**2 for s in samples]))
        loss = optim.train(samples, epochs=epochs)
        history.append(dict(round=r+1, **stats, critic_mse=mse, loss=loss))
        if progress:
            progress(history[-1])
    return dict(first_seed=seed, last_seed=seed+len(PAIRS)*rounds-1,
                learning_rate=rate, epochs=epochs, weights=weights, totals=total,
                updates=optim.t, rounds=history)


def clone(model, path, *, seed, rate, epochs, include_synthetic=False):
    from .demonstrations import inspect_demonstrations, load_demonstrations

    provenance = inspect_demonstrations(path)
    samples = {split: labeled(model, load_demonstrations(
        path, split=split, include_synthetic=include_synthetic))
        for split in ("train", "validation")}
    if not samples["train"]:
        raise ValueError("No eligible train labels. Synthetic examples require --include-synthetic.")
    before = {k: agreement(model, v) for k, v in samples.items()}
    Adam(model, rate, seed).train(samples["train"], epochs=epochs, imitate=True, batch_size=64)
    return samples, dict(provenance=provenance, include_synthetic=include_synthetic,
                         epochs=epochs, before=before,
                         after={k: agreement(model, v) for k, v in samples.items()})


def record(model, out, seed):
    folder = out / "replays"
    folder.mkdir(exist_ok=True)
    games = [record_pair(folder, pair, (model, model), seed+i) for i, pair in enumerate(PAIRS)]
    _write(out / "manifest.json", dict(replays=games))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10, help="30 BO1 games per round")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--rate", type=float, default=.001)
    parser.add_argument("--seed", type=int, default=10000)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--out", type=Path, default=Path("runs/deep"))
    parser.add_argument("--init", type=Path, help="Start with the weights of a saved .npz policy")
    parser.add_argument("--expert", type=Path, help="Validated pro demonstrations in JSONL")
    parser.add_argument("--include-synthetic", action="store_true", help="Allow synthetic fixtures")
    parser.add_argument("--clone-epochs", type=int, default=12)
    parser.add_argument("--replay-seed", type=int, help="Save 30 new verified examples after training")
    parser.add_argument("--debug", action="store_true", help="Check invariants after every step")
    args = parser.parse_args(argv)
    if (args.seed < 0 or args.rounds < 0 or args.epochs < 1 or args.clone_epochs < 1
            or not math.isfinite(args.rate) or args.rate <= 0):
        parser.error("Expected nonnegative seed and rounds, positive epochs and learning rate")
    if not args.expert and (args.include_synthetic or (not args.rounds and not args.init)):
        parser.error("Provide --expert, --init or positive --rounds. --include-synthetic requires --expert.")
    if args.replay_seed is not None and args.replay_seed < args.seed + args.rounds * len(PAIRS):
        parser.error("Choose a replay seed after training")
    out = args.out
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        parser.error("Choose an empty or new output directory to preserve previous experiments")
    try:
        weights = load_config(args.config)
        model = DeepPolicy.load(args.init) if args.init else DeepPolicy(args.seed)
        samples, imitation = {}, None
        if args.expert:
            samples, imitation = clone(model, args.expert, seed=args.seed, rate=args.rate,
                                       epochs=args.clone_epochs, include_synthetic=args.include_synthetic)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    out.mkdir(parents=True, exist_ok=True)
    _write(out / "rewards.json", weights)

    def progress(row):
        print("Round", row["round"], "choices", row["choices"], "critic MSE",
              round(row["critic_mse"], 4), flush=True)

    result = learn(model, rounds=args.rounds, seed=args.seed, weights=weights, rate=args.rate,
                   epochs=args.epochs, debug=args.debug, progress=progress)
    model.save(out / "policy.npz")
    frozen = DeepPolicy.load(out / "policy.npz")
    if imitation:
        imitation["after_rl"] = {k: agreement(frozen, v) for k, v in samples.items()}
    result.update(imitation=imitation, initial_checkpoint=str(args.init) if args.init else None)
    _write(out / "train.json", result)
    from .decisions import evaluate_positions
    _write(out / "positions.json", evaluate_positions(frozen))
    if args.replay_seed is not None:
        record(frozen, out, args.replay_seed)
    print("Saved", out, flush=True)


if __name__ == "__main__":
    main()

"""Evaluate frozen policies in both seats of every ordered BO1 deal."""

import argparse
from collections import Counter
import json
from math import sqrt
import os
from pathlib import Path
from random import Random
from statistics import stdev

# Configure BLAS before NumPy is loaded by the CLI. Library callers keep
# their own process settings.
if __name__ == "__main__":
    for variable in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ[variable] = "1"

from .activity import _episode
from .benchmark import PAIRS
from .decks import DECK_ALIASES
from .deep import DeepPolicy
from .encoding import MODELS
from .env import RiftboundEnv
from .policy import Policy


def _opponents(against):
    if against == "legacy":
        return {deck: Policy.load(MODELS / f"{deck}.json") for deck in DECK_ALIASES}
    opponent = DeepPolicy() if against == "initial" else DeepPolicy.load(against)
    return dict.fromkeys(DECK_ALIASES, opponent)


def _trial(env, policies, seed, seat):
    # Reset sampling for both seats on the exchanged run. RNG consumption in
    # one seat must never advance the other seat's stream or the deal RNG.
    rngs = tuple(Random(f"compare/{seed}/{s}") for s in (0, 1))
    seats, outcome, decisions = _episode(env, policies, seed, rngs=rngs)
    own, other = seats[seat], seats[1 - seat]
    burn = outcome == "burn_out_win"
    return Counter(
        games=1, wins=own["win"], losses=other["win"], draws=outcome == "draw",
        truncated=outcome == "truncated", decisions=decisions,
        burn_out_games=bool(own["burn_outs"] or other["burn_outs"]),
        burn_out_wins=burn and own["win"], burn_out_losses=burn and other["win"],
        burn_outs=own["burn_outs"], active_games=not own["inactive"],
        card_plays=own["card_plays"], committed_moves=own["committed_moves"],
        units_moved=own["units_moved"], opportunities=own["opportunities"],
        # showdown_priority is a subset of priority.
        acted=sum(own[w, "acted"] for w in ("main", "focus", "priority")),
        no_play_despite_offer=not own["card_plays"] and own["play_offered"] > 0,
        no_move_despite_offer=not own["committed_moves"] and own["move_offered"] > 0,
    )


def _summary(counts):
    return dict(counts, win_rate=counts["wins"] / counts["games"],
                activity_rate=(counts["acted"] / counts["opportunities"]
                               if counts["opportunities"] else None))


def compare(model, against, *, seed=30000, rounds=5):
    """Each deck stays in its seat while the two policies exchange seats.

    The win rate is wins per scheduled game, including draws and truncations.
    The confidence interval treats each pair of trials as one observation.
    """
    if type(rounds) is not int or rounds < 1:
        raise ValueError("Rounds must be positive")
    challenger = DeepPolicy.load(model)
    opponents = _opponents(against)
    total = Counter()
    by_deck = {deck: Counter() for deck in DECK_ALIASES}
    by_seat = {str(s): Counter() for s in (0, 1)}
    fractions = []
    envs = [RiftboundEnv(pair) for pair in PAIRS]
    for _ in range(rounds):
        for pair, env in zip(PAIRS, envs, strict=True):
            deal = seed + len(fractions)
            wins = 0
            for seat in (0, 1):
                policies = tuple(challenger if s == seat else opponents[deck]
                                 for s, deck in enumerate(pair))
                counts = _trial(env, policies, deal, seat)
                total.update(counts)
                by_deck[pair[seat]].update(counts)
                by_seat[str(seat)].update(counts)
                wins += counts["wins"]
            fractions.append(wins / 2)

    summary = _summary(total)
    rate = summary["win_rate"]
    margin = 1.96 * stdev(fractions) / sqrt(len(fractions))
    return dict(model=str(model), against=str(against), seed=seed, rounds=rounds,
                deals=len(fractions), **summary,
                ci95=[max(0., rate - margin), min(1., rate + margin)],
                ci_method="Normal approximation across paired deal win fractions",
                by_deck={k: _summary(v) for k, v in by_deck.items()},
                by_seat={k: _summary(v) for k, v in by_seat.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--against", default="initial", help="legacy, initial or a .npz checkpoint")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=30000)
    parser.add_argument("--rounds", type=int, default=5, help="deals per ordered deck pair")
    args = parser.parse_args(argv)
    try:
        out = args.out
        if out.suffix.lower() != ".json" or out.resolve() in {
            args.model.resolve(), Path(args.against).resolve(),
            *((MODELS / f"{deck}.json").resolve() for deck in DECK_ALIASES),
        }:
            parser.error("Choose a separate .json output file")
        result = compare(args.model, args.against, seed=args.seed, rounds=args.rounds)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    low, high = result["ci95"]
    print(f'{result["wins"]}/{result["games"]} wins ({result["win_rate"]:.1%}), '
          f'paired 95% CI [{low:.1%}, {high:.1%}], {result["truncated"]} truncated')


if __name__ == "__main__":
    main()

"""Measure voluntary play against a matched control that declines every optional play.

Card plays are accepted declarations, including spells that might later be
countered. Unit entries, token entries, moves and scores use engine events.
An opportunity counts a decision once, regardless of the number of targets.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random
from statistics import median

from .card_catalog import CardType
from .decks import CARDS
from .env import RiftboundEnv
from .policy import Policy


# Resource generation alone and mandatory choices do not establish active play.
ACTIVE = {"aim", "play", "move", "activate", "hide"}
GROUP = {"move", "join", "commit"}
METRICS = (
    "card_plays", "units_entered", "tokens_entered", "abilities_activated",
    "cards_hidden", "committed_moves", "units_moved", "combats_initiated",
    "noncombat_showdowns_initiated", "combats_won", "holds", "conquers",
    "battlefield_points", "bonus_points", "burn_outs", "burn_out_points_received", "final_points",
)
WINDOWS = ("main", "focus", "priority", "showdown_priority")


def _decline(obs):
    """Keep all cards, end the main phase, pass when allowed, obey forced choices."""
    for i, action in enumerate(obs["actions"]):
        if action["kind"] in ("end", "pass"):
            return i
        if action["kind"] == "mulligan" and not action["cards"]:
            return i
    return 0  # A required choice, such as ordering simultaneous triggers.


def _decision(counts, obs, index):
    """Record available alternatives before consuming an accepted decision."""
    menu = obs["actions"]
    choice = menu[index]["kind"]
    offered = {a["kind"] for a in menu}
    counts["card_plays"] += choice == "play"
    if "end" in offered:
        windows = ("main",)
    elif "pass" not in offered:
        return  # Do not count mulligans, assignments, or ordering triggers.
    elif not obs["state"]["chain"]:
        windows = ("focus",)
    elif (fight := obs["state"]["showdown"]) is not None and fight.get("stage") == "open":
        windows = ("priority", "showdown_priority")
    else:
        windows = ("priority",)

    if ACTIVE & offered:
        counts["opportunities"] += 1
        counts["move_offered"] += "move" in offered
        counts["play_offered"] += bool({"play", "aim"} & offered)
    for window in windows:
        if ACTIVE & offered:
            counts[window, "opportunities"] += 1
        if choice in ACTIVE:
            counts[window, "acted"] += 1
        elif choice in ("end", "pass"):
            reason = "optional_passes" if len(menu) > 1 else "forced_passes"
            counts[window, reason] += 1
        elif choice == "add":
            counts[window, "resource_actions"] += 1

    counts["abilities_activated"] += choice == "activate"
    counts["cards_hidden"] += choice == "hide"


def _events(seats, events, standard_move):
    for event in events:
        kind = event["kind"]
        if kind == "move" and standard_move:
            m = seats[event["player"]]
            m["committed_moves"] += 1
            m["units_moved"] += len(event["units"])
        elif kind == "enter" and event["category"] == "Unit":
            key = "tokens_entered" if event["token"] else "units_entered"
            seats[event["player"]][key] += 1
        elif kind == "showdown":
            key = "combats_initiated" if event["combat"] else "noncombat_showdowns_initiated"
            seats[event["player"]][key] += 1
        elif kind == "promote":
            # The same showdown became combat. Avoid counting it twice.
            m = seats[event["player"]]
            m["noncombat_showdowns_initiated"] -= 1
            m["combats_initiated"] += 1
        elif kind == "combat_result" and event["player"] is not None:
            seats[event["player"]]["combats_won"] += 1
        elif kind == "score":
            m = seats[event["player"]]
            m[event["method"] + "s"] += 1
            m["battlefield_points"] += event["points"]
        elif kind == "bonus_point":
            seats[event["player"]]["bonus_points"] += event["points"]
        elif kind == "burn_out":
            # An empty trash can compress several compulsory Burn Outs.
            points = event.get("points", 1)
            seats[event["player"]]["burn_outs"] += points
            seats[1 - event["player"]]["burn_out_points_received"] += points


def _verify(obs, action, after, events):
    """Check activity evidence independently against the public board."""
    before = {u["id"]: u for u in obs["state"]["units"]}
    board = {u["id"]: u for u in after["state"]["units"]}
    entered = Counter(
        (e["uid"], e["player"], e["card"], e["token"]) for e in events
        if e["kind"] == "enter" and e["category"] == "Unit"
    )
    visible = Counter(
        (uid, board[uid]["owner"], board[uid]["name"], board[uid]["token"])
        for uid in board.keys() - before.keys()
    )
    if entered != visible:
        raise AssertionError(f"Reported entries {entered} differ from unit changes {visible}")
    if action["kind"] == "play" and CARDS[action["card"]].type == CardType.UNIT:
        if not any(owner == obs["player"] and name == action["card"] and not token
                   for _, owner, name, token in visible):
            raise AssertionError("Accepted unit play did not put that card on the board")

    if action["kind"] not in GROUP:
        return
    moves = [e for e in events if e["kind"] == "move"]
    if after["state"]["moving"]:
        if moves or board != before:
            raise AssertionError("Group moved before commitment")
        return
    group = tuple(obs["state"]["moving"])
    if action["kind"] != "commit":
        group += (action["target"],)
    if (len(moves) != 1 or tuple(moves[0]["units"]) != group
            or moves[0]["player"] != obs["player"]
            or moves[0]["destination"] != action["destination"]):
        raise AssertionError("Committed move does not match declared group")
    for uid in group:
        # Losing an aura may kill a moving unit during the following cleanup.
        if not before[uid]["ready"] or before[uid]["owner"] != obs["player"]:
            raise AssertionError("Mover was not a ready friendly unit")
        if uid in board and (board[uid]["ready"] or board[uid]["location"] != action["destination"]):
            raise AssertionError("Moving unit did not exhaust at the chosen destination")


def _episode(env, policy, seed, *, rngs=None):
    obs = env.reset(seed=seed)
    if rngs is None:
        # Default audits share the same sampling stream as game.train.
        rngs = (Random(f"policy/{seed}"),) * 2
    seats = (Counter(), Counter())
    scored = set()
    while True:
        model = policy[obs["player"]] if isinstance(policy, tuple) else policy
        index = _decline(obs) if model is None else model.choose(obs, rngs[obs["player"]])
        after, _, terminated, truncated, info = env.step(index)
        action = obs["actions"][index]
        if env.debug:
            _verify(obs, action, after, info["events"])
            for event in info["events"]:
                if event["kind"] == "score":
                    key = event["turn"], event["player"], event["field"]
                    if key in scored:
                        raise AssertionError(f"Seed {seed}: duplicate score for {key}")
                    scored.add(key)
        _decision(seats[obs["player"]], obs, index)
        _events(seats, info["events"], action["kind"] in GROUP)
        if terminated or truncated:
            break
        obs = after

    winner = info["winner"]
    for i, counts in enumerate(seats):
        counts["final_points"] = info["points"][i]
        recorded = counts["battlefield_points"] + counts["bonus_points"] + counts["burn_out_points_received"]
        if env.debug and recorded != info["points"][i]:
            raise AssertionError(f"Seed {seed}, seat {i}: scoring events diverged from public score")
        counts["win"] = i == winner
        counts["inactive"] = not any(counts[k] for k in (
            "card_plays", "abilities_activated", "cards_hidden", "committed_moves",
        ))
        counts["inactive_loss"] = counts["inactive"] and winner == 1 - i
    if truncated:
        outcome = "truncated"
    elif winner is None:
        outcome = "draw"
    elif any(e["kind"] == "burn_out" and e["player"] != winner for e in info["events"]):
        # An earlier Burn Out need not have been the cause of the win.
        outcome = "burn_out_win"
    elif any(e["kind"] == "score" and e["player"] == winner and e["points"]
             for e in info["events"]):
        outcome = "battlefield_win"
    else:
        outcome = "other_win"
    return seats, outcome, info["steps"]


def _distribution(values):
    total = sum(values)
    return {"total": total, "min": min(values), "median": median(values),
            "max": max(values), "mean": round(total / len(values), 3)}


def _seat_summary(games):
    windows = {}
    for name in WINDOWS:
        windows[name] = {k: sum(g[name, k] for g in games)
                         for k in ("opportunities", "acted", "optional_passes",
                                   "forced_passes", "resource_actions")}
    return {
        "wins": sum(g["win"] for g in games),
        "inactive_with_options": sum(g["inactive"] and g["opportunities"] > 0 for g in games),
        "inactive_without_options": sum(g["inactive"] and not g["opportunities"] for g in games),
        "inactive_losses_with_options": sum(g["inactive_loss"] and g["opportunities"] > 0
                                             for g in games),
        "inactive_losses_without_options": sum(g["inactive_loss"] and not g["opportunities"]
                                                for g in games),
        "no_play_despite_offer": sum(not g["card_plays"] and g["play_offered"] > 0 for g in games),
        "no_move_despite_offer": sum(not g["committed_moves"] and g["move_offered"] > 0
                                      for g in games),
        "windows": windows,
        "per_game": {k: _distribution([g[k] for g in games]) for k in METRICS},
    }


def _cohort(env, policy, games, seed):
    episodes = []
    results = Counter()
    for n in range(seed, seed + games):
        seats, outcome, decisions = _episode(env, policy, n)
        episodes.append(seats)
        results[outcome] += 1
        results["decisions"] += decisions
        results["both_active"] += all(not s["inactive"] for s in seats)
        results["both_inactive"] += all(s["inactive"] for s in seats)
        results["both_played_units_and_moved"] += all(
            s["units_entered"] and s["committed_moves"] for s in seats
        )
        results["with_combat"] += any(s["combats_initiated"] for s in seats)
        results["with_burn_out"] += any(s["burn_outs"] for s in seats)
    return {
        "decisions": results["decisions"],
        "games": {k: results[k] for k in (
            "both_active", "both_inactive", "both_played_units_and_moved", "with_combat",
            "with_burn_out",
            "battlefield_win", "burn_out_win", "other_win", "draw", "truncated",
        )},
        "seats": [_seat_summary([seats[i] for seats in episodes]) for i in (0, 1)],
    }


def audit(env: RiftboundEnv, policy: Policy | tuple[Policy, Policy], *, games: int, seed: int) -> dict:
    """Evaluate both seats without training or changing the legal menus.

    'focus' counts open-showdown choices and 'priority' counts chain choices.
    'showdown_priority' is the subset of chain choices during showdowns.
    'main' treats voluntarily ending the turn as passing. The activity test
    excludes mandatory actions, floating resources and uncommitted moves.
    """
    if games < 1:
        raise ValueError("games must be positive")
    return {
        "games_per_cohort": games, "first_seed": seed,
        "policy": _cohort(env, policy, games, seed),
        "all_pass": _cohort(env, None, games, seed),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, help="override both seats with this shared model")
    parser.add_argument("--decks", nargs=2, default=("annie", "kaisa"))
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--seed", type=int, default=1000)
    parser.add_argument("--max-steps", type=int, default=3000)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    try:
        env = RiftboundEnv(decks=tuple(args.decks), max_steps=args.max_steps, debug=args.debug)
        model = (Policy.load(args.checkpoint) if args.checkpoint else
                 tuple(Policy.load(Path("examples/models") / f"{deck}.json") for deck in args.decks))
        result = audit(env, model, games=args.games, seed=args.seed)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    result.update(decks=args.decks, checkpoint=str(args.checkpoint) if args.checkpoint else "per deck", max_steps=args.max_steps)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

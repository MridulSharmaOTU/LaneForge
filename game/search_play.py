"""Play and review BO3 matches with independent search, deal and policy streams."""

from collections import Counter
import json
from random import Random

from .ismcts import search
from .match import Match
from .search_board import condition
from .search_world import Observers, Position


def _decision_rng(salt, stable, number, counter):
    # The counter counts only this player's own branching decisions this game.
    return f"planner/{salt}/{stable}/{number}/{counter}"


def play(model, decks, *, deal, salt, budget, learn_fields=False, seats=(0, 1), opener=None,
         progress=False):
    """Use the frozen setup policy. Search all non-forced gameplay choices, including mulligans."""
    env = Match(decks, learn_fields=learn_fields, debug=True)
    obs = env.reset(deal)
    records = []
    watchers = Observers()
    board_cache = {}
    stats = Counter()
    decisions = Counter()
    streams = {(p, n, setup): Random(f"policy/{salt}/{p}/{n}/{setup}")
               for n in (1, 2, 3) for p in (0, 1) for setup in (True, False)}
    while obs["actions"]:
        p, n, phase = obs["player"], obs["number"], obs["phase"]
        setup = phase != "play"
        policy = model.predict(obs)
        row = dict(player=p, phase=phase, evaluation=policy.win.astype(float).tolist())
        if len(obs["actions"]) == 1:
            i = 0
        elif not setup and p in seats:
            seed = _decision_rng(salt, p, n, decisions[p, n])
            pos = Position(env, watchers.current(obs))
            condition(pos, model, board_cache)
            result = search(pos, model, seed=seed, budget=budget)
            row["search"] = result.summary
            i = result.index
            decisions[p, n] += 1
            stats["searched"] += 1
            stats["simulations"] += result.summary["simulations"]
            stats["different_from_policy_mode"] += int(i != policy.probabilities.argmax())
            deepest = max(stats["furthest_turn"], result.stats["furthest_turn"])
            stats.update(result.stats)
            stats["furthest_turn"] = deepest
            if progress and stats["searched"] % 50 == 0:
                print(f"{' vs '.join(decks)} | Game {n} | {stats['searched']} decisions searched | "
                      f"{stats['simulations']:,} paths", flush=True)
        else:
            rng = streams[p, n, setup]
            i = rng.choices(range(len(policy.probabilities)), weights=policy.probabilities.tolist())[0]
        records.append(dict(row, action=obs["actions"][i], index=i))
        obs, _, done, cut, _ = watchers.step(env, obs, i)
        if cut:
            raise RuntimeError("An incomplete live game cannot be scored or published")
        if n == 1 and setup and env.phase == "play" and opener is not None and env.starter != opener:
            return None  # opening order for a review only, before either mulligan
    if not done:
        raise RuntimeError("Match stopped without a result")
    return (dict(players=list(decks), seed=deal, learn_fields=learn_fields, steps=records,
                 winner=env.winner, score=env.wins), dict(stats))


def from_prefix(trace, number, decision):
    """Stop BEFORE reading the requested move, its estimates or any future action.

    The trusted dealer reconstructs each seat's filtered views from the setup
    seed. Neither the seed nor the trace itself reaches the planner.
    """
    if number not in (1, 2, 3) or decision < 1:
        raise ValueError("Use game 1–3 and a positive in-game decision number")
    env = Match(trace["players"], learn_fields=trace["learn_fields"], debug=True)
    obs = env.reset(trace["seed"])
    history = Observers()
    count = 0
    rows = iter(trace["steps"])
    while obs["actions"]:
        if obs["phase"] == "play" and obs["number"] == number:
            count += 1
            if count == decision:
                return Position(env, history.current(obs))
        if obs["number"] > number:
            break
        row = next(rows, None)
        if not row:
            break
        i = row["index"]
        if (type(i) is not int or not 0 <= i < len(obs["actions"])
                or row["phase"] != obs["phase"] or row["player"] != obs["player"]
                or json.dumps(obs["actions"][i], sort_keys=True) != json.dumps(row["action"], sort_keys=True)):
            raise ValueError("The recorded prefix does not match this rules engine")
        obs = history.step(env, obs, i)[0]
    raise ValueError(f"Game {number} does not contain decision {decision} in this replay")

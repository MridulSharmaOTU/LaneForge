"""Paired evaluation of two ways to use the same frozen LaneForge policy."""

from collections import Counter
from random import Random

from game.ismcts import Budget, search
from game.match import Match
from game.search_board import condition
from game.search_play import _decision_rng
from game.search_world import Observers, Position


def duel(model, decks, *, deal, salt, seat, candidate_budget, other_budget, learn_fields):
    """Return a complete BO3 trace. None for the other budget means greedy.

    seat is the stable match seat, even when the starting player changes.
    Keep salt and deal fixed across seat swaps. Both sides use normal sampled
    setup. The comparison starts at the first non-forced in-game choice.
    """
    if type(seat) is not int or seat not in (0, 1):
        raise ValueError("Use stable seat 0 or 1")
    if not isinstance(candidate_budget, Budget) or (
            other_budget is not None and not isinstance(other_budget, Budget)):
        raise ValueError("Expected a search budget for each searching player")
    match = Match(decks, learn_fields=learn_fields, debug=True)
    obs = match.reset(deal)
    watchers = Observers()
    board_caches = ({}, {})
    counters = Counter()
    setup = {(p, n): Random(f"policy/{salt}/{p}/{n}/True")
             for p in (0, 1) for n in (1, 2, 3)}
    records = []
    done = False
    while obs["actions"]:
        p, n = obs["player"], obs["number"]
        policy = model.predict(obs)
        row = dict(player=p, phase=obs["phase"], evaluation=policy.win.astype(float).tolist())
        budget = candidate_budget if p == seat else other_budget
        if len(obs["actions"]) == 1:
            index = 0
        elif obs["phase"] != "play":
            index = setup[p, n].choices(range(len(obs["actions"])),
                                        weights=policy.probabilities.tolist())[0]
        elif budget is None:
            index = int(policy.probabilities.argmax())
        else:
            position = Position(match, watchers.current(obs))
            condition(position, model, board_caches[p])
            seed = _decision_rng(salt, p, n, counters[p, n])
            result = search(position, model, seed=seed, budget=budget)
            counters[p, n] += 1
            row["search"] = result.summary
            index = result.index
        records.append(dict(row, action=obs["actions"][index], index=index))
        obs, _, done, cut, _ = watchers.step(match, obs, index)
        if cut:
            raise RuntimeError("Benchmark match truncated. No outcome assigned.")
    if not done or match.winner not in (0, 1):
        raise RuntimeError("Incomplete benchmark match")
    return dict(players=list(decks), seed=deal, learn_fields=learn_fields,
                steps=records, winner=match.winner, score=match.wins)

"""Paired trials on independent deals, including a common set of positions for both evaluators."""

from math import sqrt
from statistics import stdev

from .match import Match


def score_positions(trace, candidate, opponent):
    """Score both frozen models on the exact same observations.

    Replay only in the evaluator. Neither model has access to the trace, deal
    or labels. The per-game winner is known only after that game's last step.
    """
    env = Match(trace["players"], learn_fields=trace["learn_fields"])
    obs = env.reset(trace["seed"])
    predictions = []
    for row in trace["steps"]:
        if len(obs["actions"]) > 1:
            predictions.append((obs["player"], obs["number"],
                                candidate.predict(obs).win.tolist(),
                                opponent.predict(obs).win.tolist()))
        obs = env.step(row["index"])[0]
    if env.winner != trace["winner"] or env.wins != trace["score"]:
        raise ValueError("Paired replay outcome changed")
    sums = {name: [0., 0.] for name in ("candidate", "opponent", "reference")}
    for seat, num, a, b in predictions:
        targets = (env.history[num-1].winner == seat, env.winner == seat)
        delta = sum(1 if g.winner == seat else -1 for g in env.history[:num-1])
        for key, probs in (("candidate", a), ("opponent", b), ("reference", (.5, .5+.25*delta))):
            for i in (0, 1):
                sums[key][i] += (targets[i] - probs[i])**2
    return dict(decisions=len(predictions), squared_errors=sums)


def paired(rows):
    """Both matches of each deal belong to one sampling unit."""
    points = [sum(x["win"] for x in r["results"]) for r in rows]
    n = len(points)
    rate = sum(points)/(2*n)
    stats = dict(pairs=n, matches=2*n, wins=sum(points), rate=rate, both=points.count(2),
                 split=points.count(1), neither=points.count(0))
    # An approximate normal interval on the pair means. We withhold it for
    # small or zero-variance samples, including identical checkpoints.
    if n >= 30 and len(set(points)) > 1:
        margin = 1.96 * stdev(points)/(2*sqrt(n))
        stats["approx_95"] = [max(0., rate-margin), min(1., rate+margin)]
    seats = {}
    values = []
    for row in rows:
        for outcome in row["results"]:
            name = row["decks"][outcome["seat"]]
            deck = seats.setdefault(name, dict(matches=0, wins=0))
            deck["matches"] += 1
            deck["wins"] += int(outcome["win"])
            if "values" in outcome:
                values.append(outcome["values"])
    stats["by_candidate_deck"] = seats
    if values:
        decisions = sum(v["decisions"] for v in values)
        if not decisions or len(values) != 2*n:
            raise ValueError("Incomplete paired evaluation")
        stats["decisions"] = decisions
        stats["brier"] = {key: {head: sum(v["squared_errors"][key][i] for v in values)/decisions
                                for i, head in enumerate(("game", "match"))}
                          for key in ("candidate", "opponent", "reference")}
    return stats

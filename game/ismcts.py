"""Single-observer information-set Monte Carlo tree search for BO3.

The root player optimizes against a stochastic observation-only opponent.
Opponent choices are never optimized against the root's private cards. There
is no per-determinization perfect-information solver or shared live tree.
"""

from collections import Counter
from dataclasses import dataclass
from math import sqrt
from random import Random

from .search_world import Position


@dataclass(frozen=True)
class Budget:
    simulations: int = 128
    turns: int = 3
    steps: int = 160
    exploration: float = 1.25
    noise: float = .08

    def __post_init__(self):
        if any(type(n) is not int or n < 1 for n in (self.simulations, self.turns, self.steps)):
            raise ValueError("Expected positive simulations, turns and decision limit")
        if not 0 < self.exploration <= 10 or not 0 <= self.noise <= 1:
            raise ValueError("Invalid search exploration settings")


class Node:
    """Visit and return sums for one of the observer's information sets."""

    def __init__(self, prior):
        self.prior = tuple(float(p) for p in prior)
        self.count = [0] * len(prior)
        self.total = [0.] * len(prior)
        self.n = 0
        self.children = {}

    def select(self, c, *, policy_weight=.50):
        # Mix in a uniform component even for nearly deterministic networks.
        scale = c * sqrt(self.n + 1)
        baseline = sum(self.total) / self.n if self.n else .5
        def score(i):
            n = self.count[i]
            q = self.total[i] / n if n else baseline
            prior = policy_weight*self.prior[i] + (1-policy_weight)/len(self.prior)
            return q + scale*prior/(1+n)
        return max(range(len(self.prior)), key=score)

    def add(self, i, reward):
        self.count[i] += 1
        self.total[i] += reward
        self.n += 1

    def winner(self):
        # Most visited when the budget allows revisits. Use value and then
        # the network prior to break ties, including a one-pass sweep.
        return max(range(len(self.prior)), key=lambda i: (
            self.count[i], self.total[i]/max(1, self.count[i]), self.prior[i]))

    def report(self, actions, turns, depth):
        return dict(simulations=self.n, turns=turns, max_depth=depth, actions=[
            dict(action=a, visits=n, value=v/n if n else None, prior=p)
            for a, n, v, p in zip(actions, self.count, self.total, self.prior, strict=True)])


@dataclass
class Result:
    index: int
    summary: dict
    stats: Counter


def _leaf(obs, actor, model):
    # Convert the acting seat's two heads into root match equity. The
    # consistency term assumes future unplayed games are fair. The match
    # estimate carries most of the weight outside deciding games.
    who = obs["player"]
    game, match = map(float, model.predict(obs).win)
    if obs["phase"] == "play":
        own, other = obs["score"][who], obs["score"][1-who]
        won = 1. if own else (.5 if other else .75)
        lost = 0. if other else (.5 if own else .25)
        estimate = .75*match + .25*(game*won + (1-game)*lost)
    else:
        # Next game's chooser sees only the public history and own list.
        # Scores are exact even when a cold evaluator returns 0.5.
        score = obs["score"]
        estimate = .5*match + .5*(.5 + .25*(score[who]-score[1-who]))
    return estimate if actor == who else 1.-estimate


def _sample(model, obs, rng, noise):
    if rng.random() < noise:
        return rng.randrange(len(obs["actions"]))
    weights = model.predict(obs).probabilities.tolist()
    return rng.choices(range(len(weights)), weights=weights)[0]


def _key(obs, path):
    # Only reached on our own turns to act. The public event path and our
    # private observations distinguish recalls and observations after draws.
    # No opponent decisions, other legal menus, seeds or hidden world IDs.
    d = obs["duel"]
    return (tuple(path), repr(d["state"]), repr(obs["actions"]))


def _line(position, root, first, model, budget, rng, stats, debug):
    m = position.sample(Random(rng.getrandbits(128)), debug=debug)
    root_player = position.actor
    # The opening mulligans belong to turn 1 for horizon accounting.
    start = max(1, position.obs["duel"]["turn"])
    node, index = root, first
    route = [(root, first)]
    path = []
    branch = True
    for depth in range(1, budget.steps+1):
        game = m.duel.game
        kind = m.current["actions"][index]["kind"]
        stats[kind] += 1
        if game.chain and kind in ("play", "activate"):
            stats["responses"] += 1
        if game.actor != position.seat and kind in ("play", "activate") and (game.showdown or game.chain):
            stats["enemy_responses"] += 1
        obs, _, done, cut, info = m.step(index)
        if cut:
            raise RuntimeError("A simulation hit the engine's hard safety limit")
        for event in game.events:
            if event["kind"] in ("draw", "control", "score", "showdown", "combat_result"):
                stats["event_"+event["kind"]] += 1
        stats["steps"] += 1
        stats["furthest_turn"] = max(stats["furthest_turn"], game.turn-start)
        if done:
            value = float(info["winner"] == root_player)
            stats["match_ends"] += 1
            break
        if "game_winner" in info:
            stats["game_ends"] += 1
            value = _leaf(obs, root_player, model)
            break
        forced = len(obs["actions"]) == 1
        if depth == budget.steps or (game.turn >= start+budget.turns and not forced):
            stats["depth_limits" if depth == budget.steps else "horizons"] += 1
            value = _leaf(obs, root_player, model)
            break
        if branch:
            # Public events are emitted even if the acting player saw no
            # choice. Do not encode the length of an opponent's private menu.
            if game.events:
                path.append(repr(game.events))
        if forced:
            index = 0
            if branch and obs["player"] == root_player:
                path.append(repr((obs["actions"][0], obs["duel"]["state"]["players"][game.actor]["hand"])))
        elif branch and obs["player"] == root_player:
            key = (route[-1][1], _key(obs, path))
            child = node.children.get(key)
            if child is None:
                child = Node(model.predict(obs).probabilities)
                node.children[key] = child
                stats["expanded"] += 1
                branch = False  # one expansion per simulation, then rollout
            else:
                stats["revisited"] += 1
            node = child
            index = node.select(budget.exploration)
            route.append((node, index))
            path = []
        else:
            # Each simulated opponent sees only their own Match.observe().
            # Root rollout choices after expansion follow the same restriction.
            index = _sample(model, obs, rng, budget.noise)
    for node, i in route:
        node.add(i, value)
    return depth


def search(position: Position, model, *, seed, budget=Budget(), debug=False, balanced=False):
    """Search one supplied information set. No live Match is accepted here."""
    if not isinstance(position, Position):
        raise TypeError("Search accepts only a projected Position")
    obs = position.obs
    rng = Random(seed)
    root = Node(model.predict(obs).probabilities)
    stats = Counter()
    coverage = list(range(len(root.prior)))
    rng.shuffle(coverage)
    deepest = 0
    # Always cover the menu. A single slow move must not be omitted just
    # because a sampled hand happened to generate a longer continuation.
    # On a live move use about half the budget for paired coverage. Even a
    # very confident policy can be wrong, especially in a new information set.
    # Complete at least one cycle before allocating any adaptive visits.
    width = len(coverage)
    cycles = ((budget.simulations + width - 1) // width if balanced else
              max(1, budget.simulations // (2*width)))
    for _ in range(cycles):
        # A replay question asks how the alternatives compare. Allocate the
        # same sampled world and initial stochastic tape to each root edge,
        # without allowing the selector to inspect that world. Later choices
        # still use the observer's tree and the acting player's own view.
        tape = rng.getrandbits(128)
        for i in coverage:
            depth = _line(position, root, i, model, budget, Random(tape), stats, debug)
            deepest = max(depth, deepest)
    for _ in range(root.n, budget.simulations):
        i = root.select(budget.exploration, policy_weight=.15)
        depth = _line(position, root, i, model, budget, Random(rng.getrandbits(128)), stats, debug)
        deepest = max(depth, deepest)
    return Result(root.winner(), root.report(obs["actions"], budget.turns, deepest), stats)

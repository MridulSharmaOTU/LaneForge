"""Compare CFR variants on one small, enumerable hidden-response game.

The Duel engine resolves the restricted combat lines. The value of declining
combat and the exchange rate between cards and field control are assumptions.
Nothing in this module selects actions for a live match or reads a checkpoint.
"""

import argparse
from dataclasses import dataclass
from itertools import product
import json
from random import Random
from statistics import mean

import numpy as np

from .decks import load_deck
from .engine import Duel
from .state import Action, BASE


# Rows describe only the acting player's information. The action at each row
# is binary. The second action means attack, protect or reply, respectively.
EMPTY, ARMED, PROTECT, REPLY = range(4)
OWNER = (0, 0, 1, 0)
NAMES = ("attack_without_answer", "attack_with_answer", "protect", "reply")
# Acting seat, owns the relevant spell, attack observed, protection observed.
FEATURES = ((0, 0, 0, 0), (0, 1, 0, 0), (1, 1, 1, 0), (0, 1, 1, 1))
DEFER = .4
EQUILIBRIUM = (.125, 1., .75, 1.)


@dataclass(frozen=True)
class Choice:
    info: int
    no: "Choice | float"
    yes: "Choice | float"


def combat(answer, protection, cast, reply):
    """A constructed one-unit showdown. Every transition uses a legal action."""
    if (cast and not protection) or (reply and not (answer and cast)):
        raise ValueError("Spell unavailable in this line")
    game = Duel((load_deck("yasuo"), load_deck("sett")), 17)
    for _ in (0, 1):
        game.apply(Action("mulligan"))
    hand = ("En Garde" if answer else "Stalwart Poro",
            "Call to Glory" if protection else "Cithria of Cloudfield")
    units = []
    for seat, name in enumerate(("Wielder of Water", "Pit Rookie")):
        p = game.players[seat]
        p.deck.extend(p.hand)
        p.hand.clear()
        p.deck.remove(hand[seat])
        p.hand.append(hand[seat])
        p.deck.remove(name)
        if seat:
            game.channel(1, 3)
            game.fields[1].controller = 1
        units.append(game.enter(name, seat, 1 if seat else BASE, ready=not seat))
    game.check_invariants()

    def take(kind, seat, **kwargs):
        actions = [a for a in game.legal_actions()
                   if a.kind == kind and all(getattr(a, k) == v for k, v in kwargs.items())]
        if game.actor != seat or len(actions) != 1:
            raise RuntimeError(f"Unexpected {kind} menu in {game.phase}")
        game.apply(actions[0])
        game.check_invariants()
        return actions[0]

    cost = [0, 0]
    take("move", 0, target=units[0].id, destination=1)
    take("pass", 0)  # allow the defending player to act
    if cast:
        spell = take("play", 1, card=hand[1], target=units[1].id)
        cost[1] = 1 + spell.cost.energy
        take("pass", 1)
        if reply:
            spell = take("play", 0, card=hand[0], target=units[0].id)
            cost[0] = 1 + spell.cost.energy
    # Both players pass through remaining windows. Each has one damage target.
    for _ in range(20):
        if game.phase == "main":
            controller = game.fields[1].controller
            if controller is None:
                raise RuntimeError("Expected a sole surviving side")
            control = 1 if controller == 0 else -1
            return control + (cost[1] - cost[0]) / 10
        take("assign" if game.phase == "assign" else "pass", game.actor)
    raise RuntimeError("The restricted showdown did not finish")


def game_tree():
    """Four equally likely private deals. Forced passes are folded into leaves."""
    deals = []
    for answer, protection in product((False, True), repeat=2):
        attack = combat(answer, protection, False, False)
        if protection:
            protected = combat(answer, protection, True, False)
            if answer:
                protected = Choice(REPLY, protected, combat(answer, protection, True, True))
            # Both underlying worlds share one decision for the defender.
            attack = Choice(PROTECT, attack, protected)
        deals.append(Choice(ARMED if answer else EMPTY, DEFER, attack))
    return tuple(deals)


def value(tree, policy):
    def walk(node):
        if not isinstance(node, Choice):
            return node
        p = policy[node.info]
        return (1 - p) * walk(node.no) + p * walk(node.yes)
    return mean(walk(node) for node in tree)


def measure(tree, policy):
    """Enumerate pure best responses constrained to one action per information set."""
    policy = tuple(map(float, policy))
    if len(policy) != 4 or any(not 0 <= p <= 1 for p in policy):
        raise ValueError("Expected four second-action probabilities")
    upper = max(value(tree, (weak, strong, policy[PROTECT], reply))
                for weak, strong, reply in product((0., 1.), repeat=3))
    lower = min(value(tree, (policy[EMPTY], policy[ARMED], protect, policy[REPLY]))
                for protect in (0., 1.))
    return dict(policy=dict(zip(NAMES, policy)), utility=value(tree, policy),
                exploitability=max(0., (upper - lower) / 2))


class Memory:
    """Exact sufficient statistics of linearly weighted, squared-error samples."""

    def __init__(self):
        self.sum = np.zeros((4, 2))
        self.weight = np.zeros(4)

    def add(self, info, left, right, weight):
        self.sum[info, 0] += left * weight
        self.sum[info, 1] += right * weight
        self.weight[info] += weight

    def means(self):
        return self.sum / np.where(self.weight > 0, self.weight, 1.)[:, None]


def _traverse(node, seat, policy, advantages, average, reach, rng):
    if not isinstance(node, Choice):
        return node if seat == 0 else -node
    i = node.info
    p = policy[i]

    def visit(child, weight):
        return _traverse(child, seat, policy, advantages, average, weight, rng)

    if OWNER[i] == seat:
        # Expand ALL traverser's alternatives, including those with zero reach.
        left, right = visit(node.no, reach), visit(node.yes, reach)
        expected = (1 - p) * left + p * right
        advantages.add(i, left - expected, right - expected, reach)
        return expected

    # Store the non-traverser's strategy. Its own earlier decisions on this
    # path have already been weighted by reach or sampled from that strategy.
    average.add(i, 1 - p, p, reach)
    if rng is not None:
        return visit(node.yes if rng.random() < p else node.no, reach)
    return ((1 - p) * visit(node.no, reach * (1 - p)) +
            p * visit(node.yes, reach * p))


def _regret_matching(values):
    positive = np.maximum(0., values)
    totals = positive.sum(axis=1)
    return np.divide(positive[:, 1], totals, out=np.full(4, .5), where=totals > 0)


def _fit(torch, memory, rows, steps, *, strategy=False):
    """Fresh two-hidden-layer network. Only the visible features enter the MLP."""
    nn = torch.nn
    features = torch.tensor(FEATURES, dtype=torch.float32)[rows]
    targets = torch.tensor(memory.means()[rows], dtype=torch.float32)
    weights = torch.tensor(memory.weight[rows], dtype=torch.float32)
    weights /= weights.sum().clamp_min(1.)
    net = nn.Sequential(nn.Linear(4, 16), nn.ReLU(), nn.Linear(16, 16),
                        nn.ReLU(), nn.Linear(16, 2))
    optimizer = torch.optim.Adam(net.parameters(), lr=.025)

    def predict():
        y = net(features)
        return y.softmax(dim=1) if strategy else y

    for _ in range(steps):
        loss = (weights * (predict() - targets).square().sum(dim=1)).sum()
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
    with torch.no_grad():
        values = predict().numpy()
    if not np.isfinite(values).all():
        raise ArithmeticError("Nonfinite Deep CFR fit")
    values[memory.weight[rows] == 0] = .5 if strategy else 0.
    return values


def train(tree, iterations, samples=0, seed=0, steps=0):
    """Full tabular if samples=0, external sampling otherwise. steps enables Deep CFR."""
    if iterations < 1 or samples < 0 or steps < 0 or (steps and not samples):
        raise ValueError("Invalid CFR budget")
    if steps:
        import torch
        # CPU only and do not perturb the training application's RNG.
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(seed)
            return _train(tree, iterations, samples, seed, steps, torch)
    return _train(tree, iterations, samples, seed, 0, None)


def _train(tree, iterations, samples, seed, steps, torch):
    rng = Random(seed) if samples else None
    advantages, average = Memory(), Memory()
    policy = np.full(4, .5)
    for t in range(1, iterations + 1):
        for seat in (0, 1):
            deals = (rng.choice(tree) for _ in range(samples)) if rng else tree
            for deal in deals:
                _traverse(deal, seat, policy, advantages, average, t, rng)
        # Simultaneous policy updates. Each sample at iteration t has weight t.
        if torch:
            prediction = np.zeros((4, 2))
            for seat in (0, 1):
                rows = [i for i, owner in enumerate(OWNER) if owner == seat]
                prediction[rows] = _fit(torch, advantages, rows, steps)
            policy = _regret_matching(prediction)
        else:
            policy = _regret_matching(advantages.sum)

    empirical = np.where(average.weight > 0, average.means()[:, 1], .5)
    if not torch:
        return measure(tree, empirical)
    fitted = _fit(torch, average, list(range(4)), steps * 4, strategy=True)
    result = measure(tree, fitted[:, 1])
    result["empirical"] = measure(tree, empirical)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=64)
    parser.add_argument("--samples", type=int, default=64, help="external traversals per player per iteration")
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--steps", type=int, default=32, help="optimizer steps per advantage network fit")
    parser.add_argument("--tabular-only", action="store_true", help="skip the optional PyTorch comparison")
    args = parser.parse_args(argv)
    if min(args.iterations, args.samples, args.seeds, args.steps) < 1:
        parser.error("All budgets must be positive")
    if not args.tabular_only:
        import torch
        torch.set_num_threads(1)

    tree = game_tree()
    results = dict(settings=vars(args), equilibrium=measure(tree, EQUILIBRIUM),
                   uniform=measure(tree, [.5] * 4), full_tabular=train(tree, args.iterations))
    for name, steps in (("external_tabular", 0), ("deep_cfr", args.steps)):
        if steps and args.tabular_only:
            continue
        trials = [train(tree, args.iterations, args.samples, seed, steps)
                  for seed in range(args.seeds)]
        results[name] = dict(mean_exploitability=mean(r["exploitability"] for r in trials),
                             trials=trials)
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

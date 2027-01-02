"""Plausible legal sideboards inferred from prior games and the frozen policy."""

from collections import Counter
from dataclasses import dataclass
from random import Random

from .match import Match


@dataclass
class Plan:
    incoming: Counter
    outgoing: Counter
    main: Counter


def hypotheses(model, aliases, *, seat, starter, history, count=48):
    """Resample what a seat might have submitted before this game.

    Inputs are limited to the public deck archetypes, previous games, the
    player to model and the known play order. Neither current private
    submission, the dealer seed nor any current-game reveal is an input.
    """
    if not history:
        return ()
    rng = Random(f"board/{aliases}/{seat}/{starter}/{history!r}")
    hypothetical = Match(aliases)
    hypothetical.reset(0)
    hypothetical.history = history
    for game in history:
        hypothetical.wins[game.winner] += 1
        for p in (0, 1):
            hypothetical.available[p].remove(game.fields[p])
        for _, p, _, name in game.reveals:
            hypothetical._seen[p].add(name)
    main = Counter(hypothetical.reg[seat].deck.main)
    pool = []
    cache = {}
    for _ in range(count):
        hypothetical._begin()
        hypothetical.phase, hypothetical.actor = "board_in", seat
        hypothetical.starter = starter
        while True:
            obs = hypothetical.observe()
            key = obs["phase"], obs["added"], obs["removed"]
            if key not in cache:
                cache[key] = tuple(map(float, model.predict(obs).probabilities))
            index = rng.choices(range(len(obs["actions"])), weights=cache[key])[0]
            if obs["actions"][index]["kind"] == "board_done":
                break
            hypothetical.step(index)
        added, removed = hypothetical.ins[seat], hypothetical.outs[seat]
        pool.append(Plan(added, removed, main - removed + added))
    return tuple(pool)


def condition(position, model, cache):
    """Cache public proposals per opponent and game, then filter on current evidence."""
    obs = position.obs
    if obs["number"] == 1:
        return
    enemy = 1-position.actor
    key = (obs["number"], enemy)
    if key not in cache:
        cache[key] = hypotheses(model, position.aliases, seat=enemy,
                                starter=obs["starter"], history=obs["history"])
    for variant in position.options[1-position.seat]:
        # Copies seen in this game are hard evidence. Leave some mass on
        # the generic legal sampler to allow deviations from the model.
        variant.plans = tuple(plan for plan in cache[key] if variant.required <= plan.main)
        variant.weight *= .15 + .85 * len(variant.plans)/len(cache[key])

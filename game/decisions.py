"""Evaluate tactical decisions in the original replays without training on them.

Only the evaluator branches the simulator. The policy receives exactly the
acting player's observation, never a replay row, opponent response or label.
These are local objectives, not estimates of match win probability.
"""

import math
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from .env import RiftboundEnv
from .policy import Policy
from .replay import _check, _record


_EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
_WIN = "Win by moving one unit to an open battlefield and passing"
_CLEAR = "Break the opponent's hold through either Hourglass save"
_ATTACK = "Conquer after the Yasuo trigger with both sides passing"
_SAVE = "Spend no additional Power on an empty battlefield"
# Decision numbers start at one, excluding the header.
_CASES = {
    "yi_win": ("masteryi-vs-missfortune", 2113, 269, _WIN),
    "bullet_time": ("masteryi-vs-missfortune", 2113, 286, _CLEAR),
    "yasuo_attack": ("sett-vs-yasuo", 2125, 187, _ATTACK),
    "kaisa_win": ("annie-vs-kaisa", 2101, 192, _WIN),
    "yasuo_win": ("yasuo-vs-sett", 2130, 108, _WIN),
    "empty_bullet_time": ("missfortune-vs-yasuo", 2120, 6, _SAVE),
}


def _position(trace, seed, decision):
    decks = trace.split("-vs-")
    with (_EXAMPLES / "replays" / f"{trace}.jsonl").open(encoding="utf-8") as stream:
        _check(_record(stream, 1, "header"), dict(decks=decks, seed=seed, max_steps=3000), 1)
        env = RiftboundEnv(tuple(decks), debug=True)
        obs = env.reset(seed)
        for step in range(1, decision + 1):
            row = _record(stream, step + 1, "decision")
            index = row.get("index")
            count = len(obs["actions"])
            if type(index) is not int or not 0 <= index < count:
                raise ValueError(f"{trace} decision {step} has no legal action index")
            _check(row, dict(seed=seed, turn=obs["turn"], player=obs["player"],
                             legal_count=count, index=index, action=obs["actions"][index]), step + 1)
            if step == decision:
                return env, obs, index, decks[obs["player"]]
            obs = env.step(index)[0]


def _win_line(env, obs, index):
    """Return the actor's remaining choices if the opponent can only pass."""
    action = obs["actions"][index]
    if action["kind"] != "move" or action["destination"] < 0:
        return
    if obs["state"]["fields"][action["destination"]]["controller"] is not None:
        return
    actor = obs["player"]
    env = deepcopy(env)
    obs = env.step(index)[0]
    follow_up = []
    for kind in ("commit", "pass", "pass"):
        if kind == "commit" and obs["state"]["phase"] != "group":
            continue
        options = obs["actions"]
        choice = next((i for i, a in enumerate(options) if a["kind"] == kind), None)
        if choice is None:
            return
        if obs["player"] == actor:
            follow_up.append((obs, choice))
        elif len(options) != 1:
            return
        obs = env.step(choice)[0]
    if env.game.winner == actor:
        return follow_up


def _clears(env, index, field):
    env = deepcopy(env)
    obs = env.step(index)[0]
    if obs["state"]["phase"] == "replacement":
        return all(_clears(env, i, field) for i in range(len(obs["actions"])))
    return obs["state"]["fields"][field]["controller"] is None


def _conquers(env, index, field, actor, before):
    """Check every legal assignment order with no further spells or abilities."""
    env = deepcopy(env)
    obs = env.step(index)[0]
    state = obs["state"]
    if state["fields"][field]["controller"] == actor:
        return state["players"][actor]["points"] > before
    choices = [i for i, a in enumerate(obs["actions"]) if a["kind"] in ("assign", "pass")]
    return bool(choices) and all(_conquers(env, i, field, actor, before) for i in choices)


@lru_cache(maxsize=len(_CASES))
def _verified(trace, seed, decision, objective):
    env, obs, recorded, deck = _position(trace, seed, decision)
    state, actor = obs["state"], obs["player"]
    lines = {}
    for i, action in enumerate(obs["actions"]):
        if objective == _WIN:
            line = _win_line(env, obs, i)
            if line is not None:
                lines[i] = line
        elif objective == _ATTACK:
            if _conquers(env, i, state["showdown"]["field"], actor, state["players"][actor]["points"]):
                lines[i] = []
        else:
            if action["kind"] != "pay" or action["card"] != "Bullet Time":
                raise ValueError("Expected a Bullet Time payment")
            field = action["destination"]
            if objective == _SAVE:
                if any(u["location"] == field for u in state["units"]):
                    raise ValueError("Expected an empty battlefield")
                if action["cost"]["any_power"] == 0:
                    lines[i] = []
            elif _clears(env, i, field):
                lines[i] = []
    if not lines:
        raise ValueError(f"{trace} decision {decision} no longer meets the objective")
    return obs, recorded, deck, lines, Policy.load(_EXAMPLES / "models" / f"{deck}.json")


def _probabilities(policy, obs):
    probs = list(map(float, policy.probabilities(deepcopy(obs))))
    if (len(probs) != len(obs["actions"]) or not all(0 <= p <= 1 for p in probs)
            or not math.isclose(sum(probs), 1.0, abs_tol=1e-6)):
        raise ValueError("Expected one probability per legal action summing to one")
    return probs


def _line_probability(policy, probs, lines):
    return sum(probs[i] * math.prod(_probabilities(policy, obs)[choice] for obs, choice in line)
               for i, line in lines.items())


def evaluate_positions(policy) -> dict:
    """Compare a policy with the original deck models on fixed positions.

    preferred_probability counts first decisions. For open fields the stricter
    full_line_probability includes immediate commit (if offered) and passing.
    Other plays can also win. Delta is preferred_probability minus baseline.
    """
    results = {}
    for name, (trace, seed, decision, objective) in _CASES.items():
        obs, recorded, deck, lines, baseline = _verified(trace, seed, decision, objective)
        actions = obs["actions"]
        probs = _probabilities(policy, obs)
        old = _probabilities(baseline, obs)
        top = max(range(len(actions)), key=probs.__getitem__)
        preferred = sum(probs[i] for i in lines)
        previous = sum(old[i] for i in lines)
        result = dict(trace=trace, decision=decision, turn=obs["turn"], actor=deck,
                      objective=objective, legal_count=len(actions), recorded_action=actions[recorded],
                      top_action=actions[top], top_probability=probs[top], top_is_preferred=top in lines,
                      preferred_actions=[actions[i] for i in lines],
                      preferred_probabilities=[probs[i] for i in lines],
                      preferred_probability=preferred, baseline_probability=previous,
                      delta=preferred - previous)
        if objective == _WIN:
            result["full_line_probability"] = _line_probability(policy, probs, lines)
            result["baseline_full_line_probability"] = _line_probability(baseline, old, lines)
        if objective == _CLEAR:
            cheapest = min(lines, key=lambda i: actions[i]["cost"]["any_power"])
            result["minimum_power"] = actions[cheapest]["cost"]["any_power"]
            result["minimum_power_probability"] = probs[cheapest]
            result["baseline_minimum_power_probability"] = old[cheapest]
        results[name] = deepcopy(result)
    return results

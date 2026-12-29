"""Verify a game.train JSONL trace and print the plays and scores by turn."""

import argparse
import json
from pathlib import Path
from typing import TextIO

from .env import RiftboundEnv
from .state import BASE


def _unique_object(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate JSON field")
    return row


def _record(stream, line, purpose):
    raw = stream.readline()
    if not raw:
        raise ValueError(f"line {line} is missing the {purpose}")
    try:
        row = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"line {line} contains invalid JSON ({exc})") from exc
    if not isinstance(row, dict):
        raise ValueError(f"line {line} should be a JSON object for the {purpose}")
    return row


def _check(row, expected, line):
    if row.keys() != expected.keys():
        raise ValueError(f"line {line} needs exactly {', '.join(expected)}")
    for key, value in expected.items():
        # Normalize tuples to JSON arrays, preserving the distinction between
        # booleans and integers even in nested costs and card choices.
        if json.dumps(row[key], sort_keys=True) != json.dumps(value, sort_keys=True):
            raise ValueError(f"line {line} has a mismatched {key} (expected {value!r})")


def _fields(state):
    names = [f["name"] for f in state["fields"]]
    if names[0] == names[1]:
        return [f"{name} ({i})" for i, name in enumerate(names)]
    return names


def _play(obs, action, after, events):
    state, kind = obs["state"], action["kind"]
    seat = f"P{obs['player']}"
    if kind == "mulligan":
        count = len(action["cards"])
        return f"{seat} redraws {count}" if count else f"{seat} keeps all four"

    units = {unit["id"]: f"{unit['name']} #{unit['id']}" for unit in state["units"]}
    destination = action.get("destination")
    where = ""
    if destination is not None:
        field = "base" if destination == BASE else _fields(state)[destination]
        where = f" at {field}" if kind == "hide" else f" to {field}"
    if kind in ("move", "join", "commit") and not after["state"]["moving"]:
        group = list(state["moving"])
        if "target" in action:
            group.append(action["target"])
        return f"{seat} moves {' + '.join(units[i] for i in group)}{where}"
    if kind == "hide":
        return f"{seat} hides a card{where}"
    verbs = {"play": "plays", "activate": "activates"}
    if kind in verbs:
        card = action.get("card", "a token")
        if action.get("accelerate"):
            card += " (accelerated)"
        if action.get("source") == "hidden":
            card += " from hiding"
            where = ""
        if card == "Malzahar, Fanatic" and kind == "activate":
            where += f" sacrificing #{action['target']}"
        elif action.get("target") in units:
            target = units[action["target"]]
            if card == "Charm":
                where = f" targeting {target}{where}"
            else:
                where += f" targeting {target}"
        if action.get("counter_target") is not None:
            spell = next(x for x in state["chain"] if x["spell_id"] == action["counter_target"])
            where += f" targeting {spell['name']}"
        for event in events:
            if event["kind"] == "enter" and not event["token"]:
                status = "ready" if event["ready"] else "exhausted"
                where += f" (#{event['uid']} enters {status})"
        return f"{seat} {verbs[kind]} {card}{where}"


def _event(event, fields, detailed):
    """Render public consequences separately from the choice that caused them."""
    kind, player = event["kind"], event["player"]
    seat = f"P{player}"
    if kind == "enter":
        status = "ready" if event["ready"] else "exhausted"
        if not event["token"]:
            return f"#{event['uid']} enters {status}" if detailed else None
        dest = event["location"]
        place = "base" if dest == BASE else fields[dest]
        return f"{seat} summons {event['card']} #{event['uid']} {status} at {place}"
    if kind == "trigger":
        delay = "delayed " if event["delayed"] else ""
        targets = (" on runes " + ", ".join(map(str, event["runes"]))
                   if detailed and event["runes"] else "")
        return f"{seat} {delay}{event['card']} triggers{targets}"
    if kind == "counter":
        return f"{seat} counters {event['card']}"
    if kind == "effect_move":
        dest = event["destination"]
        place = "base" if dest == BASE else fields[dest]
        return f"{seat} #{event['unit']} moves to {place}"
    if kind == "showdown":
        label = "Combat" if event["combat"] else "Showdown"
        return f"{label} at {fields[event['field']]} ({seat} first)"
    if kind == "promote":
        return "Showdown becomes combat"
    if kind == "combat_result":
        if player is not None:
            return f"{seat} wins combat"
        return f"Combat has No Result ({event['reason']})"
    if kind == "control":
        field = fields[event["field"]]
        return f"{field} uncontrolled" if player is None else f"{seat} controls {field}"
    if kind == "bonus_point":
        return f"{seat} gains a point from {event['card']}"
    if kind == "save":
        return f"{seat} saves #{event['uid']} with {event['card']}"
    if kind == "return":
        return f"{seat} returns {event['card']} to hand"
    if kind == "score":
        gain = "+1" if event["points"] else "draw instead"
        return f"{seat} {event['method']}s {fields[event['field']]} ({gain})"
    if kind == "burn_out":
        return f"{seat} Burn Out (P{1-player} +{event['points']})"
    if not detailed:
        return
    if kind == "phase":
        return event["phase"].capitalize()
    if kind == "draw" and event["turn"]:
        return f"{seat} draws {event['count']}"
    if kind == "channel":
        status = "ready" if event["ready"] else "exhausted"
        return f"{seat} channels {event['count']} {status}"
    if kind == "payment":
        cost = [f"{event['energy']} energy"]
        if event["power"]:
            cost.append(f"{event['power']} {event['domain']} power")
        if event["any_power"]:
            cost.append(f"{event['any_power']} any power")
        sources = []
        if event["legend"]:
            sources.append("exhaust Legend")
        for key, label in (("gear", "exhaust gear"), ("exhausted", "exhaust runes"),
                           ("recycled", "recycle runes")):
            if event[key]:
                sources.append(label + " " + ", ".join(map(str, event[key])))
        return f"{seat} pays " + ", ".join(cost + sources)
    if kind == "focus":
        return f"{seat} Focus"
    if kind == "priority":
        return f"{seat} priority ({event['window']})"
    if kind == "pass":
        return f"{seat} passes"
    if kind == "resolve":
        return f"{seat} resolves {event['card']}"
    if kind == "assign":
        return f"{seat} assigns {event['amount']} to #{event['target']}"
    if kind == "combat_damage":
        return "Deal simultaneous combat damage"
    if kind == "damage":
        return f"{event['card']} deals {event['amount']} to #{event['unit']}"
    if kind == "kill":
        return f"{event['card']} #{event['uid']} dies"
    if kind == "recall":
        return f"{seat} recalls #{event['uid']}"
    if kind == "heal_all":
        return "Heal all units"
    if kind == "ready_rune":
        return f"{seat} readies rune {event['rune']}"
    if kind == "add":
        return f"{seat} adds {event.get('amount', 1)} {event['mode']} from {event['source']}"
    if kind == "expire":
        return "Turn effects expire"
    if kind == "empty_pools":
        return "Empty pools"


def _turn(obs, plays):
    state = obs["state"]
    label = f"Turn {obs['turn']:2}  P{state['turn_player']}" if obs["turn"] else "Mulligan"
    score = "–".join(str(p["points"]) for p in state["players"])
    prefix = f"{label:<11}  {score}  "
    lines = [prefix + (plays[0] if plays else "—")]
    for play in plays[1:]:
        if len(lines[-1]) + len(play) + 3 > 104:
            lines.append(" " * len(prefix) + play)
        else:
            lines[-1] += " · " + play
    return "\n".join(lines)


def replay(stream: TextIO, *, detailed: bool = False) -> str:
    """Validate the complete trace before releasing any play-by-play output."""
    header = _record(stream, 1, "header")
    decks, seed, limit = (header.get(k) for k in ("decks", "seed", "max_steps"))
    if (len(header) != 3 or type(seed) is not int or type(limit) is not int or limit <= 0
            or not isinstance(decks, list) or len(decks) != 2
            or not all(isinstance(d, str) and d for d in decks)):
        raise ValueError("line 1 needs two decks, an integer seed and positive max_steps")
    env = RiftboundEnv(decks=tuple(decks), max_steps=limit, debug=True)
    obs = env.reset(seed=seed)
    state = obs["state"]
    names = " vs ".join(f"P{i} {p['legend']}" for i, p in enumerate(state["players"]))
    fields = _fields(state)
    setup = [f"P{i}  {p['champion']}  ·  {fields[i]}" for i, p in enumerate(state["players"])]
    log = [names, *setup, f"Goal {state['goal']}  ·  Scores in P0–P1 order"]
    plays = []
    line = 1
    while True:
        line += 1
        row = _record(stream, line, "decision")
        index = row.get("index")
        count = len(obs["actions"])
        if type(index) is not int or not 0 <= index < count:
            raise ValueError(f"line {line} needs a legal index between 0 and {count - 1}")
        action = obs["actions"][index]
        expected = dict(seed=seed, turn=obs["turn"], player=obs["player"],
                        legal_count=count, index=index, action=action)
        _check(row, expected, line)
        after, _, terminated, truncated, info = env.step(index)
        choice = _play(obs, action, after, () if detailed else info["events"])
        if choice:
            plays.append(choice)
        # Ending and the next player's Awaken can occur in the same step.
        next_turn = []
        for event in info["events"]:
            text = _event(event, fields, detailed)
            if text:
                bucket = plays if event["turn"] == obs["turn"] else next_turn
                bucket.append(text)
        if after["turn"] != obs["turn"]:
            log.append(_turn(obs, plays))
            plays = next_turn
        obs = after
        if terminated or truncated:
            break

    winner = info["winner"]
    expected = dict(terminated=terminated, truncated=truncated, winner=winner)
    _check(_record(stream, line + 1, "result"), expected, line + 1)
    if stream.readline():
        raise ValueError(f"line {line + 2} follows the final result")
    log.append(_turn(obs, plays))
    outcome = "Step limit reached" if truncated else ("Draw" if winner is None else f"P{winner} wins")
    log.append(f"{outcome}. Verified {line - 1} decisions.")
    return "\n".join(log)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--detailed", action="store_true",
                        help="show phases, payments, Focus, priority and combat damage")
    args = parser.parse_args(argv)
    try:
        with args.trace.open(encoding="utf-8") as stream:
            print(replay(stream, detailed=args.detailed))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Cannot verify {args.trace} — {exc}\n")


if __name__ == "__main__":
    main()

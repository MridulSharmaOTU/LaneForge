"""Public event accounting, independent of the actor or the opponent's hand."""

from dataclasses import dataclass
import json
import math
from pathlib import Path


DEFAULTS = json.loads((Path(__file__).resolve().parents[1] /
                       "resources/rewards.json").read_text(encoding="utf-8"))
CHEAP_CAPTURE = 2.0
POWER_COST = 1.5


def load_config(path=None):
    """Accept a partial JSON object, file name or defaults. Never mutate a preset."""
    overrides = {} if path is None else path
    if isinstance(path, (str, Path)):
        overrides = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(overrides, dict):
        raise ValueError("Expected a JSON object of reward weights")
    weights = DEFAULTS.copy()
    for key, value in overrides.items():
        if key not in weights:
            raise ValueError(f"Unknown reward weight {key!r}")
        if type(value) not in (float, int) or not 0 <= value <= 1e100:
            raise ValueError(f"Expected a finite, nonnegative weight up to 1e100 for {key!r}")
        weights[key] = float(value)
    # Preserve the spending scale of earlier exported presets and checkpoints,
    # including the win-only control. Explicit tuner values take precedence.
    if overrides.keys() == DEFAULTS.keys() - {"overcommit"}:
        weights["overcommit"] *= min(1., weights["energy"], weights["power"] / POWER_COST)
    if weights["win"] <= 0:
        raise ValueError("Win weight must be positive")
    return weights


def point_key(score, goal, arenas):
    """Tier of the point just obtained, excluding automatic or deciding points."""
    if score >= goal - 1:
        return None
    if score == goal - 2:
        return "point_6"
    return f"point_{min(5, max(1, score - arenas))}"


def _add(pair, seat, key, n):
    if n:
        value = pair[seat].get(key, 0) + n
        if value:
            pair[seat][key] = value
        else:
            pair[seat].pop(key)


def _damage(state):
    hurt = [0, 0]
    for u in state["units"]:
        if u["damage"]:
            hurt[1 - u["owner"]] += min(u["might"], u["damage"])
    return hurt


@dataclass
class _Setup:
    turn: int
    next_turn: int
    index: int
    payments: list[tuple[int, float]]
    double_threat: bool = False
    holds: int = 0
    begun: bool = False


class Ledger:
    """One instance per duel. Each entry is a pair of signed resource counts."""

    def __init__(self, state):
        self.goal = state["goal"]
        self.arenas = sum(f["name"] == "The Arena's Greatest" for f in state["fields"])
        self.active = state["turn_player"]
        self.points = [p["points"] for p in state["players"]]
        self.hands = [p["hand_size"] for p in state["players"]]
        self.might = [sum(u["might"] for u in state["units"] if u["owner"] == s)
                      for s in (0, 1)]
        self.damage = _damage(state)
        self.controllers = [f.get("controller") for f in state["fields"]]
        self._payments = ([], [])
        self._field = None
        self.pending = [None, None]
        self.confirmed = None
        self.excess = []
        self.entries = [({}, {})]  # opening four are free

    def _clear_payments(self):
        self._payments = ([], [])
        self._field = None

    def _finish(self, pair, winner, turn):
        """Judge the route only once the complete scoring step is visible."""
        _add(pair, winner, "win", 1)
        for seat, setup in enumerate(self.pending):
            if setup is None:
                continue
            if seat == winner:
                if turn == setup.turn:
                    continue  # Immediate wins, including two conquests.
                if (self.active == seat and turn == setup.next_turn
                        and setup.holds == 1 and self.points[seat] == self.goal):
                    self.confirmed = (seat, setup.index)
                    _add(pair, seat, "penultimate", 1)
                    continue
            if setup.double_threat:
                continue
            # Only the scoring player's actual commitment to this capture.
            # The first two energy equivalents keep their spending reward.
            budget = CHEAP_CAPTURE
            for index, cost in setup.payments:
                excess = max(0., cost - budget)
                budget = max(0., budget - cost)
                if excess:
                    self.excess.append((seat, index, excess))
                    _add(pair, seat, "overcommit", -excess)

    def step(self, state, events):
        pair = ({}, {})
        self.entries.append(pair)
        damage = _damage(state)
        for s, p in enumerate(state["players"]):
            _add(pair, s, "cards", p["hand_size"] - self.hands[s])
            self.hands[s] = p["hand_size"]
            _add(pair, s, "damage", damage[s] - self.damage[s])
        self.damage = damage
        index = len(self.entries) - 1
        for e in events:
            kind, s = e["kind"], e["player"]
            if kind == "phase":
                if self.active != s or e.get("phase") == "awaken":
                    # Check at handoff, before the opponent can contest a field.
                    for seat, previous in enumerate(self.pending):
                        if previous and previous.turn == e["turn"] - 1:
                            previous.double_threat = self.controllers == [seat, seat]
                # Time Warp can advance or delay the next turn. Lock in its
                # actual number once. Older traces can omit Awaken entirely.
                setup = self.pending[s]
                if (e.get("phase") == "awaken" and setup and not setup.begun
                        and e["turn"] > setup.turn):
                    setup.next_turn = e["turn"]
                    setup.begun = True
                self.active = s
                self._clear_payments()
            elif kind == "priority" and e["window"] == "main":
                # A new open main action ends the previous commitment. Keep a
                # chain that directly initiates a showdown with that showdown.
                self._clear_payments()
            elif kind == "showdown":
                if self._field is not None:
                    self._clear_payments()
                self._field = e["field"]
            elif kind == "control" and "field" in e:
                self.controllers[e["field"]] = s
            elif kind == "payment":
                power = e["power"] + e["any_power"]
                _add(pair, s, "energy", e["energy"])
                _add(pair, s, "power", power)
                if self.points[s] == self.goal - 2:
                    cost = e["energy"] + POWER_COST * power
                    if cost:
                        self._payments[s].append((index, cost))
            elif kind == "expire":
                # The same step may already have begun the opponent's turn.
                for seat, total in enumerate(e["might"]):
                    _add(pair, seat, "might", total - self.might[seat])
                self.might = e["might"]
            elif kind == "combat_result" and s is not None:
                _add(pair, s, "combat", 1)
            elif kind == "bonus_point":
                self.points[s] += e["points"]
            elif kind in ("score", "burn_out"):
                if kind == "burn_out":
                    s = 1 - s
                setup = self.pending[s]
                if setup and e["turn"] == setup.next_turn and e.get("method") == "hold":
                    setup.holds += e["points"]
                for _ in range(e["points"]):
                    self.points[s] += 1
                    key = point_key(self.points[s], self.goal, self.arenas)
                    if key:
                        _add(pair, s, key, 1)
                    elif self.points[s] == self.goal - 1:
                        next_turn = e["turn"] + (2 if self.active == s else 1)
                        capture = (e.get("method") == "conquer" and self._field is not None
                                   and e["field"] == self._field)
                        self.pending[s] = _Setup(e["turn"], next_turn, index,
                                                 self._payments[s].copy() if capture else [])
            elif kind == "victory":
                self._finish(pair, s, e["turn"])
        return pair

    def settled(self, *, move_setup=True):
        """Date excess costs to payments. The actor handles setup separately."""
        transfers = [(seat, index, "overcommit", -cost) for seat, index, cost in self.excess]
        if move_setup and self.confirmed is not None:
            transfers.append((*self.confirmed, "penultimate", 1))
        if not transfers:
            return self.entries
        result = self.entries.copy()
        for i in {len(result) - 1, *(t[1] for t in transfers)}:
            result[i] = tuple(d.copy() for d in result[i])
        for seat, index, key, value in transfers:
            _add(result[-1], seat, key, -value)
            _add(result[index], seat, key, value)
        return result


def review_ledger(frames):
    ledger = Ledger(frames[0]["state"])
    for f in frames[1:]:
        ledger.step(f["state"], f["events"])
    return ledger


def review_units(frames):
    return review_ledger(frames).settled()


def net(pair, weights, *, ordinary=False):
    return sum(sign * value * weights[k] for seat, sign in enumerate((1, -1))
               for k, value in pair[seat].items()
               if not ordinary or k not in ("win", "penultimate"))


class RewardStream:
    """Bound ordinary shaping and transfer part of the win to a confirmed setup."""

    def __init__(self, weights):
        self.weights = load_config(weights)
        self.balance = self.potential = self.advanced = 0.

    def step(self, pair):
        self.balance += net(pair, self.weights, ordinary=True)
        win = self.weights["win"]
        potential = 0.25 * math.tanh(4.0 * self.balance / win)
        reward = potential - self.potential
        self.potential = potential
        for seat, sign in enumerate((1, -1)):
            if pair[seat].get("penultimate"):
                self.advanced = sign * min(0.75, self.weights["penultimate"] / win)
                reward += self.advanced
            if pair[seat].get("win"):
                reward += sign - self.advanced
        return reward, -reward


def settled_rewards(ledger, weights, *, move_setup=True):
    """Retrospective zero-sum rewards indexed by decision, including a zero at setup."""
    stream = RewardStream(weights)
    return [stream.step(pair) for pair in ledger.settled(move_setup=move_setup)]

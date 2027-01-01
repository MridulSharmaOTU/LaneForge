"""Turn-based RL adapter. Each index is relative to the current observation."""

from operator import index as integer_index
from pathlib import Path

from .card_catalog import CardType
from .decks import CARDS, Deck, load_deck
from .engine import Duel
from .field_effects import TREE
from .rules import DAMAGE, DRAW, TANK, TOKENS, ganking, might
from .state import BASE, Action, Permanent

KINDS = ("mulligan", "play", "hide", "activate", "add", "move", "join",
         "commit", "assign", "pass", "end", "keep", "recycle", "summon", "order",
         "select_rune", "finish_targets", "select_showdown")
FEATURE_NAMES = (
    "bias", *KINDS, "unit", "spell", "gear", "champion_zone", "from_hidden",
    "accelerate", "energy_cost", "matching_cost", "any_cost", "printed_might",
    "draw_count", "damage", "has_target", "own_target", "enemy_target",
    "target_ready", "target_might", "target_damage", "target_tank",
    "target_at_field", "target_in_fight", "targets_enemy_with_damage",
    "to_base", "to_open", "to_friendly", "to_enemy", "own_might_there",
    "enemy_might_there", "group_size", "plays_in_showdown", "responds",
    "passes_on_chain", "passes_as_attacker", "ends_with_ready_units",
    "mulligan_count", "mulligan_energy", "mulligan_units",
    "rune_exhausted", "friendly_rune", "target_stunned", "target_buffed", "enemy_spell",
    "friendly_spell", "target_ganking", "confront_active",
    "helps_friendly_or_hurts_enemy", "save", "decline", "hits_already_lethal",
    "readies_friendly_rune", "readies_enemy_rune", "bullet_power",
    "attack_open_field", "withdraw_last_unit", "destination_occupied_by_enemy",
)


def _describe(a: Action) -> dict:
    result = {"kind": a.kind}
    if a.card:
        result.update(card=a.card, source=a.source)
    if a.kind in ("play", "activate", "hide", "aim", "save", "target", "pay", "free_play"):
        result.update(accelerate=a.accelerate, cost={
            "energy": a.cost.energy, "domain": a.cost.domain,
            "power": a.cost.power, "any_power": a.cost.any_power,
        })
    if a.target is not None:
        result["target"] = a.target
    if a.destination is not None:
        result["destination"] = a.destination
    if a.rune_uid is not None:
        result["rune_uid"] = a.rune_uid
    if a.counter_target is not None:
        result["counter_target"] = a.counter_target
    if a.extra:
        result["extra"] = a.extra
    if a.kind == "mulligan" or a.cards:
        result["cards"] = a.cards
    return result


def _unit_view(game: Duel, u: Permanent) -> dict:
    value = might(game, u)
    return {
        "id": u.id, "name": u.name, "owner": u.owner, "ready": u.ready,
        "location": u.location, "might": value, "damage": u.damage,
        "mighty": value >= 5, "token": u.name in TOKENS,
        "stunned": u.stunned, "ganking": ganking(game, u),
        "buff": u.buff, "modifier": u.modifier, "extra_assault": u.assault,
        "temporary": u.temporary,
    }


def _view(game: Duel, viewer: int | None) -> dict:
    """Copy public state, adding only the decision maker's private information."""
    players = tuple({
        "legend": p.legend, "legend_ready": p.legend_ready, "champion": p.champion,
        "points": p.points, "scored": tuple(sorted(p.scored)), "played": p.played,
        "deck_size": len(p.deck), "rune_deck_size": len(p.rune_deck),
        "hand_size": len(p.hand), "hand": tuple(p.hand) if i == viewer else None,
        "trash": tuple(p.trash), "energy": p.energy, "power": dict(p.power),
        "runes": tuple((r.domain, r.ready) for r in p.runes),
        "rune_ids": tuple(r.uid for r in p.runes), "confront": p.confront,
        "banishment": tuple(p.banishment),
        "gear": tuple({"id": x.id, "name": x.name, "ready": x.ready, "temporary": x.temporary}
                      for x in p.gear.values()),
    } for i, p in enumerate(game.players))
    fields = tuple({
        "name": f.name, "controller": f.controller, "provided_by": i,
        **({"dreamed": tuple(s for s in (0, 1) if (i, s) in game.tree_triggered)} if f.name == TREE else {}),
        "hidden": tuple((name if f.controller == viewer or game.winner is not None else None, turn)
                        for name, turn in f.hidden),
    } for i, f in enumerate(game.fields))
    units = tuple(_unit_view(game, u) for u in game.units.values())
    fight = game.showdown
    contested = dict(game.contested)
    if fight and fight.stage != "finish":
        contested[fight.field] = fight.attacker
    return {
        "phase": game.phase, "turn_phase": game.turn_phase, "priority": game.priority,
        "turn_player": game.turn_player, "goal": game.goal,
        "turns_taken": tuple(game.turns_taken), "extra_turns": tuple(reversed(game.extra_turns)),
        "prevent_damage": game.prevent_damage,
        "players": players, "fields": fields, "units": units,
        "chain": tuple({"kind": x.kind, "owner": x.owner, "name": x.name,
                        "target": x.target, "hidden_at": x.hidden_at, "location": x.location,
                        "spell_id": x.spell_id, "counter_target": x.counter_target,
                        "runes": x.runes, "extra": x.extra, "ref": x.ref} for x in game.chain),
        "passed_priority": game.passed_priority, "contested": contested,
        "beginning": game.beginning,
        "delayed": tuple((x.name, x.owner, x.location) for x in game.delayed),
        "pending": tuple((x.name, x.owner, x.target, x.runes) for x in game.triggers.ordered),
        "unordered": tuple(tuple((x.name, x.owner, x.target, x.location) for x in group)
                           for group in game.triggers.groups),
        "showdown": None if not fight else {
            "field": fight.field, "combat": fight.combat, "attacker": fight.attacker,
            "focus": fight.focus if fight.stage == "open" else None,
            "passes": fight.passes, "stage": fight.stage,
            "remaining": fight.remaining, "assigned": dict(fight.assigned),
        },
        "aiming": _describe(game.aiming) if game.aiming else None,
        "moving": game.moving, "destination": game.destination,
    }


_SUPPORT = {"Primal Strength", "Call to Glory", "Discipline", "Cleave", "Whiteflame Protector",
            "First Mate", "Miss Fortune, Bounty Hunter"}
_REMOVAL = {*DAMAGE, "Falling Star", "Icathian Rain", "Stupefy", "Fight or Flight", "Gust",
            "Rebuke", "Hidden Blade", "Fading Memories", "Salvage"}


def _features(state: dict, seat: int, actions: tuple[Action, ...]) -> tuple:
    """One fixed-width row per candidate, derived solely from the player's view."""
    units = {u["id"]: u for u in state["units"]}
    totals = [[0, 0], [0, 0]]
    ready = 0
    for u in units.values():
        if u["location"] != BASE:
            totals[u["location"]][u["owner"]] += u["might"]
        ready += u["owner"] == seat and u["ready"]
    fight = state["showdown"]
    chain = bool(state["chain"])
    spells = {x["spell_id"]: x["owner"] for x in state["chain"] if x["kind"] == "spell"}
    player = state["players"][seat]
    exhausted = {uid for p in state["players"] for uid, (_, ready_rune) in zip(p["rune_ids"], p["runes"])
                 if uid is not None and not ready_rune}
    rows = []
    for a in actions:
        c = CARDS.get(a.card)
        u = units.get(a.extra[-1] if a.extra and a.card in ("Falling Star", "Icathian Rain") else a.target)
        there = a.destination is not None and a.destination != BASE
        control = state["fields"][a.destination]["controller"] if there else None
        friendly, enemy = (u is not None and u["owner"] == s for s in (seat, 1 - seat))
        gear = None
        if a.card in ("Salvage", "Fading Memories") and a.target is not None and not u:
            for owner, pl in enumerate(state["players"]):
                gear = next((g for g in pl["gear"] if g["id"] == a.target), None)
                if gear:
                    friendly, enemy = owner == seat, owner != seat
                    break
        cards = [CARDS[n] for n in a.cards] if a.kind == "mulligan" else []
        intent = (int(a.card in _SUPPORT) - int(a.card in _REMOVAL)) * (int(friendly) - int(enemy))
        if a.card == "Fading Memories" and (u or gear or {}).get("temporary"):
            intent = 0
        last = units.get(a.extra[-1]) if a.extra else u
        hits = (a.target, *a.extra)
        hit_size = {"Falling Star": 3, "Icathian Rain": 2}.get(a.card, 0)
        if hit_size and last:
            intent = 1 if last["owner"] != seat else -1
        movement = a.kind in ("move", "join")
        rune_choice = a.kind in ("select_rune", "target") and a.rune_uid is not None
        values = (
            1, *((a.kind == kind or kind == "play" and a.kind in ("aim", "free_play")) for kind in KINDS),
            c is not None and c.type == CardType.UNIT,
            c is not None and c.type == CardType.SPELL,
            c is not None and c.type == CardType.GEAR,
            a.source == "champion", a.source == "hidden", a.accelerate,
            a.cost.energy / 10, a.cost.power / 3, a.cost.any_power,
            c.might / 10 if c else 0, DRAW.get(a.card, 0) / 4, DAMAGE.get(a.card, 0) / 6,
            u is not None or gear is not None, friendly, enemy, (u or gear)["ready"] if u or gear else 0,
            u["might"] / 10 if u else 0, u["damage"] / 10 if u else 0,
            u is not None and u["name"] in TANK, u is not None and u["location"] != BASE,
            bool(u and fight and u["location"] == fight["field"]), enemy and a.card in DAMAGE,
            a.destination == BASE, there and control is None, there and control == seat,
            there and control == 1 - seat, totals[a.destination][seat] / 10 if there else 0,
            totals[a.destination][1 - seat] / 10 if there else 0,
            len(state["moving"]) / 5 if a.kind == "commit" else 0,
            a.kind == "play" and bool(fight), a.kind == "play" and chain,
            a.kind == "pass" and chain,
            bool(a.kind == "pass" and fight and fight["attacker"] == seat),
            ready / 5 if a.kind == "end" else 0,
            len(cards) / 2, sum(x.energy_cost for x in cards) / 10,
            sum(x.type == CardType.UNIT for x in cards) / 2,
            a.rune_uid in exhausted, a.rune_uid is not None and a.rune_uid in player["rune_ids"],
            bool(u and u["stunned"]), bool(u and u["buff"]),
            spells.get(a.counter_target) == 1 - seat, spells.get(a.counter_target) == seat,
            bool(u and u["ganking"]), player["confront"] and c is not None and c.type == CardType.UNIT,
            intent, a.kind == "save", a.kind == "decline",
            bool(hit_size and last and last["damage"] + hit_size * hits[:-1].count(last["id"]) >= last["might"]),
            rune_choice and a.rune_uid in player["rune_ids"] and a.rune_uid in exhausted,
            rune_choice and a.rune_uid not in player["rune_ids"] and a.rune_uid in exhausted,
            a.cost.any_power / 6 if a.kind == "pay" else 0,
            movement and there and control is None,
            bool(movement and u and u["location"] != BASE and sum(
                v["owner"] == seat and v["location"] == u["location"] for v in units.values()
            ) == 1),
            there and totals[a.destination][1 - seat] > 0,
        )
        rows.append(tuple(map(float, values)))
    return tuple(rows)


class RiftboundEnv:
    """A two-seat, partially observed environment with sparse zero-sum rewards.

    This is a multi-agent API. The next observation belongs to its named
    player, not necessarily the previous player or that player's opponent.
    """

    def __init__(self, decks: tuple[str | Path | Deck, str | Path | Deck] = ("annie", "kaisa"),
                 max_steps: int = 3000, *, manual_add: bool = False, debug: bool = False):
        if type(max_steps) is not int or max_steps <= 0:
            raise ValueError("max_steps must be a positive integer")
        self.decks = tuple(d if isinstance(d, Deck) else load_deck(d) for d in decks)
        self.max_steps = max_steps
        self.manual_add = manual_add
        self.debug = debug
        self.game: Duel | None = None
        self.steps = 0

    def reset(self, seed: int | None = None) -> dict:
        self.game = Duel(self.decks, seed, manual_add=self.manual_add)
        self.steps = 0
        return self.observe()

    def _menu(self) -> tuple[Action, ...]:
        if self.game is None:
            raise RuntimeError("Call reset() first")
        if self.steps >= self.max_steps or self.game.winner is not None:
            return ()
        actions = self.game.legal_actions()
        if not actions:
            raise RuntimeError(f"No decision in nonterminal phase {self.game.phase}")
        return actions

    def action_mask(self, width: int) -> tuple[bool, ...]:
        """For padded batches. Never drop a legal action to fit a fixed width."""
        count = len(self._menu())
        if type(width) is not int or width < count:
            raise ValueError(f"Mask needs room for all {count} legal actions")
        return (True,) * count + (False,) * (width - count)

    def observe(self) -> dict:
        actions = self._menu()
        if self.debug:
            self.game.check_invariants()
        seat = self.game.actor if actions else None
        view = _view(self.game, seat)
        return {
            "player": seat, "turn": self.game.turn, "state": view,
            "actions": tuple(map(_describe, actions)),
            "features": _features(view, seat, actions) if actions else (),
        }

    def step(self, index: int) -> tuple[dict, tuple[float, float], bool, bool, dict]:
        actions = self._menu()
        if not actions:
            raise RuntimeError("Episode has ended. Call reset() to play again")
        if isinstance(index, bool):
            raise ValueError("Expected an integer action index")
        try:
            index = integer_index(index)
        except TypeError as exc:
            raise ValueError("Expected an integer action index") from exc
        if not 0 <= index < len(actions):
            raise ValueError(f"Action index must be in [0, {len(actions)})")
        self.game._execute(actions[index])
        self.steps += 1
        winner = self.game.winner
        terminated = winner is not None
        truncated = not terminated and self.steps >= self.max_steps
        rewards = (0.0, 0.0) if not terminated else (
            (1.0, -1.0) if winner == 0 else (-1.0, 1.0)
        )
        info = {"winner": winner, "points": tuple(p.points for p in self.game.players),
                "steps": self.steps, "events": tuple(e.copy() for e in self.game.events)}
        return self.observe(), rewards, terminated, truncated, info


class EconomyEnv(RiftboundEnv):
    """Opt in to shaped returns. A conditional credit goes live only at victory."""

    def __init__(self, *args, config=None, **kwargs):
        from .rewards import load_config

        super().__init__(*args, **kwargs)
        self.weights = load_config(config)

    def reset(self, seed=None):
        from .rewards import Ledger, RewardStream

        obs = super().reset(seed)
        self.ledger = Ledger(obs["state"])
        self.stream = RewardStream(self.weights)
        return obs

    def step(self, index):
        obs, _, done, truncated, info = super().step(index)
        pair = self.ledger.step(obs["state"], info["events"])
        info["reward_units"] = tuple(d.copy() for d in pair)
        info["confirmed_setup"] = self.ledger.confirmed
        return obs, self.stream.step(pair), done, truncated, info

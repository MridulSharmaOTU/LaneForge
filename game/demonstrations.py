"""Import reviewed decisions using the same private observations and legal menus as play."""

import argparse
from collections import Counter, deque
from collections.abc import Iterator
import json
from pathlib import Path

from .card_catalog import CardType
from .decks import CARDS, DECK_ALIASES, Deck
from .env import RiftboundEnv
from .rules import HIDDEN, TOKENS
from .state import BASE, Permanent, Rune, Showdown


SPLITS = ("train", "validation", "test")
_METADATA = "origin event source match_id game_id players split"
Sample = tuple[dict, int]


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _object(obj, required, optional=""):
    _require(isinstance(obj, dict), "expected an object")
    missing = set(required.split()) - obj.keys()
    unknown = obj.keys() - set((required + " " + optional).split())
    _require(not missing, f"missing keys {sorted(missing)}")
    _require(not unknown, f"unknown keys {sorted(unknown)}")
    return obj


def _array(value, size=None):
    _require(isinstance(value, list), "expected an array")
    _require(size is None or len(value) == size, f"expected {size} entries")
    return value


def _text(value):
    _require(isinstance(value, str) and value and value == value.strip(),
             "expected nonempty text without leading or trailing spaces")
    return value


def _number(value, low=0, high=None):
    _require(type(value) is int and (low is None or value >= low) and (high is None or value <= high),
             f"integer out of range: {value!r}")
    return value


def _flag(value):
    _require(type(value) is bool, "expected a boolean")
    return value


def _names(items):
    return [_text(name) for name in _array(items)]


def _deck(value):
    # Never interpret a string from the dataset as a local path.
    if isinstance(value, str):
        _require(value in DECK_ALIASES, f"unknown deck alias {value!r}")
        return value
    _object(value, "legend champion main runes battlefields")
    return Deck(_text(value["legend"]), _text(value["champion"]),
                tuple(_names(value["main"])), tuple(_names(value["runes"])),
                tuple(_names(value["battlefields"])), fixed=True)


def _environment(decks):
    return RiftboundEnv(tuple(_deck(d) for d in _array(decks, 2)), debug=True)


def _choice(obs, decision):
    player = _number(decision["player"], 0, 1)
    _require(player == obs["player"], "wrong player or game already over")
    choice = decision["action"]
    _require(isinstance(choice, dict) and "kind" in choice, "action object requires kind")
    # Canonical JSON handles tuple/list conversion without confusing true with 1.
    expected = json.dumps(choice, sort_keys=True)
    matches = [i for i, a in enumerate(obs["actions"])
               if json.dumps({k: a[k] for k in choice if k in a}, sort_keys=True) == expected]
    _require(matches, f"illegal action {choice!r}")
    _require(len(matches) == 1, f"ambiguous action {choice!r}, specify more fields")
    return matches[0]


class _Shuffles:
    """Consume recorded random outcomes, including unordered mulligan returns."""

    def __init__(self, orders):
        self.orders = deque(_names(order) for order in _array(orders))

    def shuffle(self, cards):
        if len(set(cards)) < 2:
            return
        _require(self.orders, "missing shuffle outcome")
        order = self.orders.popleft()
        _require(Counter(cards) == Counter(order), "wrong cards in shuffle outcome")
        cards[:] = reversed(order)


def _trace(env, row):
    obs = env.reset(_number(row.get("seed", 0)))
    if "orders" in row:
        for deck, p, order in zip(env.decks, env.game.players, _array(row["orders"], 2)):
            _object(order, "main runes")
            main, runes = _names(order["main"]), _names(order["runes"])
            _require(Counter(main) == Counter(deck.main) and Counter(runes) == Counter(deck.runes),
                     "initial order differs from deck")
            p.hand, p.deck, p.rune_deck = main[:4], main[4:][::-1], runes[::-1]
        env.game.rng = _Shuffles(row.get("shuffles", []))
        obs = env.observe()
    for step, decision in enumerate(_array(row["actions"]), 1):
        try:
            _object(decision, "player action", "at")
            if "at" in decision:
                _text(decision["at"])
            index = _choice(obs, decision)
            yield obs, index
            obs, _, _, truncated, _ = env.step(index)
            _require(not truncated, "trace exceeds decision limit")
        except ValueError as exc:
            raise ValueError(f"step {step}: {exc}") from exc
    if "orders" in row:
        _require(not env.game.rng.orders, "extra shuffle outcomes")
    _require(env.game.winner is not None, "incomplete game, use positions for clips")
    _require(env.game.winner == _number(row["winner"], 0, 1), "recorded winner differs")


def _seat(game, seat, data, ids):
    """Rebuild a *single* decision, never advance the partial position."""
    mine = seat == game.actor
    _object(data, "points runes " + ("hand" if mine else "hand_size"),
            "trash units gear hidden champion legend_ready scored played confront energy power")
    p, deck = game.players[seat], game.decks[seat]
    p.points = _number(data["points"])
    p.legend_ready = _flag(data.get("legend_ready", True))
    p.confront = _flag(data.get("confront", False))
    p.played = _number(data.get("played", 0))
    p.scored = {_number(i, 0, 1) for i in _array(data.get("scored", []))}
    p.energy = _number(data.get("energy", 0))
    power = _object(data.get("power", {}), "", "Body Calm Chaos Fury Mind Order Spell Any")
    p.power = Counter({d: _number(n) for d, n in power.items()})
    p.rune_deck = list(deck.runes)
    for pair in _array(data["runes"]):
        domain, ready = _array(pair, 2)
        name = _text(domain) + " Rune"
        _require(name in p.rune_deck, f"unavailable rune {name}")
        p.rune_deck.remove(name)
        p.runes.append(Rune(domain, _flag(ready), game.next_rune_id))
        game.next_rune_id += 1

    p.deck = list(deck.main)
    if not _flag(data.get("champion", True)):
        p.deck.append(deck.champion)
        p.champion = None
    p.trash = _names(data.get("trash", []))
    p.hand = _names(data["hand"]) if mine else []
    used = p.trash + p.hand
    for zone, category in (("units", CardType.UNIT), ("gear", CardType.GEAR)):
        for obj in _array(data.get(zone, [])):
            unit = category == CardType.UNIT
            _object(obj, "id name ready", "location damage modifier assault buff stunned gained_ganking"
                    if unit else "")
            uid, name = _number(obj["id"], 1), _text(obj["name"])
            _require(uid not in ids, "duplicate permanent id")
            ids.add(uid)
            _require(name in CARDS and CARDS[name].type == category, f"wrong card in {zone}")
            if name not in TOKENS:
                used.append(name)
            perm = Permanent(uid, name, seat, ready=_flag(obj["ready"]))
            if unit:
                perm.location = _number(obj.get("location", BASE), BASE, 1)
                perm.damage = _number(obj.get("damage", 0))
                perm.modifier = _number(obj.get("modifier", 0), None)
                perm.assault = _number(obj.get("assault", 0))
                perm.buff = _flag(obj.get("buff", False))
                perm.stunned = _flag(obj.get("stunned", False))
                perm.gained_ganking = _flag(obj.get("gained_ganking", False))
                game.units[uid] = perm
            else:
                p.gear[uid] = perm
    for name in used:
        _require(name in p.deck, f"unavailable card {name}")
        p.deck.remove(name)
    for back in _array(data.get("hidden", [])):
        _object(back, "field turn" + (" name" if mine else ""))
        i = _number(back["field"], 0, 1)
        field = game.fields[i]
        _require(any(u.location == i and u.owner == seat for u in game.units.values()),
                 "missing unit at field with hidden card")
        _require(len(field.hidden) < 1 + int(field.name == "Bandle Tree"), "too many hidden cards")
        name = back.get("name") if mine else next((n for n in p.deck if n in HIDDEN), None)
        _require(name in p.deck and name in HIDDEN, "unavailable hidden card")
        p.deck.remove(name)
        field.hidden.append((name, _number(back["turn"], 1, game.turn)))
    if not mine:
        # Only the count is observed. Reserve arbitrary unseen slots for conservation.
        size = _number(data["hand_size"], 0, len(p.deck))
        p.hand, p.deck = p.deck[:size], p.deck[size:]


def _position(env, position):
    _object(position, "player turn seats", "action at showdown")
    env.reset(0)
    game = env.game
    game.turn = _number(position["turn"], 1)
    game.turn_player = (game.turn - 1) % 2
    game.turn_phase = "main"
    game.actor = _number(position["player"], 0, 1)
    ids = set()
    for seat, data in enumerate(_array(position["seats"], 2)):
        _seat(game, seat, data, ids)
    game.next_id = max(ids, default=0) + 1
    _require(not game._won(), "game already over")
    if "showdown" in position:
        fight = _object(position["showdown"], "field attacker passes")
        field = _number(fight["field"], 0, 1)
        attacker = _number(fight["attacker"], 0, 1)
        owners = {u.owner for u in game.units.values() if u.location == field}
        _require(attacker in owners, "showdown missing attacker")
        game.showdown = Showdown(field, attacker, len(owners) == 2, game.actor,
                                 passes=_number(fight["passes"], 0, 1))
    else:
        _require(game.actor == game.turn_player, "wrong main phase player")
    for i, field in enumerate(game.fields):
        owners = {u.owner for u in game.units.values() if u.location == i}
        if game.showdown and game.showdown.field == i:
            owners.discard(game.showdown.attacker)
        _require(len(owners) <= 1, "contested field outside showdown")
        field.controller = next(iter(owners), None)
    for seat, data in enumerate(position["seats"]):
        for back in data.get("hidden", []):
            _require(game.fields[back["field"]].controller == seat, "hidden card at uncontrolled field")
    _require(not game._lethals(), "lethal unit awaiting cleanup")
    return env.observe()


def choices_for_position(decks, position) -> tuple[dict, ...]:
    """Show the legal menu while transcribing a decision, before labeling it."""
    return _position(_environment(decks), position)["actions"]


def _positions(env, row):
    seen = set()
    for position in _array(row["positions"]):
        _require(isinstance(position, dict) and "at" in position, "missing position locator")
        at = _text(position["at"])
        _require(at not in seen, f"duplicate position {at}")
        seen.add(at)
        if "skip" in position:
            _object(position, "at skip")
            _text(position["skip"])
            continue
        try:
            _require("action" in position, "missing action")
            obs = _position(env, position)
            yield obs, _choice(obs, position)
        except ValueError as exc:
            raise ValueError(f"position {at}: {exc}") from exc
    _require(seen, "empty positions")


def _unique(pairs):
    data = {}
    for key, value in pairs:
        _require(key not in data, f"duplicate key {key!r}")
        data[key] = value
    return data


def _games(path):
    matches, seen = {}, set()
    with Path(path).open(encoding="utf-8-sig") as stream:
        for line, raw in enumerate(stream, 1):
            if not raw.strip():
                continue
            try:
                row = json.loads(raw, object_pairs_hook=_unique)
                _require(isinstance(row, dict), "expected a game object")
                mode = "positions" if "positions" in row else "trace"
                if mode == "positions":
                    _object(row, _METADATA + " decks positions")
                elif "seed" in row:
                    _object(row, _METADATA + " decks seed actions winner")
                    _require(row["origin"] == "synthetic", "seeded traces must be synthetic")
                else:
                    _object(row, _METADATA + " decks orders actions winner", "shuffles")
                meta = {key: row[key] for key in _METADATA.split()}
                for key, value in meta.items():
                    if key != "players":
                        _text(value)
                players = _names(_array(row["players"], 2))
                _require(players[0] != players[1], "two distinct players required")
                _require(row["origin"] in ("pro_vs_pro", "synthetic"), "invalid origin")
                _require(row["split"] in SPLITS, "invalid split")
                match = row["match_id"]
                signature = (row["split"], row["origin"], row["event"], sorted(players))
                _require(matches.setdefault(match, signature) == signature,
                         "match changed split, origin, event or players")
                key = (match, row["game_id"])
                _require(key not in seen, "duplicate game")
                seen.add(key)
                env = _environment(row["decks"])
                stream_choices = _trace(env, row) if mode == "trace" else _positions(env, row)
                samples, forced = [], 0
                for obs, index in stream_choices:
                    if len(obs["actions"]) == 1:
                        forced += 1
                    else:
                        samples.append((obs, index))
                skipped = sum("skip" in pos for pos in row.get("positions", []))
                yield dict(meta, mode=mode, samples=len(samples), forced=forced, skipped=skipped), samples
            except (ValueError, AssertionError) as exc:
                raise ValueError(f"{path}:{line}: {str(exc) or 'invalid board state'}") from exc
    _require(seen, "empty dataset")


def inspect_demonstrations(path: str | Path) -> dict:
    """Validate every row and report provenance without hands or deck orders."""
    games = [meta for meta, _ in _games(path)]
    counts = {split: sum(g["samples"] for g in games if g["split"] == split
                         and g["origin"] == "pro_vs_pro") for split in SPLITS}
    return {"pro_samples": counts, "matches": len({g["match_id"] for g in games}), "games": games}


def load_demonstrations(path: str | Path, *, split: str = "train",
                        include_synthetic: bool = False) -> Iterator[Sample]:
    """Validate the whole file before yielding any selected, non-forced decisions."""
    _require(split in SPLITS, "invalid split")
    _flag(include_synthetic)
    selected = [samples for meta, samples in _games(path)
                if meta["split"] == split and (include_synthetic or meta["origin"] == "pro_vs_pro")]
    for samples in selected:
        yield from samples


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--model", type=Path, help="Score action agreement of a frozen deep policy")
    parser.add_argument("--split", choices=SPLITS, default="validation")
    parser.add_argument("--include-synthetic", action="store_true")
    args = parser.parse_args()
    try:
        report = inspect_demonstrations(args.path)
        if args.model:
            from .deep import DeepPolicy, agreement, labeled
            model = DeepPolicy.load(args.model)
            samples = labeled(model, load_demonstrations(
                args.path, split=args.split, include_synthetic=args.include_synthetic))
            report["agreement"] = dict(split=args.split, include_synthetic=args.include_synthetic,
                                       **agreement(model, samples))
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError) as error:
        parser.error(str(error))

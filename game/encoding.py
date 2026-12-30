"""Encode only the acting player's information. Strategic estimates are fallible."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .decks import DECK_ALIASES, load_deck
from .env import FEATURE_NAMES
from .policy import Policy
from .rules import DAMAGE
from .state import BASE


DECKS = tuple(load_deck(d) for d in DECK_ALIASES)
LEGENDS = tuple(d.legend for d in DECKS)
VOCAB = sorted({n for d in DECKS for n in (d.champion, *d.main, d.legend)})
CARD = {n: i for i, n in enumerate(VOCAB)}
FIELDS = tuple(sorted({d.battlefields[0] for d in DECKS}))
DOMAINS = ("Body", "Calm", "Chaos", "Fury", "Mind", "Order")
# Features per side, shared game context, and the actor's private hand.
STATE = 2 * (len(LEGENDS) + 16) + 8 + len(VOCAB)
EXTRA = ("pay", "target", "winning_route", "new_score", "uncontested", "favorable_attack",
         "outmatched", "reinforce", "critical_defense", "enemy_damage", "kill_might",
         "all_removed", "swing", "waste", "no_effect", "lost_field", "draw_instead",
         "passing_win", "immediate_end_risk", "threatened_field", "group_might",
         "draw", "channel", "discard", "free_play", "aim", "own_legend", "other_legend",
         "first_field", "second_field", "from_first", "from_second", "extra_count",
         "extra_might", "extra_ready", "extra_enemy", "extra_first", "extra_second",
         "target_ally_challenge", "enemy_field_danger", *FIELDS, *DOMAINS)
TARGET = len(FEATURE_NAMES) + len(EXTRA) + len(VOCAB)
ACTION = TARGET + len(VOCAB)
MODELS = Path(__file__).resolve().parents[1] / "examples/models"


def prior_weights():
    return np.array([Policy.load(MODELS / f"{name}.json").weights for name in DECK_ALIASES])


@dataclass
class Menu:
    state: np.ndarray
    actions: np.ndarray
    prior: np.ndarray


def _context(obs):
    state = obs["state"]
    seat = obs["player"]
    fight = state["showdown"]
    goal = state["goal"]
    rows = np.zeros(STATE)
    fields, units = state["fields"], state["units"]
    start = 0
    for s in (seat, 1 - seat):
        p = state["players"][s]
        own = [u for u in units if u["owner"] == s]
        left = goal - p["points"]
        control = sum(f["controller"] == s for f in fields)
        features = (
            *(p["legend"] == name for name in LEGENDS),
            p["points"] / goal, left == 1, left == 2, control / 2, control >= left,
            len(p["scored"]) / 2, p["hand_size"] / 6, p["deck_size"] / 40,
            len(p["runes"]) / 12, (p["energy"] + sum(r for _, r in p["runes"])) / 10,
            p["legend_ready"], len(p["gear"]) / 4, bool(p["champion"]),
            sum(u["might"] for u in own) / 24, sum(u["ready"] for u in own) / 4,
            sum(u["might"] for u in own if u["location"] != BASE) / 16,
        )
        rows[start:start + len(features)] = features
        start += len(features)
    rows[start:start + 8] = (obs["turn"] / 24, state["turn_player"] == seat, (goal - 8) / 2,
                             bool(fight), bool(fight and fight["combat"]),
                             bool(fight and fight["attacker"] == seat), bool(state["chain"]),
                             sum(f["controller"] is None for f in fields) / 2)
    for name in state["players"][seat]["hand"]:
        if name in CARD:
            rows[start + 8 + CARD[name]] += 1
    return rows


def encode(obs, weights):
    """Base logits are frozen deck models plus transparent soft tactical preferences.

    No branch search, history ID, deck order or opponent response is available.
    Treat a winning conquest as a threat even if the opponent may answer it.
    """
    seat, st = obs["player"], obs["state"]
    friend, foe = st["players"][seat], st["players"][1 - seat]
    fields, fight = st["fields"], st["showdown"]
    units = {u["id"]: u for u in st["units"]}
    own, enemy = {}, {}
    for u in units.values():
        side = own if u["owner"] == seat else enemy
        side.setdefault(u["location"], []).append(u)
    one = friend["points"] == st["goal"] - 1
    risk = foe["points"] + sum(f["controller"] == 1 - seat for f in fields) >= st["goal"]
    scored = friend["scored"]
    actions = np.zeros((len(obs["actions"]), ACTION))
    base = len(FEATURE_NAMES)
    actions[:, :base] = obs["features"]
    if friend["legend"] in LEGENDS:
        prior = actions[:, :base] @ weights[LEGENDS.index(friend["legend"])]
    else:
        prior = actions[:, :base] @ weights.mean(axis=0)
    group = sum(units[i]["might"] for i in st["moving"])
    runes = {uid: r[0] for p in st["players"] for uid, r in zip(p["rune_ids"], p["runes"])}
    for i, a in enumerate(obs["actions"]):
        k, card = a["kind"], a.get("card")
        if card in CARD:
            actions[i, base + len(EXTRA) + CARD[card]] = 1
        u = units.get(a.get("target"))
        if k in ("mulligan", "target", "activate"):
            for name in a.get("cards", ()):
                if name in CARD:
                    actions[i, base + len(EXTRA) + CARD[name]] += 1
        secondary = [units[j] for j in a.get("extra", ()) if j in units]
        for name in ([u["name"]] if u else []) + [v["name"] for v in secondary]:
            if name in CARD:
                actions[i, TARGET + CARD[name]] += 1
        origin = u["location"] if u else None
        source = a.get("source")
        rune = runes.get(a.get("rune_uid"))
        dest = a.get("destination")
        movement = k in ("move", "join", "commit")
        if k == "commit":
            dest = st["destination"]
        passing = k == "pass" and fight and fight["attacker"] == seat and not st["chain"]
        if passing:
            dest = fight["field"]
        field = dest is not None and dest != BASE
        open_field = field and not enemy.get(dest)
        new = field and fields[dest]["controller"] != seat and dest not in scored
        can_win = bool(one and new and len(scored) == len(fields) - 1)
        winning = bool(can_win and open_field and (k in ("move", "commit") or passing))
        power = group + (u["might"] if u and k in ("move", "join") else 0)
        attack = movement and field and not open_field
        defenders = sum(v["might"] for v in enemy.get(dest, ()))
        favorable = attack and power > defenders
        leaving = bool(movement and u and u["location"] != BASE and len(own[u["location"]]) == 1)
        critical = field and risk and fields[dest]["controller"] == 1 - seat
        # Estimate damage from current public Might and already queued buffs.
        # No simulated opponent hands or resolutions enter the actor.
        paid = a.get("cost", {}).get("any_power", 0)
        amount = DAMAGE.get(card, 0)
        if k == "target" and card == "Yasuo, Remorseful" and st["pending"]:
            source = st["pending"][0][2]
            if source in units:
                amount = units[source]["might"] + sum(
                    n == "Mask of Foresight" and uid == source for n, _, uid, _ in st["pending"][1:]
                )
        hits = []
        if k == "pay" and card == "Bullet Time":
            hits = enemy.get(dest, [])
            amount = paid
        elif amount and u and u["owner"] != seat:
            hits = [u]
        useful = kills = over = 0
        all_removed = swing = False
        if hits:
            location = hits[0]["location"]
            bonus = int(location != BASE and fields[location]["name"] == "Void Gate")
            health = [max(0, v["might"] - v["damage"]) for v in hits]
            actual = amount + bonus if amount else 0
            useful = sum(min(actual, h) for h in health)
            kills = sum(v["might"] for v, h in zip(hits, health) if actual >= h)
            over = max(0, actual - max(health))
            all_removed = actual >= max(health) and len(hits) == len(enemy[location])
            if fight and fight["combat"] and location == fight["field"]:
                mine = sum(v["might"] for v in own.get(location, ()))
                mine += sum(n == "Mask of Foresight" and uid in units and
                            units[uid]["owner"] == seat and units[uid]["location"] == location
                            for n, _, uid, _ in st["pending"])
                theirs = sum(v["might"] for v in enemy[location])
                swing = theirs >= mine > theirs - kills
        wasted = k == "pay" and not hits and paid > 0
        actions[i, base:base + len(EXTRA)] = (
            k == "pay", k == "target", winning, new, open_field, favorable,
            attack and power < defenders, movement and field and fields[dest]["controller"] == seat,
            critical, useful / 8, kills / 8, all_removed, swing, over / 4, wasted,
            leaving, one and new and not can_win, winning and bool(passing),
            risk and k == "end", critical and all_removed, power / 10,
            k == "draw", k == "channel", k == "discard", k == "free_play", k == "aim",
            source == f"legend:{seat}", source == f"legend:{1-seat}",
            dest == 0, dest == 1, origin == 0, origin == 1, len(secondary) / 3,
            sum(v["might"] for v in secondary) / 12, sum(v["ready"] for v in secondary),
            sum(v["owner"] != seat for v in secondary),
            sum(v["location"] == 0 for v in secondary), sum(v["location"] == 1 for v in secondary),
            bool(card == "Challenge" and u and secondary and u["might"] > secondary[0]["might"]),
            defenders / 10, *(field and fields[dest]["name"] == n for n in FIELDS),
            *(rune == domain for domain in DOMAINS),
        )
        # Intentional starting biases. Measure these separately from RL.
        prior[i] += (6 * winning + 0.55 * favorable + 0.45 * new * movement
                     + 1.4 * critical * attack + 2.5 * swing + 0.3 * kills)
        if k == "pay":
            # The old linear policy suppresses all large X costs. Replace its
            # payment ranking with a prior for useful damage, including X=0.
            prior[i] = (0.16 * useful + 0.25 * kills + 1.2 * all_removed
                        + 4 * critical * all_removed - 0.18 * paid - 2.5 * over - 5 * wasted)
    return Menu(_context(obs), actions, prior)

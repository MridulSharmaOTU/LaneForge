"""Public-information BO3 policy and position estimates. NumPy inference in CPU workers."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .decks import SUPPORTED
from .deep import DeepPolicy, SCHEMA as LEGACY_SCHEMA
from .encoding import ACTION, DOMAINS, STATE, encode
from .env import KINDS
from .rules import TOKENS

# Add a new residual policy on top of a frozen BO1 policy. Never reinterpret a
# column in an old checkpoint just because a new card has been implemented.
NAMES = tuple(sorted(SUPPORTED | TOKENS))
INDEX = {name: i for i, name in enumerate(NAMES)}
PHASES = ("battlefield", "start", "board_in", "board_out", "play")
ACTIONS = tuple(dict.fromkeys((*KINDS, "first", "second", "battlefield", "board_in", "board_out",
                               "board_done", "draw", "channel", "free_play", "discard", "aim",
                               "decline", "target", "save", "pay", "spend_buff", "recycle_rune",
                               "kill_gear", "stun")))
# An identity can occupy several slots. Prior sightings represent presence,
# never an assertion that the opponent still holds that particular copy.
SLOTS = ("self", "foe", "own_fields", "used_enemy", "reserve", "added", "removed",
         "prior_enemy", "seen_enemy", "my_hand", "my_trash", "enemy_trash",
         "my_base", "my_field", "my_away", "enemy_base", "enemy_field", "enemy_away",
         "my_chain", "enemy_chain", "hidden", "revealed", "first_card",
         "my_main", "last_game_enemy", "top_targets", "my_banished", "enemy_banished",
         "last_enemy_hand")
SLOT = {name: STATE + 128 + i * len(NAMES) for i, name in enumerate(SLOTS)}
NX = STATE + 128 + len(SLOTS) * len(NAMES)
CONTEXT = ACTION + len(ACTIONS)
CARD_ACTION = CONTEXT + 26
NA = CARD_ACTION + 3 * len(NAMES)
WIDTH = 96
SCHEMA = ("phase2.1", *LEGACY_SCHEMA, *NAMES, *SLOTS, *ACTIONS, str(NX), str(NA))
BASE = Path(__file__).resolve().parents[1] / "learning/hold-v2/policy.npz"


def _targets(item, uid):
    # Buff costs are not targets.
    return (uid == item["target"] or
            (item["name"] not in ("Meditation", "Call to Glory") and uid in item["extra"]))


def position(obs, legacy):
    """All features come from observe(), without access to the simulator."""
    x = np.zeros(NX, dtype=np.float32)
    p = obs["player"]
    other = 1 - p

    def put(slot, name, amount=1.):
        j = INDEX.get(name)
        if j is not None:
            x[SLOT[slot] + j] += amount

    for s, slot in ((p, "self"), (other, "foe")):
        put(slot, obs["legends"][s])
        put(slot, obs["champions"][s])
        put(slot, obs["fields"][s])
    for slot, names in (("own_fields", obs["available"]), ("reserve", obs["reserve"]),
                        ("added", obs["added"]), ("removed", obs["removed"]),
                        ("prior_enemy", obs["prior_seen"][other]), ("seen_enemy", obs["seen"][other])):
        for name in names:
            put(slot, name)
    for g in obs["history"]:
        put("used_enemy", g.fields[other])
    if obs["history"]:
        for name in {name for _, seat, _, name in obs["history"][-1].reveals if seat == other}:
            put("last_game_enemy", name)
    for name in obs["main"]:
        put("my_main", name, 1/3)
    z = x[STATE:STATE + 128]
    z[PHASES.index(obs["phase"])] = 1
    z[5:13] = (obs["score"][p], obs["score"][other], obs["number"]/3,
               obs["starter"] == p, obs["starter"] == other, obs["chooser"] == p,
               len(obs["added"])/8, len(obs["removed"])/8)
    if legacy is None:
        return x

    x[:STATE] = legacy.state
    duel = obs["duel"]
    s = duel["player"]
    revealed = obs["last_hand_reveals"][other]
    if revealed is not None:
        when, cards = revealed
        for name in cards:
            put("last_enemy_hand", name, 1 / (1 + duel["turn"] - when))
    state = duel["state"]
    fight = state["showdown"]
    z[13:24] = (state["phase"] == "mulligan", state["phase"] == "main",
                state["phase"] == "chain", state["phase"] == "assign",
                state["phase"] == "showdown", state.get("prevent_damage", False),
                state.get("extra_turns", ()).count(s), state.get("extra_turns", ()).count(1-s),
                state["passed_priority"], len(state["chain"])/5, len(duel["actions"])/20)
    for i, player in enumerate(state["players"]):
        me = i == s
        j = 24 if me else 44
        for domain, ready in player["runes"]:
            z[j + DOMAINS.index(domain)] += ready / 6
            z[j + 6 + DOMAINS.index(domain)] += 1 / 6
        z[j+12:j+20] = (sum(player["power"].values())/4, player["energy"]/10,
                        player["confront"], player["played"]/5, len(player["trash"])/20,
                        player["points"]/10, int(player["champion"] is not None),
                        state["turn_player"] == i)
        for name in player["trash"]:
            put("my_trash" if me else "enemy_trash", name)
        for name in player["banishment"]:
            put("my_banished" if me else "enemy_banished", name)
        for gear in player["gear"]:
            put("my_base" if me else "enemy_base", gear["name"])
        for name in (player["hand"] or ()) if me else ():
            put("my_hand", name)
    for u in state["units"]:
        side = int(u["owner"] != s)
        loc = 0 if u["location"] == -1 else (1 if u["location"] == s else 2)
        put(SLOTS[12 + side * 3 + loc], u["name"])
        j = 64 + (side * 3 + loc) * 8
        z[j:j+8] += (u["might"]/10, u["damage"]/10, u["ready"], u["stunned"],
                     u["buff"], u["ganking"], u.get("temporary", False), 1)
    for i, f in enumerate(state["fields"]):
        j = 112 if i == s else 120
        z[j:j+8] = (f["controller"] == s, f["controller"] == 1-s,
                     len(f["hidden"]), i in state["players"][s]["scored"],
                     i in state["players"][1-s]["scored"], bool(fight and fight["field"] == i),
                     s in f.get("dreamed", ()), 1-s in f.get("dreamed", ()))
        if f["controller"] == s:
            for name, _ in f["hidden"]:
                put("hidden", name)
    for item in state["chain"]:
        put("my_chain" if item["owner"] == s else "enemy_chain", item["name"])
    # Include the actor's private look ONLY at the decision where allowed.
    a = obs["actions"][0]
    if a.get("source") in ("The Candlelit Sanctum", "Stacked Deck", "Mindsplitter", "Sabotage"):
        for name in a.get("cards", ()):
            put("revealed", name)
    if state["chain"]:
        top = state["chain"][-1]
        put("first_card", top["name"])
        for u in state["units"]:
            if _targets(top, u["id"]):
                put("top_targets", u["name"])
    return x


@dataclass
class Decision:
    state: np.ndarray
    actions: np.ndarray
    prior: np.ndarray
    probabilities: np.ndarray
    win: np.ndarray  # game, match from acting player's perspective


class Model:
    """An independent actor correction and two binary outcome heads."""

    def __init__(self, base=None, seed=404):
        self.base = base if base is not None else DeepPolicy.load(BASE)
        rng = np.random.default_rng(seed)
        def init(n, k, scale):
            return rng.normal(0., scale, (n, k)).astype(np.float32)
        self.params = dict(x=init(NX, WIDTH, .065), xb=np.zeros(WIDTH, np.float32),
                           a=init(NA, WIDTH, .14), h=init(WIDTH, WIDTH, WIDTH**-.5),
                           hb=np.zeros(WIDTH, np.float32), actor=np.zeros((WIDTH, 1), np.float32),
                           v=init(WIDTH, WIDTH, WIDTH**-.5), vb=np.zeros(WIDTH, np.float32),
                           heads=np.zeros((WIDTH, 2), np.float32), bias=np.zeros(2, np.float32))

    def encode(self, obs):
        duel = obs["duel"]
        legacy = encode(duel, self.base.prior) if duel is not None else None
        x = position(obs, legacy)
        actions = obs["actions"]
        a = np.zeros((len(actions), NA), dtype=np.float32)
        priors = np.zeros(len(actions), dtype=np.float32)
        units = {}
        chain = ()
        runes = {}
        if legacy is not None:
            a[:, :ACTION] = legacy.actions
            if len(actions) > 1:
                scores, _, _ = self.base._forward(legacy.state, legacy.actions, legacy.prior, None)
                priors[:] = scores
            state = duel["state"]
            units = {u["id"]: u for u in state["units"]}
            units.update({g["id"]: g for pl in state["players"] for g in pl["gear"]})
            chain = state["chain"]
            runes = {uid: ready for pl in state["players"]
                     for uid, (_, ready) in zip(pl["rune_ids"], pl["runes"]) if uid is not None}
        for i, act in enumerate(actions):
            kind = act["kind"]
            if kind in ACTIONS:
                a[i, ACTION + ACTIONS.index(kind)] = 1
            name = act.get("card")
            if name in INDEX:
                a[i, CARD_ACTION + INDEX[name]] = 1
            for n in act.get("cards", ()):
                if n in INDEX:
                    a[i, CARD_ACTION + len(NAMES) + INDEX[n]] += 1
            target = act.get("target")
            for uid in (target, *act.get("extra", ())):
                if uid in units:
                    a[i, CARD_ACTION + 2*len(NAMES) + INDEX[units[uid]["name"]]] += 1
                    # Two otherwise identical units need not face the same threat.
                    for j, item in enumerate(chain):
                        if _targets(item, uid):
                            a[i, CONTEXT + int(item["owner"] != duel["player"])] += 1
                            if j == len(chain)-1:
                                a[i, CONTEXT + 2] = 1
            if target in units:
                u = units[target]
                a[i, CONTEXT+3:CONTEXT+7] = (u.get("temporary", False), u.get("modifier", 0)/5,
                                             u.get("extra_assault", 0)/5, u.get("buff", False))
            a[i, CONTEXT+7] = runes.get(act.get("rune_uid"), False)
            if act.get("counter_target") is not None:
                for j, item in enumerate(reversed(chain)):
                    if item["spell_id"] == act["counter_target"]:
                        a[i, CONTEXT+8:CONTEXT+10] = (1, j/5)
                        if item["name"] in INDEX:
                            a[i, CARD_ACTION + 2*len(NAMES) + INDEX[item["name"]]] += 1
            a[i, CARD_ACTION-16:CARD_ACTION-6] = (
                act.get("preferred", False), len(act.get("cards", ()))/3,
                act.get("source") == "return", act.get("source") == "hand",
                act.get("source") == "champion", act.get("source") == "hidden",
                act.get("destination") == -1, act.get("destination") == 0,
                act.get("destination") == 1, act.get("accelerate", False))
            if act.get("source") in DOMAINS:
                a[i, CARD_ACTION-6+DOMAINS.index(act["source"])] = 1
            if kind == "board_done":
                # A prior on exchange count only. No card-specific guide.
                priors[i] = .55 + .45 * len(obs["added"])
            elif kind == "first":
                priors[i] = .65
            elif kind == "battlefield":
                priors[i] = float(act["preferred"])
        return x, a, priors

    def predict(self, obs):
        x, a, priors = self.encode(obs)
        w = self.params
        # Small matrices dominate deal simulation. Gather only active input rows.
        nz = np.flatnonzero(x)
        shared = x[nz] @ w["x"][nz] + w["xb"]
        values = np.tanh(np.tanh(shared) @ w["v"] + w["vb"]) @ w["heads"] + w["bias"]
        win = 1 / (1 + np.exp(-np.clip(values, -50, 50)))
        action = np.tanh(a @ w["a"] + shared)
        residual = np.tanh(action @ w["h"] + w["hb"]) @ w["actor"]
        scores = priors + 5 * np.tanh(residual.ravel()/5)
        prob = np.exp(scores - scores.max())
        return Decision(x, a, priors, prob/prob.sum(), win)

    def arrays(self):
        return dict(schema=np.array(SCHEMA), prior=self.base.prior, **self.params,
                    **{"base_" + k: v for k, v in self.base.params.items()})

    @classmethod
    def from_arrays(cls, data):
        if tuple(data["schema"]) != SCHEMA:
            raise ValueError("Incompatible Phase 2 features")
        model = cls(DeepPolicy())
        for k, dest in model.arrays().items():
            if k == "schema":
                continue
            source = data[k]
            if source.shape != dest.shape or source.dtype != dest.dtype or not np.isfinite(source).all():
                raise ValueError(f"Invalid parameter {k}")
            dest[:] = source
        return model

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as arrays:
            return cls.from_arrays(arrays)

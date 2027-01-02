"""The trusted boundary between a live Match and single-observer simulations.

A Position contains only a public rules continuation, the current player's
observation and that player's remembered facts. It never copies a live Match,
Duel, Player, deck, shuffle state, opponent submission or opponent menu.
"""

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
from random import Random

from .decks import DECK_ALIASES
from .engine import Duel
from .env import RiftboundEnv, _view
from .match import Match, registration
from .rules import HIDDEN, TOKENS
from .search_memory import Knowledge
from .state import Battlefield, Player


class InconsistentKnowledge(ValueError):
    """No supported hypothesis satisfies the observer's evidence."""


class Observers:
    """Keep two separate perfect-recall logs for the live game, in local seats."""

    def __init__(self):
        self.number = None
        self.seats = ()

    def current(self, obs):
        if obs["phase"] != "play":
            raise ValueError("Search requires an in-game observation")
        if self.number != obs["number"]:
            self.number = obs["number"]
            self.seats = (Knowledge(0), Knowledge(1))
        return self.seats[obs["duel"]["player"]]

    def step(self, match, obs, i):
        if obs["phase"] != "play":
            return match.step(i)
        self.current(obs)
        g = match.duel.game
        seat = g.actor
        views = [obs["duel"]["state"] if s == seat else _view(g, s) for s in (0, 1)]
        result = match.step(i)
        if not result[3] and "game_winner" not in result[-1]:
            for s, knowledge in enumerate(self.seats):
                own = s == seat
                knowledge.update(views[s], obs["actions"][i] if own else None,
                                 _view(g, s), g.events, menu=obs["actions"] if own else ())
        return result


def _league(legend, champion):
    # A documented prior over the six supplied archetypes, indexed ONLY by
    # the public reveal. Never take an opponent's live registration as input.
    for alias in DECK_ALIASES:
        deck = registration(alias).deck
        if (deck.legend, deck.champion) == (legend, champion):
            return alias
    raise InconsistentKnowledge("No public archetype for the revealed legend and champion")


def _continuation(game, state):
    """Copy only public timing, counters and board objects.

    Resolving, aiming, rescues and unfinished trigger menus belong to the
    CURRENT actor. They are that actor's own choices, including private looks.
    Copy the public death queue and units together to retain object aliases.
    """
    g = Duel.__new__(Duel)
    for key in ("manual_add", "unordered_reveals", "actor", "next_id", "next_spell_id",
                "next_rune_id", "turn", "turn_phase", "turn_player", "next_regular",
                "passed_priority", "rotate_focus", "prevent_damage", "destination",
                "moving", "staged", "aiming", "then_draw", "pending_spell", "rescues",
                "resolving"):
        setattr(g, key, getattr(game, key))
    g.repeat_expiration = getattr(game, "repeat_expiration", False)
    g.declined = set(getattr(game, "declined", ()))
    g.winner = None
    g.events = []
    g.units, g.dying = deepcopy((game.units, game.dying))
    g.triggers = deepcopy(game.triggers)
    g.showdown = deepcopy(game.showdown)
    g.chain = list(game.chain)
    g.delayed = list(game.delayed)
    g.extra_turns = list(game.extra_turns)
    g.turns_taken = list(game.turns_taken)
    g.tree_triggered = set(game.tree_triggered)
    g.contested = dict(game.contested)
    g.fields = [Battlefield(f["name"], f["controller"], list(f["hidden"]))
                for f in state["fields"]]
    g.players = []
    for s, v in enumerate(state["players"]):
        # runes and gear are face up. resolved counts public spell resolutions.
        p = Player(v["legend"], v["champion"], trash=list(v["trash"]),
                   runes=deepcopy(game.players[s].runes), gear=deepcopy(game.players[s].gear),
                   legend_ready=v["legend_ready"], energy=v["energy"], power=Counter(v["power"]),
                   played=v["played"], resolved=game.players[s].resolved, points=v["points"],
                   scored=set(v["scored"]), confront=v["confront"], banishment=list(v["banishment"]))
        g.players.append(p)
    return g


def _public_cards(g, s):
    p = g.players[s]
    cards = Counter(p.trash + p.banishment)
    cards.update(x.name for x in p.gear.values())
    cards.update(u.name for u in g.units.values() if u.owner == s and u.name not in TOKENS)
    cards.update(x.name for x in g.chain if x.kind == "spell" and x.owner == s)
    if p.champion:
        cards[p.champion] += 1
    if g.pending_spell and g.pending_spell.owner == s:
        cards[g.pending_spell.name] += 1
    return cards


def _slots(groups, rng=None):
    slots = []
    for group in groups:
        if isinstance(group, tuple):
            cards = list(group)
            if rng is not None:
                rng.shuffle(cards)
            slots.extend(cards)
        else:
            slots.append(group)
    return slots


def _pile(draw, size, bottom, top, rng):
    # Lists use the engine's convention, deepest card at index zero.
    low, high = _slots(bottom, rng), _slots(top, rng)
    gap = size - len(low) - len(high)
    if gap < 0:
        raise InconsistentKnowledge("Known deck positions overlap")
    return [draw.pop() if card is None else card
            for card in low + [None]*gap + high[::-1]]


def _postboard(reg, required, rng):
    """Conditional prior for games 2–3, with 0–8 equal exchanges.

    Public evidence can force a reserve copy. Optional reserve copies have
    independent 25% inclusion priors, with a legal random cut for each.
    No player-specific sideboard script or knowledge of their real swaps.
    """
    main = Counter(reg.deck.main)
    reserve = Counter(reg.reserve)
    added = required - main
    extras = list((reserve - added).elements())
    rng.shuffle(extras)
    for name in extras:
        if rng.random() < .25:
            trial = added.copy()
            trial[name] += 1
            if sum(v for c, v in (main-required).items() if c not in trial) >= trial.total():
                added = trial
    choices = [c for c in (main-required).elements() if c not in added]
    if len(choices) < added.total():
        raise InconsistentKnowledge("No legal exchange covers the public cards")
    return added, Counter(rng.sample(choices, added.total()))


@dataclass
class _Variant:
    facedown: dict
    hand: Counter
    fixed: Counter
    required: Counter
    weight: float
    plans: tuple = ()


class Position:
    """A sanitized information set. The sampler accepts independent randomness."""

    def __init__(self, match, knowledge):
        o = match.observe()
        if o["phase"] != "play" or o["duel"]["player"] != knowledge.viewer:
            raise ValueError("A position requires its acting player's knowledge")
        self.obs = deepcopy(o)
        self.actor = o["player"]  # stable match player
        self.seat = o["duel"]["player"]
        self.state = self.obs["duel"]["state"]
        self.public = _continuation(match.duel.game, self.state)
        self.knowledge = deepcopy(knowledge)
        self.knowledge.expose(o["actions"])
        self.aliases = tuple(_league(*pair) for pair in zip(o["legends"], o["champions"]))
        self.reg = tuple(registration(self.aliases[s ^ o["starter"]]) for s in (0, 1))
        self.own = self.reg[self.seat].prepare(o["fields"][self.actor], o["added"], o["removed"])
        self.options = [self._variants(s) for s in (0, 1)]

    def _variants(self, s):
        k, g = self.knowledge, self.public
        reg = self.reg[s]
        me = s == self.seat
        v = self.state["players"][s]
        main = Counter((self.own if me else reg.deck).main)
        pool = main.copy()
        if not me and self.obs["number"] > 1:
            pool.update(reg.reserve)
        inventory = pool + Counter([reg.deck.champion])
        fixed = _public_cards(g, s)
        fixed.update(n for n in _slots(k.bottom[s] + k.top[s]) if n is not None)
        slots = {}
        for i, f in enumerate(g.fields):
            if f.controller != s or not f.hidden:
                continue
            if len(f.hidden) != 1:
                raise InconsistentKnowledge("This league supports one facedown card per field")
            if me:
                fixed[f.hidden[0][0]] += 1
            else:
                slots[i] = sorted(set(k.hidden[s].get(i, HIDDEN)) & HIDDEN & set(pool))
        variants = []
        for names in product(*slots.values()):
            facedown = dict(zip(slots, names))
            hand = Counter(v["hand"]) if me else k.required_hand(s, facedown)
            if hand is None or hand.total() > v["hand_size"]:
                continue
            used = fixed + hand
            weight = 1.
            for card in names:
                # Weight by distinguishable remaining copies, discounting sideboard cards.
                base = max(0, main[card] - used[card])
                weight *= base + .25 * max(0, inventory[card]-used[card]-base)
                used[card] += 1
            required = (used - Counter([reg.deck.champion])) | k.minimum[s]
            if used <= inventory and required <= pool and required.total() <= 39 and weight > 0:
                variants.append(_Variant(facedown, hand, used, required, weight))
        if not variants:
            raise InconsistentKnowledge(f"No supported card allocation for local seat {s} "
                                        f"during {g.phase}, turn {g.turn}")
        return variants

    def sample(self, rng, *, debug=False):
        """Sample a legal game without replacement, preserving root menu order."""
        o, k = self.obs, self.knowledge
        m = Match(self.aliases, debug=debug)
        m.seed = rng.getrandbits(64)
        m.winner, m.truncated = None, False
        m.history, m.wins = o["history"], list(o["score"])
        m.number, m.phase, m.actor = o["number"], "play", self.actor
        m.starter, m.chooser, m.fields = o["starter"], o["chooser"], list(o["fields"])
        m.available = [[f for f in reg.plan if not any(h.fields[s] == f for h in m.history)]
                       for s, reg in enumerate(m.reg)]
        m._seen = [set(seen) for seen in o["seen"]]
        m._prior, m._log, m._hands = o["prior_seen"], list(o["reveals"]), list(o["last_hand_reveals"])
        m.ins, m.outs = [Counter(), Counter()], [Counter(), Counter()]
        m.ins[self.actor], m.outs[self.actor] = Counter(o["added"]), Counter(o["removed"])
        g = deepcopy(self.public)
        g.rng = Random(rng.getrandbits(128))
        decks = []
        for s, p in enumerate(g.players):
            seat = s ^ m.starter
            v = self.state["players"][s]
            options = self.options[s]
            pick = options[0] if len(options) == 1 else rng.choices(
                options, weights=[a.weight for a in options])[0]
            if s == self.seat:
                d = self.own
            else:
                if m.number > 1:
                    if pick.plans and rng.random() < .85:
                        plan = rng.choice(pick.plans)
                        m.ins[seat], m.outs[seat] = plan.incoming.copy(), plan.outgoing.copy()
                    else:
                        m.ins[seat], m.outs[seat] = _postboard(self.reg[s], pick.required, rng)
                d = self.reg[s].prepare(m.fields[seat], m.ins[seat], m.outs[seat])
                for i, name in pick.facedown.items():
                    f = g.fields[i]
                    f.hidden[0] = (name, f.hidden[0][1])
            decks.append(d)
            remaining = Counter(d.main + (d.champion,)) - pick.fixed
            draw = list(remaining.elements())
            rng.shuffle(draw)
            if s == self.seat:
                p.hand = list(v["hand"])
            else:
                p.hand = list(pick.hand.elements())
                p.hand.extend(draw.pop() for _ in range(v["hand_size"]-len(p.hand)))
                rng.shuffle(p.hand)
            p.deck = _pile(draw, v["deck_size"], k.bottom[s], k.top[s], rng)
            runes = Counter(d.runes)
            runes.subtract(r.domain + " Rune" for r in p.runes)
            runes.subtract(c for c in _slots(k.rune_bottom[s]) if c is not None)
            if any(n < 0 for n in runes.values()):
                raise InconsistentKnowledge("Inconsistent rune recycling history")
            leftover = list(runes.elements())
            rng.shuffle(leftover)
            p.rune_deck = _pile(leftover, v["rune_deck_size"], k.rune_bottom[s], [], rng)
            if draw or leftover:
                raise InconsistentKnowledge("Incomplete allocation of hidden zones")
        g.decks = tuple(decks)
        m.duel = RiftboundEnv(g.decks, debug=debug)
        m.duel.game = g
        m.current = m.duel.observe()
        if m.current["actions"] != o["actions"]:
            raise InconsistentKnowledge("Sampling changed the acting player's legal menu")
        return m

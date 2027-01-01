"""Origins best of three. Stable match players are independent of play order.

Only observe() is a policy input. Dealer state, both submissions, future draws
and the offline audit trail must never be passed to an acting policy.
"""

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
import json
from random import Random

from .decks import (CARDS, DECK_ALIASES, DECK_DIR, Deck, _expand, _unique_keys,
                    load_deck, validate_deck)
from .env import RiftboundEnv
from .rules import TOKENS


REGISTRATIONS = json.loads((DECK_DIR.parent / "bo3.json").read_text(encoding="utf-8"),
                           object_pairs_hook=_unique_keys)


@dataclass(frozen=True)
class Registration:
    deck: Deck
    reserve: tuple[str, ...]
    plan: tuple[str, str, str]

    def validate(self):
        if len(self.deck.main) != 39 or len(self.reserve) != 8:
            raise ValueError("Expected 39 main cards, a chosen champion and 8 sideboard cards")
        if len(self.plan) != 3 or set(self.plan) != set(self.deck.battlefields):
            raise ValueError("The three field preferences must partition the registered fields")
        # Validate the entire pool together, including the chosen copy. A legal
        # subset then cannot introduce an excess signature or fourth copy.
        validate_deck(replace(self.deck, main=self.deck.main + self.reserve, fixed=False))

    def prepare(self, field, add=(), remove=()):
        if field not in self.plan:
            raise ValueError("Unregistered battlefield")
        incoming, outgoing = Counter(add), Counter(remove)
        if any(type(q) is not int or q <= 0 for c in (incoming, outgoing) for q in c.values()):
            raise ValueError("Expected positive integer swap counts")
        original = Counter(self.deck.main)
        if (incoming.total() != outgoing.total() or not incoming <= Counter(self.reserve)
                or not outgoing <= original or incoming & outgoing):
            raise ValueError("Illegal sideboard exchange")
        # A canonical multiset makes a deal independent of swap declaration order.
        adjusted = original - outgoing + incoming
        fields = (field, *(name for name in self.plan if name != field))
        deck = replace(self.deck, main=tuple(sorted(adjusted.elements())), battlefields=fields, fixed=True)
        validate_deck(deck)
        return deck


@lru_cache(maxsize=6)
def registration(alias):
    if alias not in DECK_ALIASES:
        raise ValueError(f"Unregistered match deck {alias!r}")
    data = REGISTRATIONS[alias]
    reg = Registration(load_deck(alias), _expand(data["sideboard"], "sideboard", 3),
                       tuple(data[k] for k in ("game1", "first", "second")))
    reg.validate()
    return reg


@dataclass(frozen=True)
class PublicGame:
    number: int
    starter: int
    chooser: int
    fields: tuple[str, str]
    winner: int
    points: tuple[int, int]
    # One entry per disclosure. Repeated sightings need not be distinct copies.
    reveals: tuple[tuple[int, int, str, str], ...]


class Match:
    """A legal-menu decision environment. Always address players by match ID.

    During play obs['duel'] is the native single-game observation where local
    seat 0 always starts. XOR with starter maps local seats to stable players.
    All match-level events and observations use stable IDs.
    """

    def __init__(self, decks, *, learn_fields=False, max_steps=3000, debug=False):
        if len(decks) != 2 or type(max_steps) is not int or max_steps < 1:
            raise ValueError("Expected two registrations and a positive game step limit")
        self.names = tuple(decks)
        self.reg = tuple(map(registration, decks))
        self.debug, self.learn_fields, self.max_steps = debug, learn_fields, max_steps

    def reset(self, seed):
        if type(seed) is not int or seed < 0:
            raise ValueError("Seed must be a nonnegative integer")
        self.seed = seed
        self.winner, self.truncated = None, False
        self.wins = [0, 0]
        self.history = ()
        self.available = [list(d.plan) for d in self.reg]
        self._seen = [set(), set()]
        self._begin()
        return self.observe()

    def _begin(self):
        self.number = len(self.history) + 1
        self.starter = None
        self.chooser = None
        self.fields = [None, None]
        self.ins, self.outs = [Counter(), Counter()], [Counter(), Counter()]
        self._prior = tuple(tuple(sorted(seen)) for seen in self._seen)
        self._log = []
        self._hands = [None, None]
        self.duel = self.current = None
        if self.number == 1:
            self.phase, self.actor = "battlefield", 0
        else:
            self.chooser = 1 - self.history[-1].winner
            self.phase, self.actor = "start", self.chooser

    def _pre_menu(self):
        p = self.actor
        if self.phase == "start":
            return ({"kind": "first"}, {"kind": "second"})
        if self.phase == "battlefield":
            pref = self.reg[p].plan[0 if self.number == 1 else 1 + int(self.starter != p)]
            options = self.available[p]
            if pref not in options:
                pref = options[0]
            return tuple(dict(kind="battlefield", card=f, preferred=f == pref)
                         for f in options if self.learn_fields or f == pref)
        cuts = Counter(self.reg[p].deck.main) - self.outs[p]
        if self.phase == "board_out":
            return tuple(dict(kind="board_out", card=c) for c in cuts if c not in self.ins[p])
        assert self.phase == "board_in"
        # Every disjoint swap of 0..8 copies is representable. A copy that
        # shares a name between main and reserve need never cross both ways.
        reserve = Counter(self.reg[p].reserve) - self.ins[p]
        return ({"kind": "board_done"}, *(dict(kind="board_in", card=c)
                for c in reserve if c not in self.outs[p] and any(
                    n != c and n not in self.ins[p] for n in cuts)))

    def observe(self):
        if self.winner is not None or self.truncated:
            return dict(phase="finished", player=None, actions=(), score=tuple(self.wins))
        p = self.actor
        play = self.phase == "play"
        visible = self.phase == "play" or (self.phase == "start" and self.number == 1)
        return dict(phase=self.phase, player=p, number=self.number, score=tuple(self.wins),
                    legends=tuple(d.deck.legend for d in self.reg),
                    champions=tuple(d.deck.champion for d in self.reg),
                    starter=self.starter, chooser=self.chooser,
                    fields=tuple(self.fields) if visible else (None, None),
                    available=tuple(self.available[p]), history=self.history,
                    seen=tuple(tuple(sorted(seen)) for seen in self._seen),
                    reveals=tuple(self._log), last_hand_reveals=tuple(self._hands),
                    prior_seen=self._prior, main=self.reg[p].deck.main, reserve=self.reg[p].reserve,
                    added=tuple(self.ins[p].elements()), removed=tuple(self.outs[p].elements()),
                    duel=self.current if play else None,
                    actions=self.current["actions"] if play else self._pre_menu())

    def _prepare(self, a):
        p, kind = self.actor, a["kind"]
        if kind == "battlefield":
            self.fields[p] = a["card"]
            if not p:
                self.actor = 1
            elif self.number == 1:
                self.chooser = Random(f"die/{self.seed}").randrange(2)
                self.phase, self.actor = "start", self.chooser
            else:
                self._deal()
        elif kind in ("first", "second"):
            self.starter = p if kind == "first" else 1 - p
            if self.number == 1:
                self._deal()
            else:
                self.phase, self.actor = "board_in", 0
        elif kind == "board_in":
            self.ins[p][a["card"]] += 1
            self.phase = "board_out"
        elif kind == "board_out":
            self.outs[p][a["card"]] += 1
            self.phase = "board_in"
        else:
            assert kind == "board_done"
            if p == 0:
                self.actor = 1
            else:
                self.phase, self.actor = "battlefield", 0

    def _deal(self):
        order = (self.starter, 1 - self.starter)
        decks = tuple(self.reg[p].prepare(self.fields[p], self.ins[p], self.outs[p]) for p in order)
        self.duel = RiftboundEnv(decks, max_steps=self.max_steps, debug=self.debug)
        self.deal = Random(f"shuffle/{self.seed}/{self.number}").randrange(1 << 52)
        self.current = self.duel.reset(self.deal)
        self.duel.game.unordered_reveals = True
        self.actor, self.phase = self.starter, "play"

    def _remember(self, events, state):
        # Whitelist public named transitions only. In particular, never inspect
        # a hidden action, mulligan cards, a private look, a deck or a hand.
        def known(t, p, source, card):
            if card in CARDS and card not in TOKENS:
                self._log.append((t, p, source, card))
                self._seen[p].add(card)

        for e in events:
            if e["player"] is None:
                continue
            seat = e["player"] ^ self.starter
            k = e["kind"]
            if k in ("play", "discard", "banish", "kill", "return", "recover", "enter"):
                known(e["turn"], seat, k, e["card"])
            elif k in ("reveal", "recycle") and "cards" in e:
                if e.get("zone") == "hand":
                    self._hands[seat] = (e["turn"], tuple(e["cards"]))
                    k = "reveal_hand"
                for name in e["cards"]:
                    known(e["turn"], seat, k, name)
            elif k == "channel":
                for domain in e["domains"]:
                    known(e["turn"], seat, k, domain + " Rune")
        # Losing control sends a hidden card into public trash without a play.
        for i, player in enumerate(state["players"]):
            seat = i ^ self.starter
            for card in player["trash"]:
                if card not in self._seen[seat]:
                    known(self.current["turn"], seat, "trash", card)

    def step(self, index):
        if self.winner is not None or self.truncated:
            raise RuntimeError("The match has ended")
        if type(index) is not int or index < 0:
            raise ValueError("Invalid menu index")
        info = {}
        if self.phase != "play":
            menu = self._pre_menu()
            if index >= len(menu):
                raise ValueError("Invalid setup choice")
            self._prepare(menu[index])
        else:
            obs, _, done, self.truncated, result = self.duel.step(index)
            self.current = obs
            self._remember(result["events"], obs["state"])
            if done:
                winner = result["winner"] ^ self.starter
                points = tuple(result["points"][s ^ self.starter] for s in (0, 1))
                self.history += (PublicGame(self.number, self.starter, self.chooser, tuple(self.fields),
                                            winner, points, tuple(self._log)),)
                info["game_winner"] = winner
                self.wins[winner] += 1
                for s in (0, 1):
                    self.available[s].remove(self.fields[s])
                if self.wins[winner] == 2:
                    self.winner = winner
                else:
                    self._begin()
            elif not self.truncated:
                self.actor = obs["player"] ^ self.starter
        info["winner"] = self.winner
        payoff = (0., 0.) if self.winner is None else ((1., -1.) if self.winner == 0 else (-1., 1.))
        return self.observe(), payoff, self.winner is not None, self.truncated, info

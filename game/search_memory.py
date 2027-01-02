"""Per-player, per-game knowledge for sampling possible worlds.

Inputs are viewer-filtered Duel views and public events. Never retain a live
game, deal seed, an opponent's private menu, or any simulator deck order.
Seats here are local to a game (seat zero starts), not stable match IDs.
"""

from collections import Counter

from .card_catalog import CardType
from .decks import CARDS
from .field_effects import SANCTUM
from .rules import HIDDEN, TOKENS


def _width(block):
    return len(block) if isinstance(block, tuple) else 1


def _group(cards):
    """Encode a simultaneously recycled set without implying an order."""
    if len(cards) <= 1 or len(set(cards)) == 1:
        return list(cards)
    return [tuple(sorted(cards))]


def _known(blocks):
    for block in blocks:
        if isinstance(block, tuple):
            yield from block
        elif block is not None:
            yield block


def _common(counters):
    rows = iter(counters)
    lower = next(rows, None)
    if lower is not None:
        lower = lower.copy()
        for row in rows:
            lower &= row
    return lower


class Knowledge:
    """Track one observer's constraints on both players' hands and decks.

    top[s] is next-to-draw first. bottom[s] and rune_bottom[s] are deepest
    first, as in Duel. A string occupies one known slot, None one unknown
    slot and a tuple N slots holding exactly those N cards in random order.
    The space between top and bottom is unknown. hands[s] gives guaranteed
    copies, not a stale snapshot of a formerly revealed hand. minimum[s]
    counts only proven copies in the shuffled main, excluding the chosen copy.

    Pass the acting viewer's filtered menu to expose() when looking at cards
    before a decision. update() takes views immediately before and after a
    step, the viewer's own action and menu (None and () for an opponent),
    and the step's public events, in order. Start fresh at every new deal.
    """

    def __init__(self, viewer):
        if type(viewer) is not int or viewer not in (0, 1):
            raise ValueError("Expected a local seat")
        self.viewer = viewer
        self.hands = [Counter(), Counter()]
        self.hidden = [{}, {}]
        self.minimum = [Counter(), Counter()]
        self.top = [[], []]
        self.bottom = [[], []]
        self.rune_bottom = [[], []]
        self._sizes = [35, 35]
        self._chosen = [None, None]
        self._aurora = [(), ()]
        # Each case pairs a possible hidden assignment with a hand lower
        # bound. A wildcard (None) represents a previously unknown copy.
        self._cases = [[({}, Counter())] for _ in range(2)]

    def required_hand(self, seat, hidden):
        """Minimum hand for a proposed {field: card}, or None if impossible."""
        return _common(hand for assignments, hand in self._cases[seat]
                       if all(assignments.get(f) in (None, card) for f, card in hidden.items()))

    def _reveal_hand(self, seat, cards):
        exact = Counter(cards)
        options = [(h, exact.copy()) for h, hand in self._cases[seat] if hand <= exact]
        self._cases[seat] = options or [({}, exact)]

    def _add(self, seat, cards):
        for _, hand in self._cases[seat]:
            hand.update(cards)

    def _remove(self, seat, size, name):
        cases = []
        for h, hand in self._cases[seat]:
            if hand[name]:
                hand[name] -= 1
                if not hand[name]:
                    del hand[name]
            elif hand.total() == size:
                continue
            cases.append((h, hand))
        self._cases[seat] = cases or [({}, Counter())]

    def _hide(self, seat, size, field, name):
        # A public Hide does not say which card left hand. Correlate the
        # uncertain facedown identity with which revealed cards remain.
        cases = []
        for h, hand in self._cases[seat]:
            for card in sorted(hand.keys() & HIDDEN):
                if not name or card == name:
                    cases.append(({**h, field: card}, hand - Counter([card])))
            if hand.total() < size and (not name or name not in hand):
                cases.append(({**h, field: name}, hand.copy()))
        self._cases[seat] = cases or [({field: name}, Counter())]

    def _unhide(self, seat, field, name):
        cases = {}
        for h, hand in self._cases[seat]:
            if h.get(field) not in (None, name):
                continue
            h.pop(field, None)
            cases[tuple(h.items()), tuple(sorted(hand.items()))] = (h, hand)
        self._cases[seat] = list(cases.values()) or [({}, Counter())]

    def _take(self, s, count, seen=()):
        """Consume deck positions and return all identities known to leave."""
        top, bottom = self.top[s], self.bottom[s]
        known = top[:count]
        del top[:count]
        self._sizes[s] -= count
        overlap = sum(map(_width, bottom)) - self._sizes[s]
        while overlap > 0 and bottom:
            block = bottom.pop()
            size = _width(block)
            if size <= overlap:
                known.extend(_known([block]))
            else:
                # Only part of a mixed shuffled block has left. If we saw
                # the selected identities we can still infer the remainder.
                removed = seen[count-overlap:count]
                if len(removed) == overlap and Counter(removed) <= Counter(block):
                    left = Counter(block) - Counter(removed)
                    bottom.extend(_group(list(left.elements())))
                    known.extend(removed)
                else:
                    bottom.extend([None] * (size-overlap))
            overlap -= size
        return known

    def _draw(self, s, count, size, after):
        # Drawing one from a mixed recycled block lets its owner infer the
        # remainder. Use a multiset difference, never another player's hand
        # or a hand ordering convention. Anonymous draws stay anonymous.
        seen = ()
        if s == self.viewer and count == 1 and self.bottom[s]:
            hand = after["players"][s].get("hand")
            known = self._cases[s][0][1]
            if hand is not None and len(hand) == size+1 and known.total() == size:
                diff = Counter(hand) - known
                if diff.total() == 1:
                    seen = tuple(diff.elements())
        self._add(s, self._take(s, count, seen))

    def _look(self, s, cards):
        self._take(s, len(cards), cards)
        self._sizes[s] += len(cards)
        self.top[s][:0] = cards

    def expose(self, menu):
        """Record a private top-deck look from this viewer's own legal menu."""
        if not menu:
            return
        first = menu[0]
        if first.get("source") in (SANCTUM, "Stacked Deck"):
            # Sanctum's first keep choice lists the original order.
            self._look(self.viewer, first["cards"])
        elif first["kind"] == "keep" and not first.get("source"):
            self._look(self.viewer, [first["card"]])

    def _resolution(self, s, name, action, recycled):
        """Handle private looks, public Aurora and their later recycle event."""
        n = self._sizes[s]
        own = action if s == self.viewer else None
        if name == "Dazzling Aurora":
            shown = self._aurora[s]
            self._aurora[s] = ()
            self._take(s, len(shown), shown)
            if shown and CARDS[shown[-1]].type == CardType.UNIT:
                return shown[:-1]
            return shown
        if name == "Stacked Deck" and n:
            count = min(3, n)
            seen = list(own["cards"]) if own else []
            known = self._take(s, count, seen)
            if own:
                seen.remove(own["card"])
                return seen
            if len(known) == count and len(set(known)) == 1:
                self._add(s, known[:1])
                return known[1:]
        elif name == SANCTUM and n:
            count = min(2, n)
            known = self._take(s, count)
            self._sizes[s] += count - recycled
            if own and own["kind"] == "keep":
                self.top[s][:0] = own["cards"]
            elif own and own["kind"] == "recycle":
                for card in own["cards"]:
                    if card in known:
                        known.remove(card)
                if len(known) == count-recycled:
                    self.top[s][:0] = known
                return own["cards"]
            elif len(known) == count:
                if len(set(known)) == 1:
                    self.top[s][:0] = known[recycled:]
                    return known[:recycled]
                if recycled == count:
                    return known
                if not recycled:
                    # Two previously known cards in an opponent's choice
                    # of order. Preserve the multiset without guessing it.
                    rest = self._sizes[s] - count - len(self.top[s]) - sum(map(_width, self.bottom[s]))
                    self.bottom[s].extend([None] * rest + _group(known))
        elif name == "Jeweled Colossus" and n:
            if own and own["kind"] == "recycle":
                self._take(s, 1)
                self.bottom[s].insert(0, own["card"])
                self._sizes[s] += 1
            elif not own:
                # Historical fixture has no public keep/recycle event.
                self.top[s].clear()
                self.bottom[s].clear()
        return ()

    def _record(self, state, s):
        p = state["players"][s]
        if self.viewer == s and p.get("hand") is not None:
            self._reveal_hand(s, p["hand"])
        if p["champion"]:
            self._chosen[s] = p["champion"]
        cases = self._cases[s]
        self.hands[s] = _common(hand for _, hand in cases)
        self.hidden[s] = {}
        for f in cases[0][0]:
            options = {h.get(f) for h, _ in cases}
            if None not in options:
                self.hidden[s][f] = tuple(sorted(options))
        cards = _common(hand + Counter(name for name in h.values() if name)
                        for h, hand in cases)
        cards.update(p["trash"])
        cards.update(p["banishment"])
        cards.update(g["name"] for g in p["gear"])
        cards.update(u["name"] for u in state["units"] if u["owner"] == s and not u["token"])
        cards.update(i["name"] for i in state["chain"] if i["owner"] == s and i["kind"] == "spell")
        cards.update(self.top[s])
        cards.update(_known(self.bottom[s]))
        if not p["champion"] and self._chosen[s]:
            cards[self._chosen[s]] -= 1
        self.minimum[s] |= +cards

    def update(self, before, action, after, events, *, menu=()):
        """Consume one transition. No opponent action is required or accepted."""
        events = tuple(events)
        players = before["players"]
        self._sizes = [p["deck_size"] for p in players]
        sizes = [p["hand_size"] for p in players]
        rune_sizes = [p["rune_deck_size"] for p in players]
        for s, p in enumerate(players):
            if p["champion"]:
                self._chosen[s] = p["champion"]
        if action is not None:
            self.expose(menu)
        pending = [(), ()]
        sabotage = False
        for e in events:
            s, kind = e["player"], e["kind"]
            if s is None:
                continue
            name = e.get("card")
            cards = e.get("cards", ())
            if kind == "reveal":
                if e.get("zone") == "hand":
                    self._reveal_hand(s, cards)
                elif "field" in e:
                    for card in cards:
                        self._unhide(s, e["field"], card)
                else:
                    self._aurora[s] = cards
                    self._look(s, cards)
            elif kind == "resolve":
                sabotage = name == "Sabotage"
                if name == "Stacked Deck" and self._sizes[s]:
                    sizes[s] += 1
                count = sum(r["count"] for r in events if r["kind"] == "recycle" and r["player"] == s)
                pending[s] = self._resolution(s, name, action, count)
            elif kind == "play" and e["source"] == "hidden":
                self._unhide(s, e["destination"], name)
            elif kind == "discard" or (kind == "play" and e["source"] == "hand"):
                self._remove(s, sizes[s], name)
                sizes[s] -= 1
            elif kind == "hide":
                identity = action["card"] if s == self.viewer and action else None
                self._hide(s, sizes[s], e["field"], identity)
                sizes[s] -= 1
            elif kind in ("recover", "return") and name not in TOKENS:
                self._add(s, [name])
                sizes[s] += 1
            elif kind == "draw":
                count = e["count"]
                self._draw(s, count, sizes[s], after)
                sizes[s] += count
            elif kind == "burn_out":
                self._sizes[s] = e["recycled"]
                self.top[s].clear()
                self.bottom[s].clear()
                trash = players[s]["trash"]
                if len(trash) == e["recycled"]:
                    self.bottom[s] = _group(trash)
            elif kind in ("mulligan", "recycle"):
                count = e["count"]
                if kind == "mulligan":
                    sizes[s] -= count
                    if s == self.viewer and action:
                        cards = action["cards"]
                elif sabotage:
                    for card in cards:
                        self._remove(s, sizes[s], card)
                        sizes[s] -= 1
                cards = cards or pending[s]
                self.bottom[s][:0] = _group(cards) if len(cards) == count else [None] * count
                self._sizes[s] += count
                pending[s] = ()
            elif kind == "channel":
                rune_sizes[s] -= e["count"]
                del self.rune_bottom[s][rune_sizes[s]:]
            elif kind == "payment" and e["recycled"]:
                order = e.get("recycled_order")
                if order is None:
                    # Earlier event schemas only give a set in board order.
                    p = players[s]
                    names = [r[0] + " Rune" for uid, r in zip(p["rune_ids"], p["runes"])
                             if uid in e["recycled"]]
                    order = names if len(set(names)) == 1 else [None] * len(names)
                self.rune_bottom[s][:0] = reversed(order)
                rune_sizes[s] += len(order)
            elif kind == "recycle_rune" or (kind == "add" and e["mode"] == "power"
                                           and e["source"].endswith(" Rune")):
                card = e["domain"] + " Rune" if kind == "recycle_rune" else e["source"]
                self.rune_bottom[s].insert(0, card)
                rune_sizes[s] += 1

        for s, p in enumerate(after["players"]):
            if self._sizes[s] != p["deck_size"]:
                # A future unsupported zone change must not pin an invalid order.
                self.top[s].clear()
                self.bottom[s].clear()
                self._sizes[s] = p["deck_size"]
            self._record(after, s)

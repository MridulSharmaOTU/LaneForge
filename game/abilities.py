"""Origins permanent abilities that require choices beyond normal card play."""

from dataclasses import replace
from itertools import combinations
from typing import TYPE_CHECKING, Iterator

from .card_catalog import CardType
from .decks import CARDS
from .payment import can_pay
from .state import BASE, Action, Cost, Item

if TYPE_CHECKING:
    from .engine import Duel


ON_PLAY = {"Annie, Stubborn", "First Mate", "Kinkou Monk", "Mindsplitter", "Pit Rookie",
           "Scrapheap", "Thousand-Tailed Watcher", "Tideturner", "Whiteflame Protector", "Sett, Brawler"}
TARGETED = {"Annie, Stubborn", "First Mate", "Kinkou Monk", "Miss Fortune, Captain",
            "Pit Rookie", "Reaver's Row", "Tideturner", "Whiteflame Protector", "Yasuo, Remorseful",
            "Vayne, Hunter"}
EFFECTS = {*TARGETED, "Arena Bar", "Cithria of Cloudfield", "Darius, Trifarian", "Dazzling Aurora",
           "Mindsplitter", "Miss Fortune, Bounty Hunter", "Qiyana, Victorious", "Ravenbloom Student",
           "Sett, The Boss", "The Arena's Greatest", "Thousand-Tailed Watcher", "Traveling Merchant",
           "Vi, Destructive", "Yasuo, Unforgiven", "Sett, Brawler", "Volibear, Imposing"}


def activations(game: "Duel") -> Iterator[Action]:
    from .rules import deflect
    seat = game.actor
    p = game.players[seat]
    for gear in p.gear.values():
        if gear.name == "Arena Bar" and gear.ready:
            for u in game._friendly(seat):
                if not u.ready:
                    yield Action("activate", gear.name, str(gear.id), u.id)
    for u in game._friendly(seat):
        if u.name == "Sett, Brawler" and u.buff:
            yield Action("activate", u.name, str(u.id), u.id)
        if u.name == "Vi, Destructive":
            for card in dict.fromkeys(p.trash):
                yield Action("activate", u.name, str(u.id), u.id, cards=(card,))
    if not p.legend_ready:
        return
    if p.legend == "Yasuo, Unforgiven" and can_pay(p, Cost(2)):
        for u in game._friendly(seat):
            for dest in ((0, 1) if u.location == BASE else (BASE,)):
                yield Action("activate", p.legend, "legend", u.id, dest, cost=Cost(2))
    if p.legend == "Miss Fortune, Bounty Hunter":
        for u in game.units.values():
            cost = Cost(any_power=int(u.owner != seat and deflect(game, u)))
            if can_pay(p, cost):
                yield Action("activate", p.legend, "legend", u.id, cost=cost)


def _units(game, item):
    """Return possible unit targets. Reuse on resolution for changing locations."""
    name, seat = item.name, item.owner
    source = game.units.get(item.target)
    for u in game.units.values():
        if name == "First Mate" and u.id != item.target:
            yield u
        elif name == "Pit Rookie" and u.owner == seat and u.id != item.target:
            yield u
        elif name == "Whiteflame Protector":
            yield u
        elif name == "Tideturner" and source and u.owner == seat and u.location != source.location:
            yield u
        elif name == "Yasuo, Remorseful" and source and u.owner != seat and (
                u.location == source.location == item.location):
            yield u
        elif name == "Reaver's Row" and u.owner == seat and u.location == item.location:
            yield u
        elif name == "Miss Fortune, Captain" and u.id != item.target and not u.ready:
            yield u


def targets(game: "Duel", item: Item) -> Iterator[Action]:
    """CR 383.3, 403–405. Choose targets before reactions and allow declining a tax."""
    from .rules import deflect
    seat, name = item.owner, item.name
    p = game.players[seat]
    base = Action("target", name)
    if name == "Vayne, Hunter":
        # CR 383.3.a–b. "You may pay [1] to..." is decided and paid
        # during finalization. The ability references its own source.
        yield Action("decline", name)
        if can_pay(p, Cost(1)):
            yield replace(base, source="return", cost=Cost(1))
        return
    if name == "Annie, Stubborn":
        for card in dict.fromkeys(p.trash):
            if CARDS[card].type == CardType.SPELL:
                yield replace(base, source="trash", cards=(card,))
        return
    if name == "Kinkou Monk":
        ids = [u.id for u in game._friendly(seat) if u.id != item.target]
        yield base
        for n in (1, 2):
            for combo in combinations(ids, n):
                yield replace(base, target=combo[0], extra=combo[1:])
        return
    optional = name in ("Tideturner", "Reaver's Row", "Miss Fortune, Captain")
    if name == "Miss Fortune, Captain":
        for i, player in enumerate(game.players):
            if not player.legend_ready:
                yield replace(base, source=f"legend:{i}")
            for gear in player.gear.values():
                if not gear.ready:
                    yield replace(base, source="gear", target=gear.id)
            for r in player.runes:
                if not r.ready:
                    yield replace(base, source="rune", rune_uid=r.uid)
    for u in _units(game, item):
        tax = u.owner != seat and deflect(game, u)
        optional |= tax
        cost = Cost(any_power=int(tax))
        if can_pay(p, cost):
            yield replace(base, target=u.id, cost=cost)
    if optional:
        yield Action("decline", name)


def select(game: "Duel", item: Item, action: Action) -> Item:
    if action.cost.any_power or action.cost.energy:
        from .rules import _payment
        _payment(game, action)
    return replace(item, ref=action.cards[0] if action.cards else action.source,
                   runes=(action.rune_uid,) if action.rune_uid is not None else (),
                   extra=(action.target, *action.extra) if action.target is not None else ())


def resolution_choices(game: "Duel", item: Item) -> Iterator[Action]:
    seat = item.owner
    if item.name in ("Traveling Merchant", "Mindsplitter"):
        other = seat if item.name == "Traveling Merchant" else 1 - seat
        hand = game.players[other].hand
        if other != seat:
            hand = game.reveal_hand(other)
        for card in dict.fromkeys(hand):
            yield Action("discard", card, source=item.name, cards=tuple(hand) if other != seat else ())
    elif item.name == "Qiyana, Victorious":
        yield Action("draw", item.name)
        yield Action("channel", item.name)
    elif item.name == "Dazzling Aurora":
        from .rules import ACCELERATE, unit_actions
        revealed = []
        for name in reversed(game.players[seat].deck):
            revealed.append(name)
            if CARDS[name].type == CardType.UNIT:
                break
        game.emit("reveal", seat, cards=tuple(revealed))
        if revealed and CARDS[revealed[-1]].type == CardType.UNIT:
            name = revealed[-1]
            # CR 356. Ignore the printed cost. Optional additional costs remain.
            action = Action("free_play", name, source="banishment")
            yield from unit_actions(game, action)
            cost = Cost(1, CARDS[name].domain.value, 1)
            if name in ACCELERATE and can_pay(game.players[seat], cost):
                yield from unit_actions(game, replace(action, accelerate=True, cost=cost))


def _captain(game, item, target):
    if item.ref == "rune":
        for seat, p in enumerate(game.players):
            for r in p.runes:
                if r.uid in item.runes and not r.ready:
                    r.ready = True
                    game.emit("ready_rune", seat, rune=r.uid)
    elif item.ref.startswith("legend:"):
        game.players[int(item.ref[-1])].legend_ready = True
    elif item.ref == "gear":
        for p in game.players:
            if item.extra[0] in p.gear:
                p.gear[item.extra[0]].ready = True
    elif target:
        target.ready = True


def resolve(game: "Duel", item: Item, choice: Action | None) -> None:
    from . import rules
    seat, name = item.owner, item.name
    p = game.players[seat]
    source = game.units.get(item.target)
    target = next((u for u in _units(game, item) if u.id in item.extra), None) if item.extra else None
    if name == "The Arena's Greatest":
        game.players[game.turn_player].points += 1
        game.emit("bonus_point", game.turn_player, card=name, points=1)
    elif name == "Annie, Stubborn":
        if item.ref in p.trash:
            p.trash.remove(item.ref)
            p.hand.append(item.ref)
            game.emit("recover", seat, card=item.ref)
    elif name == "Yasuo, Unforgiven":
        if source and source.owner == seat and ((source.location == BASE) != (item.location == BASE)):
            game.relocate(source, item.location)
    elif name == "Yasuo, Remorseful":
        if source and target:
            rules._deal(game, item, target, rules.might(game, source))
    elif name == "Miss Fortune, Bounty Hunter":
        if source:
            source.gained_ganking = True
    elif name == "Miss Fortune, Captain":
        _captain(game, item, target)
    elif name == "Sett, The Boss":
        p.legend_ready = True
    elif name == "Sett, Brawler":
        if source:
            if item.kind == "ability":
                source.modifier += 4
            else:
                source.buff = True
    elif name == "Vayne, Hunter":
        if source:
            game.bounce(source)
    elif name == "Volibear, Imposing":
        game.draw(seat, 1)
    elif name == "Cithria of Cloudfield":
        if source:
            source.buff = True
    elif name == "Arena Bar":
        if source and source.owner == seat and not source.ready:
            source.buff = True
    elif name == "Kinkou Monk":
        for uid in item.extra:
            if uid in game.units and game.units[uid].owner == seat:
                game.units[uid].buff = True
    elif name == "Pit Rookie":
        if target:
            target.buff = True
    elif name == "First Mate":
        if target:
            target.ready = True
    elif name == "Whiteflame Protector":
        if target:
            target.modifier += 8
    elif name == "Tideturner":
        if source and target:
            game.relocate_many([(source, target.location), (target, source.location)])
    elif name == "Reaver's Row":
        if target:
            game.relocate(target, BASE)
    elif name == "Darius, Trifarian":
        if source:
            source.modifier += 2
            source.ready = True
    elif name in ("Ravenbloom Student", "Vi, Destructive"):
        if source:
            source.modifier += 1
    elif name == "Thousand-Tailed Watcher":
        for u in game._friendly(1 - seat):
            u.modifier -= min(3, max(0, rules.might(game, u) - 1))
    elif name == "Mindsplitter":
        if choice:
            game.discard(1 - seat, choice.card)
    elif name == "Traveling Merchant":
        if choice:
            game.discard(seat, choice.card)
        game.draw(seat, 1)
    elif name == "Qiyana, Victorious":
        if choice.kind == "draw":
            game.draw(seat, 1)
        else:
            game.channel(seat, 1, ready=False)
    elif name == "Dazzling Aurora":
        others = []
        while p.deck:
            card = p.deck.pop()
            if CARDS[card].type == CardType.UNIT:
                assert choice.card == card
                game.emit("banish", seat, card=card)
                rules.play(game, choice)
                break
            others.append(card)
        if others:
            game.recycle(seat, others)
    else:
        raise AssertionError(name)

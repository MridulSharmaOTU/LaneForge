"""Additional Origins spells for the six decks and their sideboards.

Costs and public targets are chosen on play. Looking at private zones and
paying for instructions happen only once both players pass on the spell.
"""

from dataclasses import replace
from itertools import combinations, count
from typing import TYPE_CHECKING, Iterator

from .card_catalog import CardType
from .decks import CARDS
from .payment import can_pay
from .state import BASE, Action, Cost, Item, Permanent

if TYPE_CHECKING:
    from .engine import Duel


HIDDEN = {"Fight or Flight", "Hidden Blade", "Facebreaker"}
ACTION = {*HIDDEN, "Bullet Time", "Challenge", "Find Your Center",
          "Primal Strength", "Rebuke", "Ride the Wind", "Stacked Deck", "Salvage"}
REACTION = {"Call to Glory", "En Garde", "Flash", "Gust", "Meditation", "Retreat",
            "Unyielding Spirit"}
_HITS = {"Icathian Rain": (6, 2), "Falling Star": (2, 3)}
_RAMP = {"Mobilize": 1, "Catalyst of Aeons": 2}
SPELLS = {*ACTION, *REACTION, *_HITS, *_RAMP, "Sabotage", "Showstopper",
          "Fading Memories", "Time Warp", "Unchecked Power"}


def _legal(game: "Duel", name: str, owner: int, u: Permanent, hidden: int | None) -> bool:
    """Recheck these same restrictions on resolution (CR 359.3.e, 811.1.d)."""
    from .rules import might

    if hidden is not None and u.location != hidden:
        return False
    if name in HIDDEN or name in ("Rebuke", "Fading Memories"):
        return u.location != BASE
    if name == "Gust":
        return u.location != BASE and might(game, u) <= 3
    if name == "Showstopper":
        return u.owner == owner and u.location == BASE
    if name in ("En Garde", "Retreat", "Ride the Wind", "Flash", "Challenge"):
        return u.owner == owner
    return True


def _tax(game: "Duel", unit: Permanent) -> int:
    from .rules import deflect

    return int(unit.owner != game.actor and deflect(game, unit))


def followups(game: "Duel", action: Action) -> Iterator[Action]:
    """Choose exactly one hit per decision before paying or granting priority.

    A repeated selection still incurs Deflect for *each* hit (CR 809.1.c).
    Reserving the cheapest remaining hits prevents entering a dead-end menu.
    This keeps menu width linear even with six hits and many legal targets.
    """
    if not game.units:
        return
    total, _ = _HITS[action.card]
    chosen = 0 if action.target is None else 1 + len(action.extra)
    remaining = total - chosen - 1
    taxes = {u.id: _tax(game, u) for u in game.units.values()}
    reserve = min(taxes.values()) * remaining
    for uid, tax in taxes.items():
        cost = replace(action.cost, any_power=action.cost.any_power + tax)
        if not can_pay(game.players[game.actor], replace(cost, any_power=cost.any_power + reserve)):
            continue
        if action.target is None:
            yield replace(action, kind="aim", target=uid, cost=cost)
        else:
            yield replace(action, kind="aim" if remaining else "play",
                          extra=(*action.extra, uid), cost=cost)


def actions(game: "Duel", action: Action) -> Iterator[Action]:
    """Expand choices before the common affordability check in rules.card_actions."""
    seat, name = game.actor, action.card
    # Avoid constructing an entire target menu when no branch can pay the
    # base cost. These two spells can reduce it during their declarations.
    if name not in ("Find Your Center", "Call to Glory") and not can_pay(
        game.players[seat], action.cost
    ):
        return
    if name in _HITS:
        yield from followups(game, action)
    elif name in _RAMP or name in ("Stacked Deck", "Sabotage", "Time Warp",
                                    "Unchecked Power", "Unyielding Spirit"):
        # Sabotage has exactly one possible opposing player in Duel.
        yield action
    elif name == "Bullet Time":
        # The battlefield is targeted, its units aren't (CR 355.10.b).
        for field in range(len(game.fields)):
            yield replace(action, destination=field)
    elif name == "Find Your Center":
        discount = 2 if game.players[1 - seat].points >= game.goal - 3 else 0
        yield replace(action, cost=replace(action.cost, energy=max(0, action.cost.energy - discount)))
    elif name == "Meditation":
        yield action
        for u in game._friendly(seat):
            if u.ready:
                yield replace(action, extra=(u.id,))
    elif name in ("Salvage", "Fading Memories"):
        if name == "Salvage":
            yield action  # CR 355.13. "Up to one" can also select no gear.
        else:
            for u in game.units.values():
                if u.location != BASE:
                    yield replace(action, target=u.id, cost=replace(action.cost, any_power=_tax(game, u)))
        for player in game.players:
            for uid in player.gear:
                yield replace(action, target=uid)
    elif name in ("Challenge", "Facebreaker"):
        hidden = action.destination if action.source == "hidden" else None
        for ally in game._friendly(seat):
            for foe in game._friendly(1 - seat):
                if name == "Facebreaker" and (ally.location != foe.location
                        or not _legal(game, name, seat, ally, hidden)):
                    continue
                cost = replace(action.cost, any_power=_tax(game, foe))
                yield replace(action, target=ally.id, extra=(foe.id,), cost=cost)
    elif name == "Flash":
        # "Up to two" includes zero. Each move needs a distinct destination
        # from its origin, so a unit in base is ineligible (CR 355.4, 355.13).
        yield action
        targets = [u.id for u in game._friendly(seat) if u.location != BASE]
        for uid in targets:
            yield replace(action, target=uid, destination=BASE)
        for uid, other in combinations(targets, 2):
            yield replace(action, target=uid, extra=(other,), destination=BASE)
    else:
        hidden = action.destination if action.source == "hidden" else None
        for u in game.units.values():
            if not _legal(game, name, seat, u, hidden):
                continue
            cost = replace(action.cost, any_power=_tax(game, u))
            targeted = replace(action, target=u.id, cost=cost)
            if name in ("Showstopper", "Ride the Wind"):
                for dest in (BASE, 0, 1):
                    if dest != u.location:
                        yield replace(targeted, destination=dest)
            else:
                yield targeted
            if name == "Call to Glory":
                # Ignoring the printed cost preserves the Deflect tax (CR 356).
                for ally in game._friendly(seat):
                    if ally.buff:
                        yield replace(targeted, cost=replace(cost, energy=0, power=0),
                                      extra=(ally.id,))


def pay_additional(game: "Duel", action: Action) -> None:
    """CR 357.2. Non-standard costs stay paid even if the spell is countered."""
    if action.extra and action.card == "Meditation":
        uid, = action.extra
        game.units[uid].ready = False
        game.emit("exhaust", game.actor, unit=uid)
    elif action.extra and action.card == "Call to Glory":
        uid, = action.extra
        game.units[uid].buff = False
        game.emit("spend_buff", game.actor, unit=uid)


def _gear(game: "Duel", uid: int | None) -> Permanent | None:
    return game.players[0].gear.get(uid) or game.players[1].gear.get(uid)


def _facebreaker_targets(game: "Duel", item: Item) -> list[Permanent]:
    """Keep the original targets that meet the per-unit restrictions (CR 359.3.e)."""
    return [u for seat, uid in ((item.owner, item.target), (1 - item.owner, item.extra[0]))
            if (u := game.units.get(uid)) and u.owner == seat
            and _legal(game, item.name, item.owner, u, item.hidden_at)]


def resolution_choices(game: "Duel", item: Item) -> Iterator[Action]:
    """Called once after consecutive passes. No priority during these choices."""
    player = game.players[item.owner]
    if item.name == "Salvage" and _gear(game, item.target):
        # CR 355.12. Targeting and deciding whether to kill are separate.
        yield Action("kill_gear", item.name, target=item.target)
        yield Action("decline", item.name)
    elif item.name == "Facebreaker":
        # CR 355.11.b.1. If the two legal targets have ended up at different
        # battlefields, either singleton is a maximal legal subset.
        targets = _facebreaker_targets(game, item)
        if len(targets) == 2 and targets[0].location != targets[1].location:
            for u in targets:
                yield Action("stun", item.name, target=u.id)
    elif item.name == "Bullet Time":
        # CR 204.3.a, 445.2.c. Power is paid within the instruction and
        # never reserved while opponents have a window to react.
        for amount in count():
            cost = Cost(any_power=amount)
            if not can_pay(player, cost):
                break
            yield Action("pay", item.name, destination=item.location, cost=cost)
    elif item.name == "Stacked Deck":
        seen = tuple(reversed(player.deck[-3:]))
        for name in dict.fromkeys(seen):
            yield Action("keep", name, source=item.name, cards=seen)
    elif item.name == "Sabotage":
        hand = game.reveal_hand(1 - item.owner)
        for name in dict.fromkeys(hand):
            if CARDS[name].type != CardType.UNIT:
                yield Action("recycle", name, source=item.name, cards=hand)


def _challenge(game: "Duel", ally: Permanent, foe: Permanent) -> None:
    from .rules import might

    # CR 418.6.b.3. The units themselves deal damage, so effects granting
    # bonus damage to spells and abilities do not increase it.
    for source, target, amount in ((ally, foe, might(game, ally)), (foe, ally, might(game, foe))):
        if amount:
            target.damage += amount
            game.emit("damage", source.owner, card=source.name, unit=target.id,
                      amount=amount, source=source.id)


def resolve(game: "Duel", item: Item, choice: Action | None = None) -> None:
    from . import rules

    name, seat = item.name, item.owner
    player = game.players[seat]
    u = game.units.get(item.target)
    if u and not _legal(game, name, seat, u, item.hidden_at):
        u = None
    if name in _HITS:
        for uid in (item.target, *item.extra):
            if uid in game.units:
                rules._deal(game, item, game.units[uid], _HITS[name][1])
    elif name == "Facebreaker":
        for target in _facebreaker_targets(game, item):
            if not target.stunned and (choice is None or target.id == choice.target):
                target.stunned = True
                game.emit("stun", seat, unit=target.id)
    elif name == "Salvage":
        gear = _gear(game, item.target)
        if gear and choice and choice.kind == "kill_gear":
            game.kill_gear(gear.owner, gear.id)
        # Its unconditional draw follows in rules.resolve, even on a lost target.
    elif name == "Fading Memories":
        target = u or _gear(game, item.target)
        if target and not target.temporary:
            target.temporary = True
            game.emit("temporary", seat, card=target.name, uid=target.id)
    elif name == "Time Warp":
        game.extra_turns.append(seat)
        game.emit("extra_turn", seat)
    elif name == "Unyielding Spirit":
        game.prevent_damage = True
        game.emit("prevent_damage", seat, card=name)
    elif name == "Unchecked Power":
        for ally in game._friendly(seat):
            if ally.ready:
                ally.ready = False
                game.emit("exhaust", seat, unit=ally.id)
        for target in game.units.values():
            if target.location != BASE:
                rules._deal(game, item, target, 12)
    elif name == "Bullet Time":
        amount = choice.cost.any_power
        if amount:
            rules._payment(game, choice)
            for enemy in game._friendly(1 - seat, item.location):
                rules._deal(game, item, enemy, amount)
    elif name == "Challenge":
        foe = game.units.get(item.extra[0])
        if u and foe and foe.owner != seat:
            _challenge(game, u, foe)
    elif name in _RAMP:
        requested = _RAMP[name]
        shortage = len(player.rune_deck) < requested
        game.channel(seat, requested, ready=False)
        if shortage:
            game.draw(seat, 1)
    elif name == "Find Your Center":
        game.draw(seat, 1)
        game.channel(seat, 1, ready=False)
    elif name == "Meditation":
        game.draw(seat, 2 if item.extra else 1)
    elif name == "Stacked Deck":
        if choice:  # Looking at an empty deck never causes Burn Out.
            cards = player.deck[-3:]
            del player.deck[-3:]
            cards.remove(choice.card)
            player.hand.append(choice.card)
            game.recycle(seat, cards)
    elif name == "Sabotage":
        if choice:
            game.players[1 - seat].hand.remove(choice.card)
            game.recycle(1 - seat, [choice.card], public=True)
    elif name == "Flash":
        targets = (game.units.get(uid) for uid in (item.target, *item.extra))
        game.relocate_many([(target, BASE) for target in targets
                            if target and target.owner == seat and target.location != BASE])
    elif not u:
        # Each remaining spell has a single target. Losing it also ignores
        # the linked instructions, including Hidden Blade's draw (359.3.e.14).
        return
    elif name in ("Gust", "Rebuke", "Retreat"):
        game.bounce(u)
        if name == "Retreat":
            game.channel(u.owner, 1, ready=False)
    elif name == "Hidden Blade":
        game.kill([u], then_draw=(u.owner, 2))
    elif name == "Fight or Flight":
        game.relocate(u, BASE)
    elif name == "Showstopper":
        u.buff = True
        game.relocate(u, item.location)
    elif name == "Ride the Wind":
        game.relocate(u, item.location)
        u.ready = True  # Also readies if a movement restriction intervenes.
    elif name == "En Garde":
        u.modifier += 1 + rules.alone(game, u)
    elif name in ("Call to Glory", "Primal Strength"):
        u.modifier += 3 if name == "Call to Glory" else 7
    else:
        raise AssertionError(f"Unhandled Origins spell: {name}")

"""BO3 battlefield triggers. Only the player making a private choice sees its menu."""

from typing import TYPE_CHECKING, Iterator

from .payment import _recycle
from .state import BASE, Action, Item

if TYPE_CHECKING:
    from .engine import Duel


MONASTERY = "Monastery of Hirana"
SIGIL = "Sigil of the Storm"
SANCTUM = "The Candlelit Sanctum"
TREE = "The Dreaming Tree"
WARRENS = "Zaun Warrens"
CONQUER = frozenset({MONASTERY, SIGIL, SANCTUM, WARRENS})
EFFECTS = CONQUER | {TREE}


def on_spell(game: "Duel", action: Action) -> None:
    """CR 383.4.b. Targeting triggers above the spell, even if it is countered later."""
    if action.target is None:
        return
    seat = game.actor
    # Additional costs are not targets (355.10.c). A spell hitting multiple
    # friendly units can trigger each separate Tree once for this player.
    extra = () if action.card in ("Meditation", "Call to Glory") else action.extra
    items = []
    for uid in (action.target, *extra):
        u = game.units.get(uid)
        if not u or u.owner != seat or u.location == BASE:
            continue
        i = u.location
        field = game.fields[i]
        if field.name != TREE or (i, seat) in game.tree_triggered:
            continue
        game.tree_triggered.add((i, seat))
        # CR 190.6. Drawing is mandatory. The trigger's controller may differ
        # from the player who cast the spell and will draw the card.
        owner = field.controller if field.controller is not None else game.turn_player
        items.append(Item(owner, TREE, "trigger", location=i, ref=str(seat)))
    if items:
        game.triggers.queue(items, game.turn_player)


def monastery_cost(game: "Duel", item: Item) -> Iterator[Action]:
    """CR 383.3.a–b, 702.2.b. Pay on finalization, from any friendly unit."""
    costs = [Action("spend_buff", MONASTERY, target=u.id)
             for u in game._friendly(item.owner) if u.buff]
    if costs:
        yield Action("decline", MONASTERY)
        yield from costs


def resolution_choices(game: "Duel", item: Item) -> Iterator[Action]:
    player = game.players[item.owner]
    if item.name == SIGIL:
        # CR 355.10.f: a compulsory recycle is chosen on resolution.
        for rune in player.runes:
            yield Action("recycle_rune", SIGIL, source=rune.domain, rune_uid=rune.uid)
    elif item.name == WARRENS:
        for card in dict.fromkeys(player.hand):
            yield Action("discard", card, source=WARRENS)
    elif item.name == SANCTUM:
        # Private, top first. Identical copies need no duplicate choices.
        seen = tuple(reversed(player.deck[-2:]))
        if not seen:
            return
        yield Action("keep", seen[0], source=SANCTUM, cards=seen)
        if len(seen) == 2 and seen[0] != seen[1]:
            yield Action("keep", seen[1], source=SANCTUM, cards=seen[::-1])
        for card in dict.fromkeys(seen):
            yield Action("recycle", card, source=SANCTUM, cards=(card,))
        if len(seen) == 2:
            yield Action("recycle", SANCTUM, source=SANCTUM, cards=seen)


def resolve(game: "Duel", item: Item, choice: Action | None) -> None:
    seat = item.owner
    player = game.players[seat]
    if item.name == MONASTERY:
        game.draw(seat, 1)
    elif item.name == TREE:
        game.draw(int(item.ref), 1)
    elif item.name == WARRENS:
        if choice:
            game.discard(seat, choice.card)
        # CR 423.4. With an empty hand skip only the impossible discard.
        game.draw(seat, 1)
    elif item.name == SIGIL:
        if choice:
            rune = next(r for r in player.runes if r.uid == choice.rune_uid)
            _recycle(player, rune)  # No Add ability, so no energy or power.
            game.emit("recycle_rune", seat, rune=rune.uid, domain=rune.domain)
    elif item.name == SANCTUM:
        if not choice:
            return
        if choice.kind == "keep":
            player.deck[-len(choice.cards):] = reversed(choice.cards)
        else:
            top = player.deck[-2:]
            for card in choice.cards:
                top.remove(card)
            player.deck[-2:] = top
            game.recycle(seat, choice.cards)  # CR 417.5 shuffles simultaneous recycles.
    else:
        raise AssertionError(item.name)

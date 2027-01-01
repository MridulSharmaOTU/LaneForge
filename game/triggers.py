"""Pending simultaneous effects and target selection, CR 337, 383, 403, 466."""

from collections import deque
from dataclasses import replace
from typing import TYPE_CHECKING

from . import abilities, field_effects
from .state import Action, Item

if TYPE_CHECKING:
    from .engine import Duel


def rune_limit(item: Item) -> int:
    if item.ref == "temporary":
        return 0
    if item.name == "Sona, Harmonious":
        return 4
    if item.name == "Annie, Dark Child" or (item.name == "Targon's Peak" and item.kind == "delayed"):
        return 2
    return 0


def rune_targets(game: "Duel", item: Item):
    # CR 355.9. Peak says "runes", Sona specifically says "friendly runes".
    for seat, player in enumerate(game.players):
        if item.name != "Sona, Harmonious" or seat == item.owner:
            for rune in player.runes:
                yield seat, rune


class Triggers:
    """Separate ordering from finalization. No priority between pending items."""

    def __init__(self):
        self.groups: deque[list[Item]] = deque()
        self.ordered: deque[Item] = deque()
        self.choices: tuple[Action, ...] = ()
        self.targets_finished = False

    def __bool__(self):
        return bool(self.groups or self.ordered)

    def queue(self, items: list[Item], first: int) -> None:
        # Turn player first except for opening combat, where attacker goes first.
        for seat in (first, 1 - first):
            group = [item for item in items if item.owner == seat]
            if group:
                self.groups.append(group)

    def choose(self, action: Action, game: "Duel") -> None:
        if action.kind == "order":
            group = self.groups[0]
            self.ordered.append(group.pop(self.choices.index(action)))
        elif action.kind == "target":
            self.ordered[0] = abilities.select(game, self.ordered[0], action)
            self.targets_finished = True
        elif action.kind == "spend_buff":
            game.units[action.target].buff = False
            game.emit("spend_buff", game.actor, unit=action.target)
            self.targets_finished = True
        elif action.kind == "decline":
            self.ordered.popleft()
        elif action.kind == "select_rune":
            item = self.ordered[0]
            self.ordered[0] = replace(item, runes=item.runes + (action.rune_uid,))
        else:
            assert action.kind == "finish_targets"
            self.targets_finished = True
        self.choices = ()

    def finalize(self, game: "Duel") -> bool:
        """Return False only when the pending owner must make a decision."""
        while self.groups:
            group = self.groups[0]
            if len(group) > 1:
                game.actor = group[0].owner
                self.choices = tuple(
                    Action("order", x.name, source=str(i), target=x.target, destination=x.location)
                    for i, x in enumerate(group)
                )
                return False
            self.ordered.extend(self.groups.popleft())

        while self.ordered:
            item = self.ordered[0]
            if item.ref != "temporary" and not self.targets_finished and (
                item.name in abilities.TARGETED or item.name == field_effects.MONASTERY
            ):
                options = tuple(field_effects.monastery_cost(game, item)
                                if item.name == field_effects.MONASTERY else abilities.targets(game, item))
                if not options:  # CR 403.4. No legal choice for a required trigger.
                    self.ordered.popleft()
                    continue
                game.actor = item.owner
                self.choices = options
                return False
            limit = rune_limit(item)
            if limit and len(item.runes) < limit and not self.targets_finished:
                # Any subset including ready runes (they can exhaust in response).
                # Select ascending IDs to avoid duplicate permutations.
                game.actor = item.owner
                last = item.runes[-1] if item.runes else 0
                options = [Action("select_rune", item.name, rune_uid=r.uid)
                           for _, r in rune_targets(game, item) if r.uid is not None and r.uid > last]
                if options:
                    self.choices = (Action("finish_targets", item.name), *options)
                    return False
            self.ordered.popleft()
            self.targets_finished = False
            game.chain.append(item)
            game.emit("trigger", item.owner, card=item.name, target=item.target,
                      runes=item.runes, field=item.location, delayed=item.kind == "delayed",
                      **({"extra": item.extra} if item.extra else {}))
        return True

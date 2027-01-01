"""Two-player Duel. Stop only for a required player decision or a victory."""

from collections import Counter
from itertools import combinations
from random import Random
from typing import Iterator

from . import field_effects, rules, spells
from .decks import CARDS, Deck, validate_deck
from .payment import add, add_options, rune_options, can_pay
from .state import BASE, Action, Battlefield, Cost, Item, Permanent, Player, Rune, Showdown
from .triggers import Triggers


class Duel:
    """Authoritative state. Give policies private observations via game.env."""

    def __init__(self, decks: tuple[Deck, Deck], seed: int | None = None,
                 *, manual_add: bool = False):
        if len(decks) != 2:
            raise ValueError("Duel requires two decks")
        for deck in decks:
            validate_deck(deck)
        self.decks = decks
        self.manual_add = manual_add
        self.unordered_reveals = False  # legacy BO1 traces use the original menu order
        self.rng = Random(seed)
        self.players = [
            Player(d.legend, d.champion, list(d.main), list(d.runes)) for d in decks
        ]
        self.fields = [Battlefield(d.battlefields[0] if d.fixed else self.rng.choice(d.battlefields)) for d in decks]
        self.tree_triggered: set[tuple[int, int]] = set()
        self.units: dict[int, Permanent] = {}
        self.next_id = self.next_rune_id = self.next_spell_id = 1
        self.chain: list[Item] = []
        self.triggers = Triggers()
        self.delayed: list[Item] = []
        self.resolving: tuple[Action, ...] = ()
        self.aiming: Action | None = None
        self.dying: list[Permanent] = []
        self.rescues: tuple[Action, ...] = ()
        self.then_draw: tuple[int, int] | None = None
        self.pending_spell: Item | None = None
        self.passed_priority = False
        self.showdown: Showdown | None = None
        self.contested: dict[int, int] = {}  # field -> actual challenger
        self.staged: tuple[int, ...] = ()
        self.rotate_focus = False
        self.moving: tuple[int, ...] = ()
        self.destination: int | None = None
        self.winner: int | None = None
        self.turn = 0
        self.turns_taken = [0, 0]
        self.extra_turns: list[int] = []
        self.prevent_damage = False
        self.turn_phase = "setup"
        self.events: list[dict] = []
        for p in self.players:
            self.rng.shuffle(p.deck)
            self.rng.shuffle(p.rune_deck)
        self.actor = self.turn_player = 0 if all(d.fixed for d in decks) else self.rng.randrange(2)
        self.next_regular = 1 - self.turn_player
        for seat, p in enumerate(self.players):
            self.emit("setup", seat, legend=p.legend, champion=p.champion,
                      battlefield=self.fields[seat].name, main=len(p.deck), runes=len(p.rune_deck))
            self.draw(seat, 4)

    def emit(self, kind: str, player: int | None, **data) -> None:
        """Public facts only. Private choices belong in the acting player's menu."""
        self.events.append(dict(turn=self.turn, kind=kind, player=player, **data))

    def reveal_hand(self, seat: int) -> tuple[str, ...]:
        hand = self.players[seat].hand
        shown = tuple(sorted(hand) if self.unordered_reveals else hand)
        self.emit("reveal", seat, cards=shown, zone="hand")
        return shown

    def _phase(self, name: str) -> None:
        self.turn_phase = name
        self.emit("phase", self.turn_player, phase=name)

    @property
    def goal(self) -> int:
        return 8 + sum(f.name == "Aspirant's Climb" for f in self.fields)

    @property
    def beginning(self) -> bool:
        return self.turn_phase in ("beginning", "scoring")

    @property
    def phase(self) -> str:
        if self.winner is not None:
            return "finished"
        if not self.turn:
            return "mulligan"
        if self.rescues:
            return "replacement"
        if self.aiming:
            return "aim"
        if self.moving:
            return "group"
        if self.triggers.choices:
            if self.triggers.groups:
                return "order"
            return "target_runes" if self.triggers.choices[0].kind == "finish_targets" else "target"
        if self.resolving:
            return "resolve"
        if self.staged:
            return "select_showdown"
        if self.chain:
            return "chain"
        if self.showdown:
            return "assign" if self.showdown.stage == "assign" else "showdown"
        return self.turn_phase

    @property
    def priority(self) -> int | None:
        return self.actor if self.phase in ("main", "showdown", "chain") else None

    def legal_actions(self) -> tuple[Action, ...]:
        return tuple(self._choices())

    def _choices(self) -> Iterator[Action]:
        p = self.players[self.actor]
        if self.winner is not None:
            return
        if not self.turn:
            for n in range(3):
                for cards in sorted(set(combinations(sorted(p.hand), n))):
                    yield Action("mulligan", cards=cards)
            return
        if self.rescues:
            yield from self.rescues
            return
        if self.aiming:
            yield from spells.followups(self, self.aiming)
            return
        if self.moving:
            yield Action("commit", destination=self.destination)
            yield from self._moves(self.destination, self.moving[-1])
            return
        if self.triggers.choices or self.resolving:
            yield from self.triggers.choices or self.resolving
            return
        if self.staged:
            for field in self.staged:
                yield Action("select_showdown", destination=field)
            return
        if self.showdown and self.showdown.stage == "assign":
            for u in self._victims():
                yield Action("assign", target=u.id)
            return
        if self.chain or self.showdown:
            yield Action("pass")
        else:
            assert self.turn_phase == "main" and self.actor == self.turn_player
            yield Action("end")
            for destination in (BASE, 0, 1):
                yield from self._moves(destination)
        yield from rules.card_actions(self)
        if self.manual_add:
            for mode, source in add_options(p):
                if not source.endswith(" Rune"):
                    yield Action("add", card=source, source=mode)
            for mode, source, uid in rune_options(p):
                yield Action("add", card=source, source=mode, rune_uid=uid)

    def apply(self, action: Action) -> None:
        """Reject an inadmissible action before any changes, including to RNG."""
        choices = self.legal_actions()
        if type(action) is not Action or action not in choices:
            raise ValueError(f"Illegal action during {self.phase}: {action!r}")
        self._execute(choices[choices.index(action)])

    def _execute(self, action: Action) -> None:
        self.events.clear()
        self._take(action)
        if self.winner is not None:
            for index in range(len(self.fields)):
                self._reveal_hidden(index)
            self.emit("victory", self.winner, points=tuple(p.points for p in self.players))
        elif self.priority is not None:
            self.emit("priority", self.actor, window=self.phase)

    def _take(self, action: Action) -> None:
        if action.kind == "mulligan":
            self._mulligan(action.cards)
        elif action.kind == "aim":
            self.aiming = action
        elif self.rescues:
            self._rescue(action)
            self._finish_deaths()
            self._advance()
        elif self.triggers.choices:
            self.triggers.choose(action, self)
            self._advance()
        elif self.resolving:
            self.resolving = ()
            self._resolve(action)
        elif action.kind == "select_showdown":
            self.staged = ()
            self._open(action.destination)
            self._advance()
        elif action.kind == "end":
            self._end_turn()
        elif action.kind in ("move", "join", "commit"):
            self._move(action)
        elif action.kind == "assign":
            self._assign(action.target)
        elif action.kind == "pass":
            self._pass()
        elif action.kind == "add":
            add(self.players[self.actor], action.source, action.card, rune_uid=action.rune_uid)
            self.emit("add", self.actor, source=action.card, mode=action.source,
                      rune=action.rune_uid)
            self.passed_priority = False
            if self.showdown and not self.chain:
                self.showdown.passes = 0
        else:
            if self.showdown and not self.chain:
                # Add resolves immediately and never passes Focus (430.2.a).
                self.rotate_focus = action.card != "Malzahar, Fanatic" or action.kind == "play"
                self.showdown.passes = 0
            self.aiming = None
            rules.play(self, action)
            self._advance()

    # Setup, turn loop and mandatory actions (CR 110–118, 315–317, 417, 431–432, 487).

    def _mulligan(self, cards: tuple[str, ...]) -> None:
        p = self.players[self.actor]
        aside = list(cards)
        for name in aside:
            p.hand.remove(name)
        self.draw(self.actor, len(aside))
        self.rng.shuffle(aside)
        p.deck[:0] = aside
        self.emit("mulligan", self.actor, count=len(aside))
        self.actor = 1 - self.actor
        if self.actor == self.turn_player:
            self._start_turn()
            self._advance()

    def channel(self, seat: int, amount: int, *, ready: bool = True) -> None:
        p = self.players[seat]
        domains = []
        for _ in range(min(amount, len(p.rune_deck))):
            domain = CARDS[p.rune_deck.pop()].domain.value
            domains.append(domain)
            p.runes.append(Rune(domain, ready, self.next_rune_id))
            self.next_rune_id += 1
        self.emit("channel", seat, requested=amount, count=len(domains),
                  domains=tuple(domains), ready=ready)

    def draw(self, seat: int, amount: int) -> None:
        p, other = self.players[seat], self.players[1 - seat]
        while amount:
            if not p.deck:
                p.deck, p.trash = p.trash, []
                self.rng.shuffle(p.deck)
                other.points += 1
                if not p.deck:
                    # CR 432.3. The second and subsequent Burn Outs check victory
                    # immediately. Compress this forced loop into one event.
                    extra = max(1, self.goal - other.points, p.points + 1 - other.points)
                    other.points += extra
                    self.emit("burn_out", seat, points=extra + 1, recycled=0)
                    self.winner = 1 - seat
                    return
                self.emit("burn_out", seat, points=1, recycled=len(p.deck))
            count = min(amount, len(p.deck))
            for _ in range(count):
                p.hand.append(p.deck.pop())
            self.emit("draw", seat, count=count)
            amount -= count

    def _start_turn(self) -> None:
        self.turn += 1
        self.tree_triggered.clear()
        self.actor = seat = self.turn_player
        self.turns_taken[seat] += 1
        p = self.players[seat]
        self._phase("awaken")
        p.legend_ready = True
        for obj in [*p.gear.values(), *p.runes, *self._friendly(seat)]:
            obj.ready = True
        self._phase("beginning")
        # CR 816. Snapshot each Temporary permanent once before scoring.
        # Its printed triggers and the granted kill trigger are independent.
        items = [Item(seat, u.name, "trigger", u.id, ref="temporary")
                 for u in (*self._friendly(seat), *p.gear.values()) if u.temporary]
        if self.turns_taken[seat] == 1:
            # CR 190.6. A controlled Obelisk's owner can differ from the
            # "that player" instructed to channel on their first turn.
            items.extend(Item(seat if f.controller is None else f.controller,
                              f.name, "trigger", location=i)
                         for i, f in enumerate(self.fields) if f.name in ("Obelisk of Power", "The Arena's Greatest"))
        self.triggers.queue(items, seat)

    def _progress_turn(self) -> None:
        """Advance one mandatory step. _advance drains chains between steps."""
        self.actor = seat = self.turn_player
        if self.turn_phase == "beginning":
            self._phase("scoring")
            holds = []
            for i, f in enumerate(self.fields):
                if f.controller == seat:
                    self._score(seat, i, hold=True)
                    if f.name == "Grove of the God-Willow":
                        holds.append(Item(seat, f.name, "trigger", location=i))
            self.triggers.queue(holds, seat)
        elif self.turn_phase == "scoring":
            self._phase("channel")
            second_first_turn = self.turns_taken[seat] == 1 and self.turn != 1
            self.channel(seat, 3 if second_first_turn else 2)
        elif self.turn_phase == "channel":
            self._phase("draw")
            self.draw(seat, 1)
        elif self.turn_phase == "draw":
            self._phase("main")
            self._empty_pools()
        elif self.turn_phase == "ending":
            self._phase("expiration")
            self._expire()
        elif self.turn_phase == "expiration":
            # CR 317.2.f. Revisit expiration if it produced a new chain.
            if self.repeat_expiration:
                self._expire()
            else:
                # CR 735–738. The most recently inserted extra turn goes
                # first. Extra turns leave the normal turn queue intact.
                if self.extra_turns:
                    self.turn_player = self.extra_turns.pop()
                else:
                    self.turn_player = self.next_regular
                    self.next_regular = 1 - self.turn_player
                self._start_turn()
        else:
            raise AssertionError(self.turn_phase)

    def _end_turn(self) -> None:
        self._phase("ending")
        items = [Item(self.turn_player, u.name, "trigger", u.id)
                 for u in self._friendly(self.turn_player)
                 if u.location != BASE and u.name == "Sona, Harmonious"]
        p = self.players[self.turn_player]
        if p.legend == "Annie, Dark Child":
            items.append(Item(self.turn_player, p.legend, "trigger"))
        items.extend(Item(self.turn_player, g.name, "trigger", g.id)
                     for g in p.gear.values() if g.name == "Dazzling Aurora")
        self.triggers.queue(items + self.delayed, self.turn_player)
        self.delayed.clear()
        self._advance()

    def _heal_all(self) -> None:
        healed = tuple(u.id for u in self.units.values() if u.damage)
        for u in self.units.values():
            u.damage = 0
        self.emit("heal_all", None, healed=healed)

    def _empty_pools(self) -> None:
        for p in self.players:
            p.energy = 0
            p.power.clear()
        self.emit("empty_pools", None)

    def _expire(self) -> None:
        self.kill(self._lethals())
        self._heal_all()
        self.prevent_damage = False
        for u in self.units.values():
            u.modifier = u.assault = 0
            u.stunned = u.gained_ganking = u.moved = False
        for p in self.players:
            p.confront = False
            p.played = p.resolved = 0
            p.scored.clear()
        # Capture both boards before a single decision advances through the
        # next beginning (including Sprite expiry or a new hold).
        self.emit("expire", None, might=tuple(
            sum(rules.might(self, u) for u in self._friendly(s)) for s in (0, 1)
        ))
        self._empty_pools()
        self.repeat_expiration = bool(self.chain or self.triggers)

    def _won(self) -> bool:
        a, b = (p.points for p in self.players)
        if max(a, b) >= self.goal and a != b:
            self.winner = 0 if a > b else 1
        return self.winner is not None

    def _score(self, seat: int, field: int, *, hold: bool) -> None:
        """A Conquer can score and trigger even when it awards a draw (CR 473)."""
        p = self.players[seat]
        if field in p.scored:
            return
        p.scored.add(field)
        gain = hold or p.points < self.goal - 1 or len(p.scored) == len(self.fields)
        self.emit("score", seat, field=field, method="hold" if hold else "conquer", points=int(gain))
        if gain:
            p.points += 1
        else:
            self.draw(seat, 1)
        if not hold:
            items = [Item(seat, u.name, "trigger", u.id)
                     for u in self._friendly(seat, field) if u.name in (
                         "Kai'Sa, Survivor", "Qiyana, Victorious", "Sett, Brawler", "Vayne, Hunter")]
            if p.legend == "Sett, The Boss":
                items.append(Item(seat, p.legend, "trigger"))
            f = self.fields[field]
            if f.name == "Targon's Peak" or f.name in field_effects.CONQUER:
                items.append(Item(seat, f.name, "trigger", location=field))
            self.triggers.queue(items, self.turn_player)

    # Declare a group by ascending public id. Every subset is represented, and
    # no unit moves or exhausts before the single atomic commitment (CR 144).

    def _friendly(self, seat: int, location: int | None = None) -> Iterator[Permanent]:
        return (u for u in self.units.values() if u.owner == seat and
                (location is None or u.location == location))

    def _moves(self, dest: int, after: int = 0) -> Iterator[Action]:
        for u in self._friendly(self.actor):
            if u.id <= after or not u.ready or dest == u.location:
                continue
            if u.location != BASE:
                origin = self.fields[u.location].name
                if dest == BASE and origin == "Vilemaw's Lair":
                    continue
                if dest != BASE and not rules.ganking(self, u):
                    continue
            yield Action("join" if after else "move", target=u.id, destination=dest)

    def _move(self, action: Action) -> None:
        dest = action.destination
        if action.kind != "commit":
            self.destination = dest
            self.moving += (action.target,)
            if any(self._moves(dest, action.target)):
                return
        self.emit("move", self.actor, units=self.moving, destination=dest)
        moved = [self.units[uid] for uid in self.moving]
        for u in moved:
            u.ready = False
            u.location = dest
        self._moved(moved)
        self.moving = ()
        self.destination = None
        self.contest(dest, self.actor)
        self._advance()

    def _moved(self, units: list[Permanent]) -> None:
        items = []
        for u in units:
            if u.name == "Traveling Merchant" or (u.name == "Miss Fortune, Captain" and not u.moved):
                items.append(Item(u.owner, u.name, "trigger", u.id))
            u.moved = True
        # CR 144.3, 412.4. A grouped move is one player action. An effect
        # moving an enemy unit is the action of the effect's controller.
        destinations = {u.location for u in units if u.location != BASE}
        if destinations:
            for bear in self._friendly(1 - self.actor):
                if bear.name == "Volibear, Imposing":
                    items.extend(Item(bear.owner, bear.name, "trigger", bear.id, location=field)
                                 for field in sorted(destinations) if field != bear.location)
        self.triggers.queue(items, self.turn_player)

    def relocate(self, unit: Permanent, dest: int) -> None:
        """Effect Move. A Recall, including a death replacement, bypasses this."""
        self.relocate_many([(unit, dest)])

    def relocate_many(self, moves: list[tuple[Permanent, int]]) -> None:
        moved = []
        for unit, dest in moves:
            if unit.location == dest or (dest == BASE and unit.location != BASE and
                                         self.fields[unit.location].name == "Vilemaw's Lair"):
                continue
            unit.location = dest
            self.contest(dest, unit.owner)
            self.emit("effect_move", unit.owner, unit=unit.id, destination=dest)
            moved.append(unit)
        self._moved(moved)

    def bounce(self, unit: Permanent) -> None:
        del self.units[unit.id]
        if unit.name not in rules.TOKENS:
            self.players[unit.owner].hand.append(unit.name)
        self.emit("return", unit.owner, card=unit.name, uid=unit.id)

    def discard(self, seat: int, name: str) -> None:
        p = self.players[seat]
        p.hand.remove(name)
        p.trash.append(name)
        self.emit("discard", seat, card=name)
        if name == "Scrapheap":
            self.triggers.queue([Item(seat, name, "trigger")], self.turn_player)

    def recycle(self, seat: int, names, *, public=False) -> None:
        cards = list(names)
        self.rng.shuffle(cards)
        self.players[seat].deck[:0] = cards
        self.emit("recycle", seat, count=len(cards), **({"cards": tuple(names)} if public else {}))

    def contest(self, dest: int, seat: int) -> None:
        if dest != BASE and self.fields[dest].controller != seat:
            if not self.showdown or self.showdown.field != dest:
                self.contested.setdefault(dest, seat)

    def enter(self, name: str, seat: int, location: int, ready: bool) -> Permanent:
        obj = Permanent(self.next_id, name, seat, location, ready)
        self.next_id += 1
        category = CARDS[name].type.value
        if category == "Gear":
            self.players[seat].gear[obj.id] = obj
        else:
            self.units[obj.id] = obj
            self.contest(location, seat)
        self.emit("enter", seat, card=name, uid=obj.id, category=category,
                  token=name in rules.TOKENS, location=location, ready=ready)
        return obj

    # Priority, Focus and cleanups (CR 318–324, 337–348, 383, 468).

    def kill(self, victims: list[Permanent], *, then_draw: tuple[int, int] | None = None) -> None:
        """Snapshot simultaneous deaths. CR 369–373 interrupt before removing anyone."""
        assert not self.dying
        self.dying = victims.copy()
        self.declined = set()
        self.then_draw = then_draw
        self._finish_deaths()

    def _finish_deaths(self) -> None:
        for seat in (self.turn_player, 1 - self.turn_player):
            if seat in self.declined:
                continue
            p = self.players[seat]
            while True:
                group = [u for u in self.dying if u.owner == seat]
                glass = next((g for g in p.gear.values() if g.name == "Zhonya's Hourglass"), None)
                options = []
                if glass:
                    options.extend(Action("save", glass.name, str(glass.id), u.id) for u in group)
                if (p.legend == "Sett, The Boss" and p.legend_ready and
                        can_pay(p, Cost(any_power=1))):
                    options.extend(Action("save", p.legend, "legend", u.id, cost=Cost(any_power=1))
                                   for u in group if u.buff)
                    if options and not glass:
                        options.append(Action("decline", p.legend))
                if not options:
                    break
                self.actor = seat
                if len(options) > 1:
                    self.rescues = tuple(options)
                    return
                self._rescue(options[0])
        victims, self.dying = self.dying, []
        self.triggers.queue([Item(u.owner, u.name, "trigger", u.id)
                             for u in victims if u.name in rules.DEATHKNELL], self.turn_player)
        for u in victims:
            del self.units[u.id]
            self.emit("kill", u.owner, card=u.name, uid=u.id)
            if u.name not in rules.TOKENS:
                self.players[u.owner].trash.append(u.name)

        if self.then_draw:
            self.draw(*self.then_draw)
            self.then_draw = None
        if self.pending_spell:
            rules.finish_spell(self, self.pending_spell)
            self.pending_spell = None

    def _rescue(self, action: Action) -> None:
        self.rescues = ()
        if action.kind == "decline":
            # Decline protecting any of this player's simultaneous victims.
            self.declined.add(self.actor)
            return
        unit = self.units[action.target]
        self.dying.remove(unit)
        if action.source == "legend":
            rules._payment(self, action)
            self.players[unit.owner].legend_ready = False
            unit.buff = False
        else:
            self.kill_gear(unit.owner, int(action.source))
        unit.damage = 0
        unit.ready = False
        unit.location = BASE
        self.emit("save", unit.owner, card=action.card, uid=unit.id)

    def kill_gear(self, owner: int, uid: int) -> None:
        p = self.players[owner]
        gear = p.gear.pop(uid)
        p.trash.append(gear.name)
        self.emit("kill", owner, card=gear.name, uid=uid)
        if gear.name == "Scrapheap":
            self.triggers.queue([Item(owner, gear.name, "trigger", uid)], self.turn_player)

    def _lethals(self) -> list[Permanent]:
        return [u for u in self.units.values() if u.damage and u.damage >= rules.might(self, u)]

    def _reveal_hidden(self, index: int) -> None:
        """CR 422.4. Disclose facedown cards on a zone change or at game end."""
        field = self.fields[index]
        if field.hidden:
            self.emit("reveal", field.controller, field=index,
                      cards=tuple(name for name, _ in field.hidden))

    def _control(self, index: int, owner: int | None) -> None:
        field = self.fields[index]
        old = field.controller
        if old == owner:
            return
        self._reveal_hidden(index)
        field.controller = owner
        self.emit("control", owner, field=index, previous=old)
        if old is not None:
            self.players[old].trash.extend(name for name, _ in field.hidden)
            field.hidden.clear()
        if owner is not None:
            self._score(owner, index, hold=False)

    def _designate(self, fight: Showdown) -> None:
        """CR 323.2 and 383.4. Trigger once per entering unit, even mid-combat."""
        items = []
        for u in self.units.values():
            if u.location != fight.field or u.id in fight.designated:
                continue
            fight.designated.add(u.id)
            attack = u.owner == fight.attacker
            self.emit("designate", u.owner, unit=u.id, role="attacker" if attack else "defender")
            if attack and u.name in rules.ATTACK_TRIGGERS:
                items.append(Item(u.owner, u.name, "trigger", u.id, location=fight.field))
            if rules.alone(self, u):
                items.extend(Item(u.owner, gear.name, "trigger", u.id)
                             for gear in self.players[u.owner].gear.values()
                             if gear.name == "Mask of Foresight")
        if not fight.defended:
            fight.defended = True
            field = self.fields[fight.field]
            if field.name == "Reaver's Row":
                items.append(Item(1 - fight.attacker, field.name, "trigger", location=fight.field))
        self.triggers.queue(items, fight.attacker)

    def _cleanup(self) -> None:
        if self._won():
            return
        fight = self.showdown
        if fight and fight.combat:
            self._designate(fight)
        while victims := self._lethals():
            self.kill(victims)
            if self.rescues:
                return
        for i, f in enumerate(self.fields):
            if fight and fight.field == i and fight.stage != "finish":
                continue
            # Pending effects already close the state, even before finalization.
            if not self.chain and not self.triggers and f.controller is not None:
                if not any(self._friendly(f.controller, i)):
                    self._control(i, None)
            if i in self.contested and not any(self._friendly(self.contested[i], i)):
                del self.contested[i]
                for u in self.units.values():
                    if u.location == i:
                        self.contest(i, u.owner)

    def _open(self, dest: int) -> None:
        seat = self.contested.pop(dest)
        combat = any(self._friendly(1 - seat, dest))
        self.showdown = Showdown(dest, seat, combat, seat)
        self.emit("showdown", seat, field=dest, combat=combat)
        self.emit("focus", seat, field=dest)

    def _advance(self) -> None:
        """Drain mandatory tasks. Stop for limited decisions, priority or victory."""
        self.passed_priority = False
        while True:
            if self.rescues:
                return
            if self.showdown and self.showdown.stage == "healing":
                self._after_lethals()
            self._cleanup()
            if self.winner is not None or self.rescues:
                return
            if self.triggers and not self.triggers.finalize(self):
                return
            if self.chain:
                self.actor = self.chain[-1].owner
                return
            fight = self.showdown
            if fight is None:
                if self.contested:
                    # CR 323.11–12. Non-combat first. Choose only among equals.
                    choices = tuple(i for i, seat in self.contested.items()
                                    if not any(self._friendly(1 - seat, i))) or tuple(self.contested)
                    if len(choices) > 1:
                        self.staged = choices
                        self.actor = self.turn_player
                        return
                    self._open(choices[0])
                    continue
                if self.turn_phase == "main":
                    self.actor = self.turn_player
                    return
                self._progress_turn()
                continue
            if fight.stage == "open":
                if self.rotate_focus:
                    fight.focus = 1 - fight.focus
                    self.rotate_focus = False
                    self.emit("focus", fight.focus, field=fight.field)
                if not fight.combat and all(any(self._friendly(s, fight.field)) for s in (0, 1)):
                    # CR 323.13, 466.2.c.1.b. Preserve current Focus on promotion.
                    fight.combat = True
                    self.emit("promote", fight.attacker, field=fight.field)
                    continue
                self.actor = fight.focus
                return
            if fight.stage == "result":
                self._result(fight)
                continue
            assert fight.stage == "finish"
            # CR 468.6–7. Preserve combat roles through conquer triggers.
            if fight.combat:
                self.emit("combat_end", None, field=fight.field)
            self.showdown = None

    def _result(self, fight: Showdown) -> None:
        # CR 468.3. Determine combat outcome AFTER all death triggers and
        # responses. Combat result, establishing control and scoring are distinct.
        owners = {u.owner for u in self.units.values() if u.location == fight.field}
        survivor = next(iter(owners)) if len(owners) == 1 else None
        if fight.combat:
            winner = None if fight.recalled else survivor
            reason = ("recall" if fight.recalled else "both" if len(owners) == 2
                      else "empty" if not owners else "sole_survivor")
            self.emit("combat_result", winner, field=fight.field, reason=reason)
        else:
            self.emit("showdown_result", survivor, field=fight.field)
        fight.stage = "finish"
        if len(owners) == 2:
            self.contested[fight.field] = fight.attacker
        else:
            self._control(fight.field, survivor)

    def _resolve(self, choice: Action | None = None) -> None:
        item = self.chain.pop()
        self.emit("resolve", item.owner, card=item.name, category=item.kind)
        rules.resolve(self, item, choice)
        self._advance()

    def _pass(self) -> None:
        self.emit("pass", self.actor, window="chain" if self.chain else "showdown")
        if self.chain:
            if not self.passed_priority:
                self.passed_priority = True
                self.actor = 1 - self.actor
                return
            self.passed_priority = False
            top = self.chain[-1]
            self.actor = top.owner
            self.resolving = tuple(rules.resolution_choices(self, top))
            if self.resolving:
                self.actor = top.owner
                return
            self._resolve()
            return
        fight = self.showdown
        if not fight.passes:
            fight.passes = 1
            fight.focus = self.actor = 1 - self.actor
            self.emit("focus", self.actor, field=fight.field)
            return
        self.emit("showdown_close", None, field=fight.field)
        if not fight.combat:
            fight.stage = "result"
            self._advance()
        elif all(any(self._friendly(s, fight.field)) for s in (0, 1)):
            fight.stage = "assign"
            self._begin_assignment(fight.attacker)
        else:
            self._combat_cleanup()

    # CR 467. Assign attacker first and respect Tank. Mark no damage until
    # both sides complete assignment, even when a unit has lethal assigned.

    def _victims(self) -> list[Permanent]:
        fight = self.showdown
        units = [u for u in self._friendly(1 - self.actor, fight.field)
                 if u.id not in fight.assigned]
        return [u for u in units if u.name in rules.TANK] or units

    def _begin_assignment(self, seat: int) -> None:
        fight = self.showdown
        self.actor = seat
        fight.remaining = sum(rules.might(self, u) for u in self._friendly(seat, fight.field)
                              if not u.stunned)
        self.emit("combat_total", seat, amount=fight.remaining, field=fight.field)
        if not fight.remaining:
            self._next_side()

    def _assign(self, uid: int) -> None:
        fight = self.showdown
        u = self.units[uid]
        amount = fight.remaining
        if any(v.id != uid and v.id not in fight.assigned
               for v in self._friendly(u.owner, fight.field)):
            amount = min(amount, max(1, rules.might(self, u) - u.damage))
        fight.assigned[uid] = amount
        fight.remaining -= amount
        self.emit("assign", self.actor, target=uid, amount=amount)
        if not fight.remaining:
            self._next_side()

    def _next_side(self) -> None:
        fight = self.showdown
        if self.actor == fight.attacker:
            self._begin_assignment(1 - self.actor)
        else:
            for uid, amount in fight.assigned.items():
                self.units[uid].damage += amount
            self.emit("combat_damage", None, assigned=tuple(fight.assigned.items()))
            self._combat_cleanup()

    def _combat_cleanup(self) -> None:
        fight = self.showdown
        fight.stage = "healing"
        self.kill(self._lethals())
        self._advance()

    def _after_lethals(self) -> None:
        fight = self.showdown
        self._heal_all()
        if any(self._friendly(1 - fight.attacker, fight.field)):
            for u in self._friendly(fight.attacker, fight.field):
                u.location = BASE  # Recall is not a Standard Move.
                fight.recalled = True
                self.emit("recall", u.owner, uid=u.id)
        fight.stage = "result"

    def check_invariants(self) -> None:
        """Debug checks independent of the policy, usable after every decision."""
        assert len(self.players) == len(self.decks) == len(self.fields) == 2
        assert self.actor in (0, 1) and self.turn_player in (0, 1)
        if self.phase == "main":
            assert self.priority == self.turn_player
        elif self.phase == "chain" and not self.manual_add:  # Add can restart passes from either seat.
            top = self.chain[-1].owner
            assert self.priority == (1 - top if self.passed_priority else top)
        elif self.phase == "showdown":
            assert self.priority == self.showdown.focus
        rune_ids = [r.uid for p in self.players for r in p.runes]
        assert len(set(rune_ids)) == len(rune_ids)
        assert all(uid is not None and 0 < uid < self.next_rune_id for uid in rune_ids)
        assert all(u.id == uid and u.owner in (0, 1) for uid, u in self.units.items())
        for seat, (p, deck) in enumerate(zip(self.players, self.decks)):
            assert p.legend == deck.legend and p.champion in (None, deck.champion)
            assert all(g.owner == seat and g.location == BASE and g.id == uid
                       for uid, g in p.gear.items())
            cards = [*p.deck, *p.hand, *p.trash, *p.banishment, *(g.name for g in p.gear.values()),
                     *(u.name for u in self._friendly(seat) if u.name not in rules.TOKENS)]
            if p.champion:
                cards.append(p.champion)
            if self.pending_spell and self.pending_spell.owner == seat:
                cards.append(self.pending_spell.name)
            cards.extend(x.name for x in self.chain if x.kind == "spell" and x.owner == seat)
            for f in self.fields:
                if f.controller == seat:
                    cards.extend(name for name, _ in f.hidden)
            assert Counter(cards) == Counter((*deck.main, deck.champion))
            assert Counter([*p.rune_deck, *(r.domain + " Rune" for r in p.runes)]) == Counter(deck.runes)
            assert p.energy >= 0 and all(v >= 0 for v in p.power.values())
            assert p.scored <= {0, 1}
        for i, f in enumerate(self.fields):
            assert len(f.hidden) <= 1 + int(f.name == "Bandle Tree")
            assert not f.hidden or f.controller is not None
            if self.winner is None and not self.rescues and not self.chain and not self.triggers and i not in self.contested and not (
                self.showdown and self.showdown.field == i
            ):
                assert {u.owner for u in self.units.values() if u.location == i} == (
                    set() if f.controller is None else {f.controller}
                )
        assert all(u.location in (BASE, 0, 1) for u in self.units.values())
        # Victory is checked before lethal damage in cleanup (CR 323.1).
        assert self.winner is not None or self.rescues or not self._lethals()
        assert bool(self.legal_actions()) == (self.winner is None)

"""Choices and explicit effects for supported Origins cards (CR 002).

The catalog supplies costs, tags and stats. Timing belongs to the particular
effect. A Seal's Reaction ability does not give the gear itself Reaction.
"""

from dataclasses import replace
from typing import TYPE_CHECKING, Iterator

from .card_catalog import CardType
from .decks import CARDS
from .payment import can_pay, pay
from .state import BASE, Action, Cost, Item, Permanent
from .triggers import rune_targets

if TYPE_CHECKING:
    from .engine import Duel


ACCELERATE = {"Blazing Scorcher", "Legion Rearguard", "Kai'Sa, Survivor",
              "Lee Sin, Centered", "Tasty Faefolk"}
TANK = {"Shen, Kinkou", "Lecturing Yordle", "Sunlit Guardian"}
SHIELD = {"Shen, Kinkou": 2, "Jeweled Colossus": 1, "Stalwart Poro": 1, "Sunlit Guardian": 1}
COUNTER = {"Defy", "Wind Wall"}
REACTION = {"Consult the Past", "Smoke Screen", "Stupefy", "Shen, Kinkou",
            "Flurry of Blades", "Discipline", "Cannon Barrage", *COUNTER}
HIDDEN = {"Consult the Past", "Sprite Call", "Pakaa Cub"}
ACTION = {"Cleave", "Hextech Ray", "Void Seeker", "Thermo Beam", "Sprite Call",
          "Falling Comet", "Grand Strategem", "Confront", "Rune Prison"}
DAMAGE = {"Iron Ballista": 2, "Hextech Ray": 3, "Void Seeker": 4, "Falling Comet": 6}
TARGET_UNIT = {*DAMAGE, "Cleave", "Vengeance", "Smoke Screen", "Stupefy", "Discipline",
               "Rune Prison", "Charm"}
DRAW = {"Void Seeker": 1, "Stupefy": 1, "Consult the Past": 2, "Progress Day": 4,
        "Watchful Sentry": 1, "Lecturing Yordle": 1, "Kai'Sa, Survivor": 1,
        "Discipline": 1, "Grove of the God-Willow": 1, "Confront": 1, "Tasty Faefolk": 1}
DEATHKNELL = {"Watchful Sentry", "Soaring Scout", "Tasty Faefolk"}
PLAY_TRIGGERS = {"Lecturing Yordle", "Jeweled Colossus", "Sprite Mother", "Faithful Manufactor"}
LEGION_TRIGGERS = {"Darius, Executioner", "Trifarian Gloryseeker", "Vanguard Captain"}
ATTACK_TRIGGERS = {"Dune Drake", "Warwick, Hunter", "Anivia, Primal"}
TOKENS = {"Sprite", "Recruit"}
DEFLECT = {"Pouty Poro", "Deadbloom Predator"}


def alone(game: "Duel", unit: Permanent) -> bool:
    return not any(u is not unit and u.owner == unit.owner and u.location == unit.location
                   for u in game.units.values())


def ganking(game: "Duel", unit: Permanent) -> bool:
    return ((unit.location != BASE and game.fields[unit.location].name == "Windswept Hillock")
            or (unit.name == "Bilgewater Bully" and unit.buff))


def might(game: "Duel", unit: Permanent) -> int:
    """Effective Might for damage, lethal and public observations (CR 143, 479)."""
    value = CARDS[unit.name].might + unit.modifier + int(unit.buff)
    if unit.name == "Draven, Showboat":
        value += game.players[unit.owner].points
    if unit.name == "Wizened Elder" and unit.buff:
        value += 1
    if unit.location != BASE and game.fields[unit.location].name == "Trifarian War Camp":
        value += 1
    fight = game.showdown
    attacking = False
    if fight and fight.combat and fight.field == unit.location:
        if unit.name == "Wielder of Water" and alone(game, unit):
            value += 2
        attacking = unit.owner == fight.attacker
        if attacking:
            value += unit.assault + int(unit.name in ("Petty Officer", "Daring Poro"))
        else:
            value += SHIELD.get(unit.name, 0)
    for ally in game.units.values():
        if ally is unit or ally.owner != unit.owner or ally.location != unit.location:
            continue
        if ally.name == "Darius, Executioner" or (attacking and ally.name == "Captain Farron"):
            value += 1
        if ally.name == "Lee Sin, Centered" and unit.location != BASE and unit.buff:
            value += 2
    return max(0, value)


def valid_target(name: str, unit: Permanent, seat: int) -> bool:
    if name == "Charm":
        return unit.owner != seat
    if name == "Lee Sin, Blind Monk":
        return unit.owner == seat
    return name not in DAMAGE or unit.location != BASE


def targeted(game: "Duel", action: Action) -> Iterator[Action]:
    """CR 355, 809. A mandatory target and its Deflect tax form one choice."""
    player = game.players[game.actor]
    for unit in game.units.values():
        if not valid_target(action.card, unit, game.actor):
            continue
        cost = action.cost
        if unit.owner != game.actor and unit.name in DEFLECT:
            cost = replace(cost, any_power=1)
            if not can_pay(player, cost):
                continue
        if action.card == "Charm":
            for dest in (BASE, 0, 1):
                if dest != unit.location:
                    yield replace(action, target=unit.id, destination=dest, cost=cost)
        else:
            yield replace(action, target=unit.id, cost=cost)


def card_actions(game: "Duel") -> Iterator[Action]:
    player = game.players[game.actor]
    neutral = not game.showdown and not game.chain
    controlled = [i for i, f in enumerate(game.fields) if f.controller == game.actor]
    sources = [(name, "hand") for name in dict.fromkeys(player.hand)]
    if player.champion:
        sources.append((player.champion, "champion"))
    for name, source in sources:
        if name not in REACTION and (game.chain or (game.showdown and name not in ACTION)):
            continue
        card = CARDS[name]
        if name in HIDDEN and neutral and can_pay(player, Cost(any_power=1)):
            for i in controlled:
                f = game.fields[i]
                if len(f.hidden) < 1 + int(f.name == "Bandle Tree"):
                    yield Action("hide", name, source, destination=i, cost=Cost(any_power=1))
        discount = 2 if name == "Noxus Hopeful" and player.played else 0
        for fast in ((False, True) if name in ACCELERATE else (False,)):
            cost = Cost(card.energy_cost - discount + fast, card.domain.value,
                        card.power + fast, spell=card.type == CardType.SPELL)
            if not can_pay(player, cost):
                continue
            action = Action("play", name, source, cost=cost, accelerate=fast)
            if card.type == CardType.UNIT:
                for dest in [BASE, *controlled]:
                    yield replace(action, destination=dest)
                if name == "Deadbloom Predator":
                    for dest, f in enumerate(game.fields):
                        if f.controller == 1 - game.actor and any(game._friendly(f.controller, dest)):
                            yield replace(action, destination=dest)
            elif card.type == CardType.SPELL and name in TARGET_UNIT:
                yield from targeted(game, action)
            elif name in COUNTER:
                for item in game.chain:
                    if item.kind != "spell":
                        continue
                    printed = CARDS[item.name]
                    if name == "Defy" and (printed.energy_cost > 4 or printed.power > 1):
                        continue
                    yield replace(action, counter_target=item.spell_id)
            else:
                yield action

    # CR 811. Bandle Tree can have two cards. Offer each eligible name once.
    for i in controlled:
        for name in dict.fromkeys(n for n, turn in game.fields[i].hidden if turn < game.turn):
            spell = CARDS[name].type == CardType.SPELL
            yield Action("play", name, "hidden", destination=i, cost=Cost(spell=spell))
    if neutral:
        for gear in player.gear.values():
            if gear.name == "Iron Ballista" and gear.ready:
                yield from targeted(game, Action("activate", gear.name, str(gear.id)))
        if player.legend == "Lee Sin, Blind Monk" and player.legend_ready:
            if can_pay(player, Cost(1)):
                yield from targeted(game, Action("activate", player.legend, "legend", cost=Cost(1)))
    # Malzahar adds resources at Action speed. His kill is a cost, not a target.
    if not game.chain:
        for u in game._friendly(game.actor):
            if u.name == "Malzahar, Fanatic" and u.ready:
                for obj in [*game._friendly(game.actor), *player.gear.values()]:
                    yield Action("activate", u.name, str(u.id), target=obj.id)


def _payment(game: "Duel", action: Action) -> None:
    p = game.players[game.actor]
    before = [(r, r.ready) for r in p.runes]
    legend = p.legend_ready
    ready_gear = [g for g in p.gear.values() if g.ready]
    cost = action.cost
    pay(p, cost)
    remaining = {id(r) for r in p.runes}
    game.emit("payment", game.actor, energy=cost.energy, power=cost.power,
              domain=cost.domain if cost.power else "", any_power=cost.any_power,
              exhausted=tuple(r.uid for r, ready in before if ready and not r.ready),
              recycled=tuple(r.uid for r, _ in before if id(r) not in remaining),
              legend=legend and not p.legend_ready,
              gear=tuple(g.id for g in ready_gear if not g.ready))


def _ready_entry(game: "Duel", seat: int) -> bool:
    return game.players[seat].confront or any(
        u.name == "Magma Wurm" and u.owner == seat for u in game.units.values()
    )


def play(game: "Duel", action: Action) -> None:
    """Apply a prevalidated play, activation or Hide. CR 337, 354–359, 422."""
    owner = game.actor
    player = game.players[owner]
    name = action.card
    _payment(game, action)
    if action.kind == "activate":
        game.emit("activate", owner, card=name, target=action.target)
        if name == "Malzahar, Fanatic":
            # CR 357.2. Exhausting first permits sacrificing the source.
            game.units[int(action.source)].ready = False
            if action.target in player.gear:
                game.kill_gear(owner, action.target)
            else:
                game.kill([game.units[action.target]])
            player.power["Any"] += 2
            game.emit("add", owner, source=name, mode="power", amount=2)
            return
        if action.source == "legend":
            player.legend_ready = False
        else:
            player.gear[int(action.source)].ready = False
        game.chain.append(Item(owner, name, "ability", action.target))
        return
    if action.source == "hand":
        player.hand.remove(name)
    elif action.source == "champion":
        player.champion = None
    else:
        hidden = game.fields[action.destination].hidden
        hidden.remove(next(pair for pair in hidden if pair[0] == name and pair[1] < game.turn))
    if action.kind == "hide":
        game.fields[action.destination].hidden.append((name, game.turn))
        game.emit("hide", owner, field=action.destination)
        return

    legion = player.played > 0
    player.played += 1
    category = CARDS[name].type
    game.emit("play", owner, card=name, source=action.source, target=action.target,
              destination=action.destination, accelerate=action.accelerate)
    if category == CardType.SPELL:
        field = action.destination if action.source == "hidden" else None
        game.chain.append(Item(owner, name, "spell", action.target, field,
                               location=action.destination, spell_id=game.next_spell_id,
                               counter_target=action.counter_target))
        game.next_spell_id += 1
        return
    if category == CardType.GEAR:
        game.enter(name, owner, BASE, name != "Iron Ballista")
        return
    ready = action.accelerate or name == "Warwick, Hunter" or _ready_entry(game, owner)
    obj = game.enter(name, owner, action.destination, ready)
    if name in PLAY_TRIGGERS or (legion and name in LEGION_TRIGGERS):
        game.triggers.queue([Item(owner, name, "trigger", obj.id)], game.turn_player)


def _token(game: "Duel", owner: int, name: str, location: int) -> None:
    # CR 185: entering tokens are units, but do not count as cards for Legion.
    game.enter(name, owner, location, name == "Sprite" or _ready_entry(game, owner))


def resolution_choices(game: "Duel", item: Item) -> Iterator[Action]:
    """Limited choices made while resolving, never when choosing spell targets."""
    if item.name == "Jeweled Colossus":
        deck = game.players[item.owner].deck
        if deck:  # CR 437.4: looking at an empty deck does not Burn Out.
            yield Action("keep", deck[-1])
            yield Action("recycle", deck[-1])
    elif item.name == "Sprite Call" and item.hidden_at is None:
        yield Action("summon", "Sprite", destination=BASE)
        for i, field in enumerate(game.fields):
            if field.controller == item.owner:
                yield Action("summon", "Sprite", destination=i)


def _deal(game: "Duel", item: Item, unit: Permanent, amount: int) -> None:
    if unit.location != BASE and game.fields[unit.location].name == "Void Gate":
        amount += 1
    unit.damage += amount
    game.emit("damage", item.owner, card=item.name, unit=unit.id, amount=amount)


def _combat_effect(game: "Duel", item: Item) -> None:
    fight = game.showdown
    if not fight or not fight.combat:
        return
    # CR 359.3.f. Check the source of "here" on resolution; the captured
    # location when the trigger was put on the chain is not sufficient.
    source = game.units.get(item.target)
    if item.name in ATTACK_TRIGGERS and (source is None or source.location != fight.field):
        return
    enemies = list(game._friendly(1 - item.owner, fight.field))
    if item.name == "Warwick, Hunter":
        game.kill([u for u in enemies if u.damage])
    elif item.name == "Dune Drake":
        if any(u.ready for u in enemies):
            source.modifier += 2
    else:
        for u in enemies:
            _deal(game, item, u, 2 if item.name == "Cannon Barrage" else 3)


def resolve(game: "Duel", item: Item, choice: Action | None = None) -> None:
    """CR 359.3.e. A missing target does not cancel independent instructions."""
    name = item.name
    player = game.players[item.owner]
    unit = game.units.get(item.target)
    if unit and not valid_target(name, unit, item.owner):
        unit = None
    if name in DAMAGE:
        if unit:
            _deal(game, item, unit, DAMAGE[name])
    elif name in COUNTER:
        for i, other in enumerate(game.chain):
            if other.kind == "spell" and other.spell_id == item.counter_target:
                game.chain.pop(i)
                game.players[other.owner].trash.append(other.name)
                game.emit("counter", item.owner, card=other.name, spell_id=other.spell_id)
                break
    elif name == "Charm":
        if unit and unit.location != item.location:
            # CR 358.3.a permits declaring the effect. Check prohibitions now.
            blocked = (item.location == BASE and unit.location != BASE and
                       game.fields[unit.location].name == "Vilemaw's Lair")
            if not blocked:
                unit.location = item.location
                game.contest(unit.location, unit.owner)
                game.emit("effect_move", unit.owner, unit=unit.id, destination=unit.location)
    elif name == "Confront":
        player.confront = True
    elif name == "Rune Prison":
        if unit:
            unit.stunned = True
    elif name == "Lee Sin, Blind Monk":
        if unit:
            unit.buff = True
    elif name == "Discipline":
        if unit:
            unit.modifier += 2
    elif name == "Flurry of Blades":
        for u in game.units.values():
            if u.location != BASE:
                _deal(game, item, u, 1)
    elif name == "Mask of Foresight":
        if unit:
            unit.modifier += 1
    elif name in ATTACK_TRIGGERS or name == "Cannon Barrage":
        _combat_effect(game, item)
    elif name == "Obelisk of Power":
        game.channel(game.turn_player, 1)
    elif name == "Targon's Peak" and item.kind == "trigger":
        if game.turn_phase not in ("ending", "expiration"):
            game.delayed.append(replace(item, kind="delayed"))
    elif name in ("Sona, Harmonious", "Targon's Peak"):
        for seat, rune in rune_targets(game, item):
            if rune.uid in item.runes and not rune.ready:
                rune.ready = True
                game.emit("ready_rune", seat, rune=rune.uid)
    elif name == "Tasty Faefolk":
        game.channel(item.owner, 2, ready=False)
    elif name == "Cleave":
        if unit:
            unit.assault += 3
    elif name in ("Stupefy", "Smoke Screen"):
        if unit:
            # CR 479.4.b: snapshot the limited reduction at resolution.
            amount = 1 if name == "Stupefy" else 4
            unit.modifier -= min(amount, max(0, might(game, unit) - 1))
    elif name == "Vengeance":
        if unit:
            game.kill([unit])
    elif name == "Grand Strategem":
        for u in game.units.values():
            if u.owner == item.owner:
                u.modifier += 5
    elif name == "Thermo Beam":
        for seat, p in enumerate(game.players):
            for uid in tuple(p.gear):
                game.kill_gear(seat, uid)
    elif name == "Soaring Scout":
        game.channel(item.owner, 1, ready=False)
    elif name == "Jeweled Colossus":
        if choice and choice.kind == "recycle":
            player.deck.insert(0, player.deck.pop())
    elif name == "Sprite Call":
        # CR 811.1.d.5: from Hidden, the token must be played to that field.
        location = item.hidden_at if item.hidden_at is not None else choice.destination
        _token(game, item.owner, "Sprite", location)
    elif name == "Sprite":
        if unit:
            game.kill([unit])
    elif name in ("Sprite Mother", "Faithful Manufactor", "Vanguard Captain"):
        if unit:
            token = "Sprite" if name == "Sprite Mother" else "Recruit"
            for _ in range(2 if name == "Vanguard Captain" else 1):
                _token(game, item.owner, token, unit.location)
    elif name == "Trifarian Gloryseeker":
        if unit:
            unit.buff = True
    elif name == "Darius, Executioner":
        if unit:
            unit.ready = True
    elif name not in DRAW:
        raise AssertionError(f"Unhandled chain item: {name}")
    if name in DRAW:
        game.draw(item.owner, DRAW[name])
    if item.kind == "spell":
        player.trash.append(name)

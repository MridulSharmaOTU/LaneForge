"""Choices and explicit effects for supported Origins cards (CR 002).

The catalog supplies costs, tags and stats. Timing belongs to the particular
effect. A Seal's Reaction ability does not give the gear itself Reaction.
"""

from dataclasses import replace
from typing import TYPE_CHECKING, Iterator

from . import abilities, field_effects, spells
from .card_catalog import CardType
from .decks import CARDS
from .payment import can_pay, pay
from .state import BASE, Action, Cost, Item, Permanent
from .triggers import rune_targets

if TYPE_CHECKING:
    from .engine import Duel


ACCELERATE = {"Blazing Scorcher", "Legion Rearguard", "Kai'Sa, Survivor",
              "Lee Sin, Centered", "Tasty Faefolk", "Miss Fortune, Captain",
              "Thousand-Tailed Watcher"}
TANK = {"Shen, Kinkou", "Lecturing Yordle", "Sunlit Guardian", "Sett, Kingpin",
        "Volibear, Imposing"}
SHIELD = {"Shen, Kinkou": 2, "Jeweled Colossus": 1, "Stalwart Poro": 1, "Sunlit Guardian": 1,
          "Volibear, Imposing": 3}
COUNTER = {"Defy", "Wind Wall"}
REACTION = {"Consult the Past", "Smoke Screen", "Stupefy", "Shen, Kinkou",
            "Flurry of Blades", "Discipline", "Cannon Barrage", *COUNTER, *spells.REACTION}
HIDDEN = {"Consult the Past", "Sprite Call", "Pakaa Cub", "Tideturner", "Zhonya's Hourglass", *spells.HIDDEN}
ACTION = {"Cleave", "Hextech Ray", "Void Seeker", "Thermo Beam", "Sprite Call",
          "Falling Comet", "Grand Strategem", "Confront", "Rune Prison", *spells.ACTION}
DAMAGE = {"Iron Ballista": 2, "Hextech Ray": 3, "Void Seeker": 4, "Falling Comet": 6}
TARGET_UNIT = {*DAMAGE, "Cleave", "Vengeance", "Smoke Screen", "Stupefy", "Discipline",
               "Rune Prison", "Charm"}
DRAW = {"Void Seeker": 1, "Stupefy": 1, "Consult the Past": 2, "Progress Day": 4,
        "Watchful Sentry": 1, "Lecturing Yordle": 1, "Kai'Sa, Survivor": 1,
        "Discipline": 1, "Grove of the God-Willow": 1, "Confront": 1, "Tasty Faefolk": 1,
        "Scrapheap": 1, "Clockwork Keeper": 1, "Salvage": 1}
DEATHKNELL = {"Watchful Sentry", "Soaring Scout", "Tasty Faefolk"}
PLAY_TRIGGERS = {"Lecturing Yordle", "Jeweled Colossus", "Sprite Mother", "Faithful Manufactor",
                 *abilities.ON_PLAY}
LEGION_TRIGGERS = {"Darius, Executioner", "Trifarian Gloryseeker", "Vanguard Captain"}
ATTACK_TRIGGERS = {"Dune Drake", "Warwick, Hunter", "Anivia, Primal", "Yasuo, Remorseful"}
TOKENS = {"Sprite", "Recruit"}
DEFLECT = {"Pouty Poro", "Deadbloom Predator", "Qiyana, Victorious"}


def alone(game: "Duel", unit: Permanent) -> bool:
    return not any(u is not unit and u.owner == unit.owner and u.location == unit.location
                   for u in game.units.values())


def deflect(game: "Duel", unit: Permanent) -> bool:
    return unit.name in DEFLECT or (unit.name == "Fiora, Victorious" and might(game, unit) >= 5)


def ganking(game: "Duel", unit: Permanent) -> bool:
    return ((unit.location != BASE and game.fields[unit.location].name == "Windswept Hillock")
            or (unit.name == "Bilgewater Bully" and unit.buff) or unit.gained_ganking
            or unit.name in ("Miss Fortune, Captain", "Vi, Destructive", "Master Yi, Honed")
            or (unit.name == "Fiora, Victorious" and might(game, unit) >= 5))


def might(game: "Duel", unit: Permanent) -> int:
    """Effective Might for damage, lethal and public observations (CR 143, 479)."""
    value = CARDS[unit.name].might + unit.modifier + int(unit.buff)
    if unit.name == "Draven, Showboat":
        value += game.players[unit.owner].points
    if unit.name == "Wizened Elder" and unit.buff:
        value += 1
    if unit.location != BASE and game.fields[unit.location].name == "Trifarian War Camp":
        value += 1
    if unit.name == "Sett, Kingpin" and unit.location != BASE:
        value += sum(u.buff for u in game._friendly(unit.owner, unit.location))
    fight = game.showdown
    attacking = False
    if fight and fight.combat and fight.field == unit.location:
        if unit.name == "Wielder of Water" and alone(game, unit):
            value += 2
        attacking = unit.owner == fight.attacker
        if attacking:
            value += unit.assault + int(unit.name in ("Petty Officer", "Daring Poro"))
            if unit.name == "Vayne, Hunter":
                value += 3
        else:
            value += SHIELD.get(unit.name, 0)
            if game.players[unit.owner].legend == "Master Yi, Wuju Bladesman" and alone(game, unit):
                value += 2
    for ally in game.units.values():
        if ally is unit or ally.owner != unit.owner or ally.location != unit.location:
            continue
        if ally.name == "Darius, Executioner" or (attacking and ally.name == "Captain Farron"):
            value += 1
        if ally.name == "Lee Sin, Centered" and unit.location != BASE and unit.buff:
            value += 2
    if unit.name == "Fiora, Victorious" and value >= 5 and fight and fight.combat and (
        unit.location == fight.field and not attacking
    ):
        value += 1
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
        if unit.owner != game.actor and deflect(game, unit):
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
        if name == "Rhasa the Sunderer":
            discount = min(card.energy_cost, len(player.trash))
        for fast in ((False, True) if name in ACCELERATE else (False,)):
            cost = Cost(card.energy_cost - discount + fast, card.domain.value,
                        card.power + fast, spell=card.type == CardType.SPELL)
            action = Action("play", name, source, cost=cost, accelerate=fast)
            if name in spells.SPELLS:
                yield from (option for option in spells.actions(game, action) if can_pay(player, option.cost))
                continue
            if not can_pay(player, cost):
                continue
            if card.type == CardType.UNIT:
                yield from unit_actions(game, action)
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
            action = Action("play", name, "hidden", destination=i, cost=Cost(spell=spell))
            if name in spells.SPELLS:
                yield from (option for option in spells.actions(game, action) if can_pay(player, option.cost))
            else:
                yield action
    if neutral:
        yield from abilities.activations(game)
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


def unit_actions(game: "Duel", action: Action) -> Iterator[Action]:
    for dest in [BASE, 0, 1]:
        if dest != BASE and game.fields[dest].controller != game.actor:
            field = game.fields[dest]
            if action.card == "Sneaky Deckhand":
                if field.controller is not None or any(u.location == dest for u in game.units.values()):
                    continue
            elif action.card == "Deadbloom Predator":
                if field.controller != 1 - game.actor or not any(game._friendly(field.controller, dest)):
                    continue
            else:
                continue
        yield replace(action, destination=dest)
        if action.card == "Clockwork Keeper":
            cost = replace(action.cost, domain="Calm", power=1)
            if can_pay(game.players[game.actor], cost):
                yield replace(action, destination=dest, cost=cost)


def _payment(game: "Duel", action: Action) -> None:
    p = game.players[game.actor]
    before = [(r, r.ready) for r in p.runes]
    legend = p.legend_ready
    ready_gear = [g for g in p.gear.values() if g.ready]
    cost = action.cost
    ordered = []
    pay(p, cost, recycled=ordered)
    remaining = {id(r) for r in p.runes}
    game.emit("payment", game.actor, energy=cost.energy, power=cost.power,
              domain=cost.domain if cost.power else "", any_power=cost.any_power,
              exhausted=tuple(r.uid for r, ready in before if ready and not r.ready),
              recycled_order=tuple(ordered),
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
        if name == "Sett, Brawler":
            unit = game.units[int(action.source)]
            unit.buff = False
            game.emit("spend_buff", owner, unit=unit.id)
            game.chain.append(Item(owner, name, "ability", unit.id))
            return
        if name == "Vi, Destructive":
            player.trash.remove(action.cards[0])
            game.recycle(owner, action.cards, public=True)
            game.chain.append(Item(owner, name, "ability", int(action.source)))
            return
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
        game.chain.append(Item(owner, name, "ability", action.target, location=action.destination))
        return
    if action.source == "hand":
        player.hand.remove(name)
    elif action.source == "banishment":
        pass  # Dazzling Aurora has already removed this unit from the deck.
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
        spells.pay_additional(game, action)
        field = action.destination if action.source == "hidden" else None
        game.chain.append(Item(owner, name, "spell", action.target, field,
                               location=action.destination, spell_id=game.next_spell_id,
                               counter_target=action.counter_target, extra=action.extra))
        game.next_spell_id += 1
        field_effects.on_spell(game, action)
        return
    if category == CardType.GEAR:
        loc = action.destination if action.source == "hidden" else BASE
        obj = game.enter(name, owner, loc, name != "Iron Ballista")
        if loc != BASE:
            obj.location = BASE
            game.emit("recall", owner, uid=obj.id)
    else:
        ready = (action.accelerate or name in ("Warwick, Hunter", "Master Yi, Honed")
                 or (name == "Vayne, Hunter" and any(f.controller == 1 - owner for f in game.fields))
                 or _ready_entry(game, owner))
        obj = game.enter(name, owner, action.destination, ready)
    items = []
    if (name in PLAY_TRIGGERS or (legion and name in LEGION_TRIGGERS)
            or (name == "Clockwork Keeper" and action.cost.power)):
        items.append(Item(owner, name, "trigger", obj.id))
    _on_resolved(game, owner, category, obj.id, items)


def _on_resolved(game, owner, category, uid, items):
    """CR 420.4. Finalization counts for Legion, resolution for triggered abilities."""
    p = game.players[owner]
    p.resolved += 1
    for unit in game._friendly(owner):
        if ((unit.name == "Darius, Trifarian" and p.resolved == 2)
                or (unit.name == "Ravenbloom Student" and category == CardType.SPELL)
                or (unit.name == "Cithria of Cloudfield" and category == CardType.UNIT and unit.id != uid)):
            items.append(Item(owner, unit.name, "trigger", unit.id))
    if items:
        game.triggers.queue(items, game.turn_player)


def finish_spell(game: "Duel", item: Item) -> None:
    # Time Warp banishes itself only on resolution. A countered copy
    # bypasses finish_spell and goes directly to trash.
    if item.name == "Time Warp":
        game.players[item.owner].banishment.append(item.name)
        game.emit("banish", item.owner, card=item.name)
    else:
        game.players[item.owner].trash.append(item.name)
    _on_resolved(game, item.owner, CardType.SPELL, None, [])


def _token(game: "Duel", owner: int, name: str, location: int) -> None:
    # CR 185: entering tokens are units, but do not count as cards for Legion.
    game.enter(name, owner, location, name == "Sprite" or _ready_entry(game, owner))


def resolution_choices(game: "Duel", item: Item) -> Iterator[Action]:
    """Limited choices made while resolving, never when choosing spell targets."""
    if item.ref == "temporary":
        return
    if item.name in spells.SPELLS:
        yield from spells.resolution_choices(game, item)
    elif item.name in field_effects.EFFECTS:
        yield from field_effects.resolution_choices(game, item)
    elif item.name in abilities.EFFECTS:
        yield from abilities.resolution_choices(game, item)
    elif item.name == "Jeweled Colossus":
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
    # CR 418.6, 438. Challenge and combat have units as sources. Only
    # damage from spells and abilities flows through this function.
    if game.prevent_damage:
        game.emit("prevented", item.owner, card=item.name, unit=unit.id, amount=amount)
        return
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
    if item.ref == "temporary":
        # The granted ability applies to the same object, even if it has
        # since moved. A bounced and replayed copy has a new public ID.
        if unit:
            game.kill([unit])
        elif item.target in player.gear:
            game.kill_gear(item.owner, item.target)
        return
    if unit and not valid_target(name, unit, item.owner):
        unit = None
    if name in spells.SPELLS:
        spells.resolve(game, item, choice)
    elif name in field_effects.EFFECTS:
        field_effects.resolve(game, item, choice)
    elif name in abilities.EFFECTS:
        abilities.resolve(game, item, choice)
    elif name in DAMAGE:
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
                game.relocate(unit, item.location)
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
    elif name in ("Sona, Harmonious", "Targon's Peak", "Annie, Dark Child"):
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
        if game.rescues:
            game.pending_spell = item
        else:
            finish_spell(game, item)

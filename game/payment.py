"""Immediate Add abilities and payment for the supported Origins cards (CR 164, 357, 430)."""

from collections import Counter
from collections.abc import Iterator

from .card_catalog import Domain
from .state import Cost, Player, Rune


_DARIUS = "Darius, Hand of Noxus"
_KAISA = "Kai'Sa, Daughter of the Void"
_SEALS = {
    "Seal of Rage": "Fury", "Seal of Unity": "Order", "Seal of Insight": "Mind",
    "Seal of Strength": "Body", "Seal of Focus": "Calm",
}
_CONDUIT = "Energy Conduit"
_SPELL = "Spell"  # Universal power restricted to a spell's total cost.
_ANY = "Any"  # Unrestricted universal Power (CR 135.2.e.5.b).

# [C] can match any of a card's own domains. A card with no domain uses
# [A] instead (CR 135.2.e.6). An empty tuple means unrestricted.
_DOMAINS = {d.value: tuple(d.split("|")) for d in Domain}
_DOMAINS[Domain.COLORLESS.value] = ()
_DOMAINS[_ANY] = ()


def _darius_ready(player: Player) -> bool:
    return player.legend_ready and player.legend == _DARIUS and player.played > 0


def _kaisa_ready(player: Player) -> bool:
    return player.legend_ready and player.legend == _KAISA


def can_pay(player: Player, cost: Cost) -> bool:
    """Check once for each distinct cost, without spending or simulating the play.

    Energy and power capacities are independent. A ready rune can exhaust
    for energy and then recycle for power, even for the same payment.
    """
    if (type(cost.energy) is not int or type(cost.power) is not int
            or type(cost.any_power) is not int or type(cost.spell) is not bool
            or not isinstance(cost.domain, str)
            or min(cost.energy, cost.power, cost.any_power) < 0):
        return False
    if cost.energy > player.energy:
        energy = player.energy + sum(r.ready for r in player.runes)
        energy += sum(g.ready and g.name == _CONDUIT for g in player.gear.values())
        energy += _darius_ready(player)
        if cost.energy > energy:
            return False
    if not (cost.power or cost.any_power):
        return True

    # Reserve matching power before allowing the remainder to cover Deflect.
    if cost.power and cost.domain not in _DOMAINS:
        return False
    domains = _DOMAINS.get(cost.domain, ())
    spell = player.power[_SPELL] + _kaisa_ready(player) if cost.spell else 0
    total = player.power.total() - player.power[_SPELL] + spell + len(player.runes)
    matching = sum(player.power[d] for d in domains) + player.power[_ANY] + spell
    for gear in player.gear.values():
        if gear.ready and gear.name in _SEALS:
            total += 1
            matching += _SEALS[gear.name] in domains
    return total >= cost.power + cost.any_power and (
        not domains or matching >= cost.power
        or matching + sum(r.domain in domains for r in player.runes) >= cost.power
    )


def add_options(player: Player) -> Iterator[tuple[str, str]]:
    """List distinct (resource, source) actions. Interchangeable copies share a choice."""
    options = set()
    for rune in player.runes:
        source = f"{rune.domain} Rune"
        options.add(("power", source))
        if rune.ready:
            options.add(("energy", source))
    for gear in player.gear.values():
        if gear.ready and gear.name in _SEALS:
            options.add(("power", gear.name))
        if gear.ready and gear.name == _CONDUIT:
            options.add(("energy", gear.name))
    if _darius_ready(player):
        options.add(("energy", _DARIUS))
    if _kaisa_ready(player):
        options.add(("power", _KAISA))
    yield from sorted(options)


def rune_options(player: Player) -> Iterator[tuple[str, str, int | None]]:
    """Keep channeled runes distinct for pending effects that target individual UIDs."""
    counts = Counter(r.uid for r in player.runes)
    options = set()
    for r in player.runes:
        source = f"{r.domain} Rune"
        uid = r.uid if counts[r.uid] == 1 else None
        options.add(("power", source, uid))
        if r.ready:
            options.add(("energy", source, uid))
    yield from sorted(options, key=lambda x: (x[0], x[1], x[2] or 0))


def add(player: Player, mode: str, source: str, *, rune_uid: int | None = None) -> None:
    """Float exactly one resource. Explicit recycling alone does not produce energy."""
    if (mode, source) not in add_options(player):
        raise ValueError(f"Unavailable Add ability: {mode} from {source}")
    if rune_uid is not None and not source.endswith(" Rune"):
        raise ValueError("Only a rune Add may specify a rune UID")
    if source == player.legend:
        player.legend_ready = False
        if mode == "power":
            player.power[_SPELL] += 1
    elif source.endswith(" Rune"):
        domain = source.removesuffix(" Rune")
        runes = (r for r in player.runes if r.domain == domain
                 and (rune_uid is None or r.uid == rune_uid))
        if mode == "energy":
            rune = next((r for r in runes if r.ready), None)
        else:
            rune = min(runes, key=lambda r: r.ready, default=None)
        if rune is None:
            raise ValueError(f"Unavailable rune {rune_uid} for {mode}")
        if mode == "energy":
            rune.ready = False
        else:
            _recycle(player, rune)
            player.power[domain] += 1
    else:
        gear = next(g for g in player.gear.values() if g.name == source and g.ready)
        gear.ready = False
        if mode == "power":
            player.power[_SEALS[source]] += 1
    if mode == "energy":
        player.energy += 1


def _recycle(player: Player, rune: Rune) -> None:
    # Equal copies can have different targets on a pending chain item.
    player.runes.pop(next(i for i, r in enumerate(player.runes) if r is rune))
    player.rune_deck.insert(0, f"{rune.domain} Rune")


def _pay_power(player: Player, domains: tuple[str, ...], cost: Cost, recycled) -> None:
    """Pay one Power, reserving universal Power until other floated domains run out."""
    if cost.spell and player.power[_SPELL]:
        player.power[_SPELL] -= 1
        return
    for key, count in player.power.items():
        if count and key not in (_SPELL, _ANY) and (not domains or key in domains):
            player.power[key] -= 1
            return
    if player.power[_ANY]:
        player.power[_ANY] -= 1
        return
    for gear in player.gear.values():
        if gear.ready and gear.name in _SEALS and (not domains or _SEALS[gear.name] in domains):
            gear.ready = False
            return
    if cost.spell and _kaisa_ready(player):
        player.legend_ready = False
        return
    runes = (r for r in player.runes if not domains or r.domain in domains)
    rune = min(runes, key=lambda r: r.ready)
    if rune.ready and player.energy < cost.energy:
        # Exhaust before recycling only when this payment still needs Energy.
        rune.ready = False
        player.energy += 1
    if recycled is not None:
        recycled.append(rune.domain + " Rune")
    _recycle(player, rune)


def pay(player: Player, cost: Cost, *, recycled=None) -> None:
    """Pay atomically on legal inputs, preferring floated resources and renewable sources."""
    if not can_pay(player, cost):
        raise ValueError(f"Cannot pay {cost}")
    for _ in range(cost.power):
        _pay_power(player, _DOMAINS[cost.domain], cost, recycled)
    for _ in range(cost.any_power):
        _pay_power(player, (), cost, recycled)
    if player.energy < cost.energy:
        for gear in player.gear.values():
            if gear.ready and gear.name == _CONDUIT:
                gear.ready = False
                player.energy += 1
                if player.energy == cost.energy:
                    break
    if player.energy < cost.energy and _darius_ready(player):
        player.legend_ready = False
        player.energy += 1
    for rune in player.runes:
        if player.energy >= cost.energy:
            break
        if rune.ready:
            rune.ready = False
            player.energy += 1
    player.energy -= cost.energy

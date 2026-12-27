"""Validated Origins lists for the two-player Duel mode (CR 103, 487)."""

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path

from .card_catalog import CATALOG_PATH, Card, CardType, Domain, Supertype, load_cards


CARDS = {card.name: card for card in load_cards()}
DECK_DIR = CATALOG_PATH.parent / "decks"

# A catalog entry alone does not implement its rules. Keep this independent of
# user-editable deck lists, so an unsupported effect never becomes a blank card.
SUPPORTED = frozenset({
    "Darius, Hand of Noxus", "Kai'Sa, Daughter of the Void",
    "Fury Rune", "Order Rune", "Mind Rune",
    "Trifarian War Camp", "Windswept Hillock", "Aspirant's Climb",
    "Vilemaw's Lair", "Void Gate", "Bandle Tree",
    # Fury
    "Blazing Scorcher", "Cleave", "Hextech Ray", "Legion Rearguard",
    "Magma Wurm", "Noxus Hopeful", "Pouty Poro", "Captain Farron",
    "Iron Ballista", "Thermo Beam", "Void Seeker", "Draven, Showboat",
    "Kai'Sa, Survivor", "Seal of Rage",
    # Order
    "Daring Poro", "Petty Officer", "Soaring Scout", "Trifarian Gloryseeker",
    "Vanguard Sergeant", "Vengeance", "Grand Strategem", "Shen, Kinkou",
    "Darius, Executioner", "Seal of Unity", "Faithful Manufactor", "Vanguard Captain",
    # Mind
    "Consult the Past", "Falling Comet", "Lecturing Yordle", "Mega-Mech",
    "Smoke Screen", "Stupefy", "Watchful Sentry", "Energy Conduit",
    "Progress Day", "Seal of Insight", "Sprite Mother", "Jeweled Colossus", "Sprite Call",
    # Third Duel list and the Action-speed Add ability.
    "Lee Sin, Blind Monk", "Stalwart Poro", "Sunlit Guardian",
    "Wielder of Water", "Wizened Elder", "Sona, Harmonious",
    "Tasty Faefolk", "Pakaa Cub", "Dune Drake",
    "Bilgewater Bully", "Warwick, Hunter", "Anivia, Primal",
    "Deadbloom Predator", "Lee Sin, Centered", "Confront",
    "Discipline", "Defy", "Wind Wall",
    "Rune Prison", "Flurry of Blades", "Cannon Barrage",
    "Charm", "Mask of Foresight", "Seal of Focus",
    "Seal of Strength", "Body Rune", "Calm Rune",
    "Obelisk of Power", "Grove of the God-Willow", "Targon's Peak",
    "Malzahar, Fanatic",
})


@dataclass(frozen=True)
class Deck:
    """A submitted list. The chosen copy counts toward 40 but starts outside main."""

    legend: str
    champion: str
    main: tuple[str, ...]
    runes: tuple[str, ...]
    battlefields: tuple[str, ...]


def _card(name: str, *types: CardType) -> Card:
    if not isinstance(name, str) or name not in CARDS:
        raise ValueError(f"Unknown card {name!r}")
    card = CARDS[name]
    if card.type not in types:
        raise ValueError(f"Expected {' or '.join(types)}, got {name!r} ({card.type})")
    if name not in SUPPORTED:
        raise ValueError(f"Unsupported card {name!r}")
    return card


def validate_deck(deck: Deck) -> None:
    """Check construction and engine support before shuffling, including custom Decks."""
    legend = _card(deck.legend, CardType.LEADER)
    champion = _card(deck.champion, CardType.UNIT)
    if champion.supertype != Supertype.CHAMPION or not set(legend.attributes).intersection(
        champion.attributes
    ):
        raise ValueError("Chosen champion must be a champion unit with the legend's tag")
    if not all(isinstance(zone, tuple) for zone in (deck.main, deck.runes, deck.battlefields)):
        raise ValueError("Deck zones must be tuples of card names")
    if len(deck.main) + 1 < 40:
        raise ValueError("Main deck must contain at least 40 cards including the chosen champion")
    if len(deck.runes) != 12:
        raise ValueError("Rune deck must contain 12 runes")
    if len(deck.battlefields) != 3:
        raise ValueError("Duel requires three battlefields")

    main = [champion] + [
        _card(name, CardType.UNIT, CardType.SPELL, CardType.GEAR) for name in deck.main
    ]
    runes = [_card(name, CardType.RUNE) for name in deck.runes]
    fields = [_card(name, CardType.BATTLEFIELD) for name in deck.battlefields]
    if len(set(deck.battlefields)) != 3:
        raise ValueError("Battlefields must have different names")
    for name, copies in Counter(card.name for card in main).items():
        if copies > 3:
            raise ValueError(f"Too many copies of {name!r} including the chosen champion")

    identity = set(legend.domain.split("|"))
    for card in main + runes + fields:
        if card.domain != Domain.COLORLESS and not identity.issuperset(card.domain.split("|")):
            raise ValueError(f"{card.name!r} is outside {legend.name}'s domain identity")

    # CR 103.3.d also applies when adding future signature effects to SUPPORTED.
    signatures = [card for card in main if card.supertype == Supertype.SIGNATURE]
    if len(signatures) > 3 or any(
        not set(legend.attributes).intersection(card.attributes) for card in signatures
    ):
        raise ValueError("At most three signatures are allowed, all matching the legend's tag")


def _expand(counts: dict[str, int], zone: str, limit: int) -> tuple[str, ...]:
    if not isinstance(counts, dict):
        raise ValueError(f"{zone} must map card names to quantities")
    names = []
    for name, count in counts.items():
        if type(count) is not int or not 1 <= count <= limit:
            raise ValueError(f"Invalid quantity for {name!r} in {zone}")
        names.extend([name] * count)
    return tuple(names)


def _unique_keys(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key {key!r} in deck file")
        result[key] = value
    return result


def load_deck(path_or_alias: str | Path = "darius") -> Deck:
    """Load 'darius', 'kaisa', 'leesin', or a JSON file with name-to-count maps for main and runes."""
    if path_or_alias in ("darius", "kaisa", "leesin"):
        path = DECK_DIR / f"{path_or_alias}.json"
    else:
        path = Path(path_or_alias)
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_keys)
    keys = {"legend", "champion", "main", "runes", "battlefields"}
    if not isinstance(data, dict) or data.keys() != keys:
        raise ValueError("Expected legend, champion, main, runes and battlefields")
    if not isinstance(data["battlefields"], list):
        raise ValueError("battlefields must be an array of names")
    deck = Deck(
        legend=data["legend"],
        champion=data["champion"],
        main=_expand(data["main"], "main", 3),
        runes=_expand(data["runes"], "runes", 12),
        battlefields=tuple(data["battlefields"]),
    )
    validate_deck(deck)
    return deck

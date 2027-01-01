"""Small state records shared by the rules engine and its observation adapter."""

from collections import Counter
from dataclasses import dataclass, field

BASE = -1  # contextual: always the permanent controller's own base


@dataclass(frozen=True, slots=True)
class Cost:
    energy: int = 0
    domain: str = ""
    power: int = 0
    any_power: int = 0
    spell: bool = False


@dataclass(slots=True)
class Rune:
    domain: str
    ready: bool = True
    uid: int | None = field(default=None, compare=False)


@dataclass(slots=True)
class Permanent:
    # CR 124: a fresh public id is assigned every time a permanent enters.
    id: int
    name: str
    owner: int
    location: int = BASE
    ready: bool = False
    damage: int = 0
    buff: bool = False
    modifier: int = 0  # until end of turn
    assault: int = 0   # additional Assault this turn
    stunned: bool = False
    gained_ganking: bool = False
    moved: bool = False
    temporary: bool = False  # survives expiration, cleared by a non-board zone change

    def __post_init__(self):
        if self.name == "Sprite":
            self.temporary = True  # CR 187.2, including reconstructed positions.


@dataclass(slots=True)
class Player:
    legend: str
    champion: str | None
    deck: list[str] = field(default_factory=list)  # top at end, as for rune_deck
    rune_deck: list[str] = field(default_factory=list)
    hand: list[str] = field(default_factory=list)
    trash: list[str] = field(default_factory=list)
    runes: list[Rune] = field(default_factory=list)
    gear: dict[int, Permanent] = field(default_factory=dict)
    legend_ready: bool = True
    energy: int = 0
    power: Counter[str] = field(default_factory=Counter)
    played: int = 0
    resolved: int = 0
    points: int = 0
    scored: set[int] = field(default_factory=set)
    confront: bool = False
    banishment: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Battlefield:
    name: str
    controller: int | None = None
    hidden: list[tuple[str, int]] = field(default_factory=list)  # card, turn hidden


@dataclass(frozen=True, slots=True)
class Item:
    """A finalized spell, trigger or activated ability. Last element resolves first."""

    owner: int
    name: str
    kind: str = "spell"
    target: int | None = None
    hidden_at: int | None = None
    location: int | None = None
    spell_id: int | None = None
    counter_target: int | None = None
    runes: tuple[int, ...] = ()
    extra: tuple[int, ...] = ()
    ref: str = ""


@dataclass(slots=True)
class Showdown:
    field: int
    attacker: int
    combat: bool
    focus: int
    passes: int = 0
    stage: str = "open"  # open -> assign -> result -> finish
    remaining: int = 0
    assigned: dict[int, int] = field(default_factory=dict)
    designated: set[int] = field(default_factory=set)
    recalled: bool = False
    defended: bool = False


@dataclass(frozen=True, slots=True)
class Action:
    """One fully specified choice in the acting player's current menu."""

    kind: str
    card: str = ""
    source: str = ""
    target: int | None = None
    destination: int | None = None
    accelerate: bool = False
    cards: tuple[str, ...] = ()  # mulligan or named selection
    cost: Cost = Cost()
    rune_uid: int | None = None
    extra: tuple[int, ...] = ()
    counter_target: int | None = None

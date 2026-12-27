"""Load user-designed card definitions without importing the game or PyTorch."""

from dataclasses import dataclass
from enum import StrEnum
import json
from pathlib import Path


CATALOG_PATH = Path(__file__).resolve().parents[1] / "resources" / "cards.json"


class CardType(StrEnum):
    LEADER = "Leader"
    BATTLEFIELD = "Battlefield"
    RUNE = "Rune"
    UNIT = "Unit"
    GEAR = "Gear"
    SPELL = "Spell"


class Supertype(StrEnum):
    NONE = ""
    CHAMPION = "Champion"
    BASIC = "Basic"
    SIGNATURE = "Signature"


class Domain(StrEnum):
    FURY = "Fury"
    CALM = "Calm"
    CHAOS = "Chaos"
    ORDER = "Order"
    BODY = "Body"
    MIND = "Mind"
    COLORLESS = "None"
    BODY_CALM = "Body|Calm"
    BODY_CHAOS = "Body|Chaos"
    BODY_FURY = "Body|Fury"
    BODY_ORDER = "Body|Order"
    CALM_CHAOS = "Calm|Chaos"
    CALM_MIND = "Calm|Mind"
    CALM_ORDER = "Calm|Order"
    FURY_CHAOS = "Fury|Chaos"
    FURY_MIND = "Fury|Mind"
    FURY_ORDER = "Fury|Order"
    MIND_CHAOS = "Mind|Chaos"
    MIND_ORDER = "Mind|Order"


@dataclass
class Card:
    name: str
    type: CardType
    domain: Domain
    attributes: list[str]
    energy_cost: int
    power: int
    might: int
    rules_text: str
    supertype: Supertype = Supertype.NONE

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a nonempty string")
        self.type = CardType(self.type)
        self.domain = Domain(self.domain)
        self.supertype = Supertype(self.supertype)
        if not isinstance(self.attributes, list) or not all(
            isinstance(item, str) for item in self.attributes
        ):
            raise ValueError("attributes must be a list of strings")
        for field in ("energy_cost", "power", "might"):
            # JSON true and false are Python bools, which are subclasses of int.
            if type(getattr(self, field)) is not int:
                raise ValueError(f"{field} must be an integer")
        if not isinstance(self.rules_text, str):
            raise ValueError("rules_text must be a string")


def load_cards(path: str | Path = CATALOG_PATH) -> list[Card]:
    """Read the catalog in file order and identify invalid entries by index."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("cards"), list):
        raise ValueError("Expected a JSON object containing a cards array")
    if data.keys() - {"$schema", "cards"}:
        raise ValueError("Only cards and $schema are allowed at the top level")
    if "$schema" in data and not isinstance(data["$schema"], str):
        raise ValueError("$schema must be a string")

    cards = []
    for index, entry in enumerate(data["cards"]):
        if not isinstance(entry, dict):
            raise ValueError(f"cards[{index}] must be an object")
        try:
            cards.append(Card(**entry))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"cards[{index}] — {exc}") from exc
    return cards


if __name__ == "__main__":
    try:
        catalog = load_cards()
    except (ValueError, OSError) as error:
        raise SystemExit(f"Could not load {CATALOG_PATH} — {error}") from error
    print(f"Loaded {len(catalog)} cards from {CATALOG_PATH}")

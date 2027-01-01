from dataclasses import dataclass, field
from worldseed.core.coords import WorldPos


@dataclass(frozen=True, slots=True)
class GameEvent:
    turn: int
    message: str
    xp: int = field(default=0, compare=False)


@dataclass(frozen=True, slots=True)
class MovedEvent:
    entity_id: int
    old: WorldPos
    new: WorldPos


@dataclass(frozen=True, slots=True)
class GatheredEvent:
    """A delivered stack. Fish weights describe one representative catch."""
    entity_id: int
    position: WorldPos
    item_id: str
    amount: int
    weight_g: int = 0

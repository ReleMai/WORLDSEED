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
class ItemMark:
    """The piece as received, independent of later transfers, wear or renaming."""
    name: str
    material: str
    rarity: str
    traits: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class GatheredEvent:
    """A delivered stack. Fish weights describe one representative catch."""
    entity_id: int
    position: WorldPos
    item_id: str
    amount: int
    weight_g: int = 0
    mark: ItemMark | None = None


@dataclass(slots=True)
class PackReceipt:
    """Capture the actual units at delivery, including the unmarked part of a stack."""
    events: list[object]
    actor: int
    position: WorldPos

    def __call__(self, item_id, amount, pieces=()):
        for piece in pieces:
            gear = piece.components.get('gear', {})
            mark = ItemMark(piece.name, piece.material, gear.get('rarity', ''),
                            tuple(gear.get('traits', {}).items()))
            self.events.append(GatheredEvent(self.actor, self.position, item_id, 1, mark=mark))
            amount -= 1
        if amount > 0:
            self.events.append(GatheredEvent(self.actor, self.position, item_id, amount))

"""Read-only drinking, cooking and collection choices for adjacent water."""
from dataclasses import dataclass

from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.systems.state import pos_key


@dataclass(frozen=True, slots=True)
class WaterAccess:
    source: str = ""
    flask_hydration: int = 0
    vessel: bool = False
    pot: bool = False
    fire: bool = False

    @property
    def nearby(self) -> bool:
        return self.source in ("well", "fresh")

    @property
    def carried(self) -> bool:
        return self.flask_hydration > 0

    @property
    def can_drink(self) -> bool:
        return self.nearby or self.carried

    @property
    def hydration(self) -> int:
        if self.source == "well":
            return 55
        if self.carried:
            return self.flask_hydration
        return 45 if self.source == "fresh" else 0

    @property
    def can_collect(self) -> bool:
        return self.vessel and (self.source == "well" or
                                (self.source == "fresh" and self.pot and self.fire))

    @property
    def missing_source(self) -> str:
        if self.source == "salty":
            return "Salt or brackish water. Find freshwater or a well."
        return "Stand beside freshwater or an intact well."

    @property
    def drink_note(self) -> str:
        if self.source == "well":
            return f"+{self.hydration} water · Clean well water"
        if self.carried:
            return f"+{self.hydration} water · Uses 1 carried flask"
        if self.source == "fresh":
            return f"+{self.hydration} water · Untreated freshwater · illness risk"
        return self.missing_source

    @property
    def collection_note(self) -> str:
        if not self.nearby:
            return self.missing_source
        if self.source == "well":
            return "Draw from the well" if self.vessel else "Bring a bowl, pot or waterskin."
        if not self.pot or not self.fire:
            needs = (["a pot"] if not self.pot else []) + (["a nearby fire"] if not self.fire else [])
            return "Boiling requires " + " and ".join(needs) + "."
        return "Boil freshwater in your pot"

    @property
    def cooking_note(self) -> str:
        if self.source == "well":
            return "Uses the nearby well"
        if self.source == "fresh":
            return "Boils nearby freshwater"
        if self.carried:
            return "Uses 1 carried clean water"
        return "Needs freshwater, a well or carried clean water"


def visible_source_at(sim, cell: WorldPos) -> str:
    """Classify a prepared, visible water cell without authorizing its use."""
    pos = sim.player_pos
    if cell.z != pos.z or (getattr(sim, "interiors", None) and sim.interiors.player_presence() is not None):
        return ""
    visible = getattr(sim, "visible_tiles_set", None)
    if visible is not None and cell != pos and pos_key(cell.x, cell.y, cell.z) not in visible:
        return ""
    overlay = getattr(sim, "settlement_physicalization", None)
    piece = overlay.piece_def_at(cell) if overlay else None
    if piece and "well" in piece.tags:
        structure_at = getattr(overlay, "structure_at", None)
        structure = structure_at(cell) if structure_at else None
        return "" if getattr(structure, "destroyed", False) else "well"
    read_tile = getattr(sim.world, "prepared_tile_at", None) or sim.world.tile_at
    tile = read_tile(cell)
    if tile is None:
        return ""
    fluid_at = getattr(sim.environment, "fluid_at", None)
    return natural_source(tile, fluid_at(cell) if fluid_at else None)


def natural_source(tile, fluid=None) -> str:
    """Classify terrain for both survival commands and new-world siting."""
    tags = tile.terrain.tags
    # The pre-v6 deep ocean lacks a salinity tag.
    if "saltwater" in tags or "brackish" in tags or getattr(tile, "terrain_id", "") == "core:water":
        return "salty"
    if ("water_source" in tags or "freshwater" in tags
            or (fluid and fluid.fluid == "water" and fluid.amount > 10)):
        return "fresh"
    return ""


def nearby_source(sim, pos: WorldPos, target: WorldPos | None = None) -> str:
    """Explicit targets cannot silently use a different cell or the outside anchor."""
    if getattr(sim, "interiors", None) and sim.interiors.player_presence() is not None:
        return ""
    if target is not None:
        if (not isinstance(target, WorldPos) or target.z != pos.z
                or abs(pos.x-target.x) + abs(pos.y-target.y) > 1):
            return ""
        cells = (target,)
    else:
        cells = (pos.moved(dx, dy) for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)))
    source = ""
    for cell in cells:
        candidate = visible_source_at(sim, cell)
        if candidate == "well":
            return candidate
        if candidate == "fresh" or not source:
            source = candidate
    return source


def water_access(sim, target: WorldPos | None = None) -> WaterAccess:
    inv = sim.entities.get(sim.player_id, Inventory)
    source = nearby_source(sim, sim.player_pos, target)
    flask = sim.registry.items.get("core:clean_water") if target is None and inv.count("core:clean_water") else None
    carried = flask.hydration if flask else 0
    if source not in ("fresh", "well"):
        return WaterAccess(source, carried)
    tags = {tag for iid, n in inv.items.items() if n > 0 and iid in sim.registry.items
            for tag in sim.registry.items[iid].tags}
    vessel = inv.count("core:waterskin") > 0 or bool(tags & {"water_container", "pot", "bowl"})
    fire = source == "fresh" and any(
        "fire" in sim.registry.structures[sid].tags
        for sid in sim._player_station_ids() if sid in sim.registry.structures
    )
    return WaterAccess(source, carried, vessel, "pot" in tags, fire)

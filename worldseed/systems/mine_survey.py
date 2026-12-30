"""Finite cave cross-sections for player sounding and professional prospecting."""
from dataclasses import dataclass

from worldseed.content.registry import TerrainDef
from worldseed.core.coords import WorldPos
from .mine_water import SIDES, depth_at
from .state import pos_key

BEARINGS = ("north", "east", "south", "west")


def assays(rows):
    results = []
    for base, rarity, distance, depth, prospecting, skill, practice, water, fit, yield_qty, assigned in rows:
        value = base + 2 * rarity + min(18, distance // 24) + min(8, depth // 2)
        time = max(10, 34 + 2 * depth - 2 * (skill + practice)) + water // 8
        qty = 0 if water >= 220 else min(fit, yield_qty + skill // 4)
        score = (100 * value + 20 * rarity * prospecting + 5000 * assigned + 25 * qty
                 - distance * max(3, 11 - prospecting) - 4 * water)
        results.append((score, value, time, qty))
    return results


def survey(cells, width):
    """Shortest walk and initial bearing to each stand. Cardinal ties start north."""
    center = len(cells) // 2
    steps = [-1] * len(cells)
    first = [-1] * len(cells)
    if not cells[center]:
        return steps, first
    steps[center] = 0
    queue = [center]
    for i in queue:
        y, x = divmod(i, width)
        for d, (dx, dy) in enumerate(SIDES):
            if not (0 <= x + dx < width and 0 <= y + dy < width):
                continue
            j = i + dx + dy * width
            if cells[j] and steps[j] < 0:
                steps[j] = steps[i] + 1
                first[j] = d if i == center else first[i]
                queue.append(j)
    return steps, first


@dataclass(frozen=True, slots=True)
class Face:
    target: WorldPos
    terrain: TerrainDef
    stand: WorldPos
    steps: int
    direction: int
    water: int


def accessible_faces(mine, origin, radius, read):
    """Use actual terrain including excavations and site overlays, never x-ray rock."""
    width = 2 * radius + 1
    cells = [0] * (width * width)
    walls = {}
    for dy in range(-radius, radius + 1):
        span = radius - abs(dy)
        for dx in range(-span, span + 1):
            pos = origin.moved(dx, dy)
            terrain = read(pos).terrain
            if terrain.passable:
                structure = mine.state.structures.get(pos_key(pos.x, pos.y, pos.z))
                if structure and not mine.registry.structures[structure.structure_id].passable:
                    continue
                if depth_at(mine.state, pos) < 220:
                    cells[(radius + dy) * width + radius + dx] = 1
            elif terrain.gather_item and terrain.depleted_to and ("rock" in terrain.tags or "ore" in terrain.tags):
                walls[pos] = terrain
    steps, first = mine._survey(cells, width)
    faces = {}
    for i, distance in enumerate(steps):
        if distance < 0:
            continue
        y, x = divmod(i, width)
        stand = origin.moved(x - radius, y - radius)
        for d, (dx, dy) in enumerate(SIDES):
            target = stand.moved(dx, dy)
            if target not in walls:
                continue
            water = depth_at(mine.state, stand)
            old = faces.get(target)
            if old and (old.water, old.steps) <= (water, distance):
                continue
            faces[target] = Face(target, walls[target], stand, distance, first[i] if distance else d, water)
    return sorted(faces.values(), key=lambda f: (f.steps, f.water, f.target.y, f.target.x))


def sound(sim):
    """A paid local prospecting action. Reports a bearing, never actors or loot."""
    origin = sim.player_pos
    if sim.interiors.player_presence() is not None:
        return False, "Survey the rock outside."
    world = sim.world
    read = world.underground_reader() if hasattr(world, "underground_reader") else world.tile_at
    if not origin.z:
        below = origin.moved(0, 0, -1)
        tile = read(below).terrain
        if "shaft" not in world.tile_at(origin).terrain.tags or "shaft" not in tile.tags:
            warning = " Expect flooding." if "water_source" in tile.tags else ""
            mineral = "ruin" not in tile.tags and ("rock" in tile.tags or "ore" in tile.tags)
            material = tile.name.lower() if mineral else (
                "an open chamber" if tile.passable else "solid ground")
            return True, f"The rock below sounds like {material}.{warning}"
        origin = below
    wet = depth_at(sim.state, origin)
    if wet >= 220:
        return True, f"Level {-origin.z} flooded ({wet}/255). Bail from the shaft above."
    radius = min(10, 5 + sim.player_skill("mining"))
    faces = accessible_faces(sim.mining_profession, origin, radius, read)
    ore = next((f for f in faces if "ore" in f.terrain.tags), None)
    spring = next((f for f in faces if "water_source" in f.terrain.tags), None)
    text = f"Level {-origin.z}, water {wet}/255."
    if ore:
        text += f" {ore.terrain.name} within {ore.steps + 1} steps, start {BEARINGS[ore.direction]}."
    else:
        text += f" No open seam within the {radius}-tile survey."
    if spring:
        text += f" Aquifer {spring.steps + 1} steps away via {BEARINGS[spring.direction]}."
    return True, text

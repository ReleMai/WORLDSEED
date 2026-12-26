"""Final wilderness placement on the prepared, inhabited starting landscape."""
from collections import deque

from worldseed.core.coords import WorldPos
from worldseed.systems.ecology import ECO_CELL
from worldseed.systems.water_access import natural_source
from worldseed.world.region_blocks import REGION_SIZE


# The broad climate probe may put all nearby forage below a projected river.
# Search up to 44 walking steps within the already active ecology cell.
SEARCH_STEPS = 44
_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))
_SUPPLIES = ("core:stone", "core:stout_branch", "core:brush", "food")


def _neighbors(point):
    x, y = point
    for dx, dy in _DIRECTIONS:
        yield x + dx, y + dy


def _distances(paths, targets):
    """One reverse flood per supply, including cardinal reach of blocked tiles."""
    distance = dict.fromkeys(targets, 0)
    queue = deque(targets)
    while queue:
        cell = queue.popleft()
        for step in _neighbors(cell):
            if step in paths and step not in distance:
                distance[step] = distance[cell] + 1
                queue.append(step)
    return distance


def wilderness_start(sim, origin: WorldPos) -> WorldPos:
    """Choose once before discovery, using only prepared terrain and resources."""
    center = origin.x, origin.y
    ecology = origin.x // ECO_CELL, origin.y // ECO_CELL
    supplies = {key: set() for key in (*_SUPPLIES, "tree", "water")}
    paths = {}
    # A pre-drainage candidate can itself have acquired a blocker. Consider
    # adjacent landings even then, without counting that cell as a path.
    queue = deque([(center, 0)])
    queue.extend((point, 1) for point in _neighbors(center))
    seen = {point for point, _ in queue}
    while queue:
        point, steps = queue.popleft()
        x, y = point
        if (x // ECO_CELL, y // ECO_CELL) != ecology:
            continue
        pos = WorldPos(x, y)
        resident, placement = sim.resources.resident_placement(pos)
        if not resident:
            continue
        tile = sim.world.prepared_tile_at(pos)
        if tile is None:
            continue
        if natural_source(tile) == "fresh":
            supplies["water"].add(point)
        if not tile.terrain.passable or "water" in tile.terrain.tags:
            continue
        if (not sim.building.passable(pos) or sim.property_security.blocks_player(pos)
                or not sim.environment.fluid_passable(pos)):
            continue
        feature = sim.resources.prepared_feature_at(pos) if placement else None
        if feature and feature.stage == "mature":
            definition = sim.registry.resources[feature.feature_id]
            if "tree" in definition.tags:
                supplies["tree"].add(point)
            if not definition.required_tool_tag and "natural_container" not in definition.tags:
                for item in definition.yields:
                    if item in supplies:
                        supplies[item].add(point)
                    if sim.registry.items[item].nutrition > 0:
                        supplies["food"].add(point)
            if definition.blocks_movement:
                continue
        paths[point] = steps
        if steps < SEARCH_STEPS:
            for other in _neighbors(point):
                if other not in seen:
                    seen.add(other)
                    queue.append((other, steps + 1))

    if not paths:
        return origin
    distances = {key: _distances(paths, sites) for key, sites in supplies.items()}
    occupied = {(n.x, n.y) for n in sim.npcs.nearby_npcs(origin, SEARCH_STEPS)}
    threats = []
    radius = SEARCH_STEPS + 24
    for creature in sim.state.creatures.near_rect(origin.x - radius, origin.y - radius,
                                                  origin.x + radius, origin.y + radius, 0):
        if creature.hp <= 0:
            continue
        occupied.add((creature.x, creature.y))
        species = sim.registry.species[creature.species_id]
        if not creature.domestic and species.aggression >= 50:
            threats.append((creature.x, creature.y, max(8, species.vision + 4)))

    def rank(point):
        x, y = point
        margin = min((abs(x - cx) + abs(y - cy) - reach for cx, cy, reach in threats), default=0)
        near = [distances[key].get(point, 99) for key in _SUPPLIES]
        water = distances["water"].get(point, 99)
        timber = distances["tree"].get(point, 99)
        # Prefer keeping the first few footsteps inside the prepared region.
        clear = all(5 <= value % REGION_SIZE < REGION_SIZE - 5 for value in point)
        # Keep enough space to move away from predators. Prefer the shortest
        # relocation meeting practical walking budgets over a perfect pile.
        return (min(0, margin), sum(d <= 8 for d in near), water <= 24, timber <= 24, clear,
                -sum(max(0, d - 5) for d in near), -max(0, water - 10),
                -paths[point], -y, -x)

    unoccupied = paths.keys() - occupied
    options = [point for point in unoccupied if sum(other in paths for other in _neighbors(point)) >= 2]
    return WorldPos(*max(options or unoccupied, key=rank, default=center))

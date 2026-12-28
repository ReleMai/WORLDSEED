"""One-time setup for a survivor who wakes in a forest after nightfall."""
from collections import deque
from itertools import islice

from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Position, Vitals
from worldseed.systems import night_visitors
from worldseed.systems.ecology import ECO_CELL
from worldseed.world.start_sites import land_sites

ORIGIN = "naked_and_afraid"
LABEL = "Naked and Afraid"
START_MINUTE = 22 * 60
_CARDINAL = ((0,-1), (1,0), (0,1), (-1,0))


def forest_region(world):
    """Select woodland climate before drainage, using the existing v8 land survey."""
    trees = [r for r in world.registry.resources.values() if "tree" in r.tags
             and (not r.terrains or "core:forest" in r.terrains)]
    for _, _, x, y in islice(land_sites(world.generator), 512):
        # Keep room for the opening chase inside one ecology cell. Sample
        # either side when a broad survey site lies on a cell boundary.
        for sx in ((x-64,x+64) if x%ECO_CELL == 0 else (x,)):
            for sy in ((y-64,y+64) if y%ECO_CELL == 0 else (y,)):
                p = WorldPos(sx,sy)
                climate = world.generator.sample_fields(p)
                if not any(tree.min_temp <= climate.temperature <= tree.max_temp and
                           tree.min_moisture <= climate.moisture <= tree.max_moisture for tree in trees):
                    continue
                if world.generator.terrain_at(p) != "core:forest":
                    continue
                if sum(world.generator.terrain_at(p.moved(dx*18,dy*18)) == "core:forest"
                       for dx,dy in _CARDINAL) >= 3:
                    return p
    raise RuntimeError("No woodland climate was found for this seed. Try another seed.")


def _approaches(origin, clear, first_side):
    """Reach both monster sites on foot and keep a way out on the other side."""
    sides = [[] for _ in _CARDINAL]
    visited = {origin}
    queue = deque([(origin,0)])
    while queue:
        p, cost = queue.popleft()
        dx,dy = p.x-origin.x,p.y-origin.y
        if 10 <= abs(dx)+abs(dy) <= 15:
            side = (0 if dy < 0 else 2) if abs(dy)>abs(dx) else (3 if dx<0 else 1)
            sides[side].append(p)
        if cost >= 18:
            continue
        for i,j in _CARDINAL:
            q = p.moved(i,j)
            if q in visited:
                continue
            visited.add(q)
            if clear(q):
                queue.append((q,cost+1))
    for shift in range(4):
        index = (first_side+shift)%4
        group = sides[index]
        if not group or not sides[(index+2)%4]:
            continue
        # Start the pair on one flank instead of surrounding the survivor.
        first = group[0]
        second = next((p for p in reversed(group) if abs(p.x-first.x)+abs(p.y-first.y) >= 5), None)
        if second:
            return first, second
    return ()


def clearing(sim, origin):
    """Read prepared ground only, after roads, households and wildlife are present."""
    region = origin.x//ECO_CELL, origin.y//ECO_CELL
    ground = {}

    def inspect(p):
        if p not in ground:
            ready, placement = sim.resources.resident_placement(p)
            tile = sim.world.prepared_tile_at(p) if ready else None
            feature = sim.resources.prepared_feature_at(p) if tile and placement else None
            obj = sim.registry.resources[feature.feature_id] if feature and feature.stage == "mature" else None
            ground[p] = tile, obj
        return ground[p]

    # A fixed spiral samples progressively wider rings. The exact final site
    # never crosses out of the active ecology cell or requires new geography.
    for ring in range(17):
        for y in range(-ring,ring+1):
            for x in range(-ring,ring+1):
                if max(abs(x),abs(y)) != ring:
                    continue
                p = origin.moved(x*6,y*6)
                if (p.x//ECO_CELL,p.y//ECO_CELL) != region or any(
                        not 20 <= axis%ECO_CELL < ECO_CELL-20 for axis in (p.x,p.y)):
                    continue
                tile, obj = inspect(p)
                if not tile or tile.terrain_id != "core:forest" or (obj and obj.blocks_movement):
                    continue
                if sim.npcs.nearby_npcs(p,32):
                    continue
                if any(sim.settlement_physicalization.cell_at(p.moved(i,j)) is not None
                       for j in range(-18,19) for i in range(-18,19)):
                    continue
                trees = [max(abs(i),abs(j)) for j in range(-5,6) for i in range(-5,6)
                         if (tree := inspect(p.moved(i,j))[1]) and "tree" in tree.tags]
                if len(trees) < 4 or min(trees) > 3:
                    continue
                wildlife = [c for c in sim.state.creatures.near_rect(p.x-20,p.y-20,p.x+20,p.y+20,0)
                            if c.hp > 0]
                if any(abs(c.x-p.x)+abs(c.y-p.y) < 8 for c in wildlife):
                    continue
                occupied = {(c.x,c.y) for c in wildlife}

                def clear(q):
                    tile, obj = inspect(q)
                    return bool(tile and tile.terrain.passable and "water" not in tile.terrain.tags
                                and not (obj and obj.blocks_movement)
                                and (q.x,q.y) not in occupied and sim.building.passable(q)
                                and sim.environment.fluid_passable(q)
                                and not sim.property_security.blocks_player(q))

                if not clear(p) or sum(clear(p.moved(i,j)) for i,j in _CARDINAL) < 3:
                    continue
                side = hash_u64(sim.seed, "night-opening-flank", p.x, p.y) % 4
                sites = _approaches(p, clear, side)
                if sites:
                    return p, sites
    raise RuntimeError("No isolated woodland clearing was accessible. Try another seed.")


def begin(sim, origin):
    """Commit the opening before initial sight, discovery and encounter locality."""
    p, sites = clearing(sim, origin)
    sim.entities.get(sim.player_id, Position).value = p
    vitals = sim.entities.get(sim.player_id, Vitals)
    sim.combat.player_collision_injury(vitals, sim.turn, 20, "A fall in the woods")
    night_visitors.update(sim, opening_sites=sites)
    return p

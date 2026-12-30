"""Local water is finite. A shaft connects levels only where both ends exist."""
from functools import lru_cache

from worldseed.core.coords import WorldPos
from .state import FluidCell, pos_key

SIDES = ((0, -1), (1, 0), (0, 1), (-1, 0))


def depth_at(state, pos):
    cell = state.fluids.get(pos_key(pos.x, pos.y, pos.z))
    return cell.amount if cell else 0


def balance(rows):
    """Each opening cell can spend only its own volume, even after receiving flow."""
    amounts = [row[0] for row in rows]
    for i, (available, below, *sides) in enumerate(rows):
        if below >= 0:
            moved = min(64, available, 255 - amounts[below])
            amounts[i] -= moved
            amounts[below] += moved
            available -= moved
        for j in sides:
            if j < 0 or available < 2 or amounts[i] <= amounts[j]:
                continue
            moved = min(16, available, (amounts[i] - amounts[j]) // 2)
            amounts[i] -= moved
            amounts[j] += moved
            available -= moved
    return amounts


def flow(env):
    fluids = env.state.fluids
    if not fluids:
        return
    # Do not let cache residency decide where a spill can go after save/load.
    # Read at most the four neighboring tiles and the next shaft landing.
    world = env.world
    read = getattr(world, "tile_at", None)
    surface = world.surface_reader() if hasattr(world, "surface_reader") else read
    cave = world.underground_reader() if hasattr(world, "underground_reader") else read

    @lru_cache(maxsize=512)
    def terrain(pos):
        reader = cave if pos.z < 0 else (surface if pos.z == 0 else read)
        if not reader:
            return None
        tile = reader(pos).terrain
        if not tile.passable:
            return None
        structure = env.state.structures.get(pos_key(pos.x, pos.y, pos.z))
        if structure and not env.registry.structures[structure.structure_id].passable:
            return None
        return tile

    cells = sorted(fluids.values(), key=lambda f: (f.z, f.y, f.x))
    indices = {WorldPos(f.x, f.y, f.z): i for i, f in enumerate(cells)}
    opening = len(cells)
    rows = []
    for i in range(opening):
        source = cells[i]
        pos = WorldPos(source.x, source.y, source.z)
        here = terrain(pos) if source.amount else None
        if not here:
            rows.append((source.amount, -1, -1, -1, -1, -1))
            continue

        def target(dest, vertical=False):
            tile = terrain(dest)
            if not tile or (vertical and "shaft" not in tile.tags):
                return -1
            j = indices.get(dest)
            if j is None:
                indices[dest] = j = len(cells)
                cells.append(FluidCell(dest.x, dest.y, dest.z, source.fluid, 0, source.contamination))
            # Keep incompatible fluids separate. A trickle cannot purify brine.
            other = cells[j]
            return j if (other.fluid, other.contamination) == (source.fluid, source.contamination) else -1

        below = target(pos.moved(0, 0, -1), True) if "shaft" in here.tags else -1
        turn = (pos.x + pos.y) % 4
        sides = [target(pos.moved(dx, dy)) for dx, dy in SIDES[turn:] + SIDES[:turn]]
        rows.append((source.amount, below, *sides))
    rows.extend([(0, -1, -1, -1, -1, -1)] * (len(cells) - opening))
    for i, amount in enumerate(env._fluid_balance(rows)):
        f = cells[i]
        if amount == f.amount and amount > 0:
            continue
        f.amount = amount
        key = pos_key(f.x, f.y, f.z)
        if amount and i >= opening:
            fluids[key] = f
        elif not amount and i < opening:
            del fluids[key]


def bail(sim, inv):
    """Haul a finite bucket up one landing, preferably into an adjacent ditch."""
    pos = sim.player_pos
    below = pos.moved(0, 0, -1)
    if (sim.interiors.player_presence() is not None or
            any("shaft" not in sim.world.tile_at(p).terrain.tags for p in (pos, below))):
        return False, "Stand on a shaft above the flooded landing."
    source = sim.environment.fluid_at(below)
    if not source or source.fluid != "water" or source.amount <= 0:
        return False, "There is no water to bail on the landing below."
    if not any(qty > 0 and iid in sim.registry.items and
               (iid == "core:waterskin" or {"water_container", "pot", "bowl"}.intersection(sim.registry.items[iid].tags))
               for iid, qty in inv.items.items()):
        return False, "Bring a bowl, pot or waterskin to bail the shaft."
    outlets = []
    for dx, dy in SIDES:
        dest = pos.moved(dx, dy)
        key = pos_key(dest.x, dest.y, dest.z)
        tile = sim.world.tile_at(dest).terrain
        if "shaft" in tile.tags or not tile.passable or not sim.building.passable(dest, True):
            continue
        channel = sim.state.channels.get(key)
        if channel:
            if channel.water < 100 and not source.contamination:
                outlets.append((0, channel.water, key, dest))
            continue
        cell = sim.environment.fluid_at(dest)
        if not cell or (cell.fluid == source.fluid and cell.contamination == source.contamination and cell.amount < 255):
            outlets.append((1, cell.amount if cell else 0, key, dest))
    if not outlets:
        return False, "No open outlet here. Clear a neighboring tile or ditch."
    ground, current, key, dest = min(outlets)
    amount = min(64, source.amount, (255 if ground else 100) - current)
    if ground:
        sim.state.fluids[key] = FluidCell(dest.x, dest.y, dest.z, source.fluid, current + amount, source.contamination)
    else:
        sim.state.channels[key].water += amount
    source.amount -= amount
    if not source.amount:
        del sim.state.fluids[pos_key(below.x, below.y, below.z)]
    outlet = "beside the shaft" if ground else "into the irrigation channel"
    return True, f"You lift {amount} water {outlet}. Landing depth {source.amount}/255."

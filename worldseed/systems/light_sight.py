"""Join exposed outdoor lights to direct player sight, once per observation."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from . import charcoal, workshop_fire
from .hearth import brightness, remaining
from .illumination import lamps_lit
from .state import pos_key
from .stealth_rules import natural_obstruction
from .watch_duty import carries_torch


# The 25-bit outdoor shader stencil. Every intermediate cell in the small
# rectangle must be clear, including both sides of each diagonal corner.
_POOL = tuple(
    (dx, dy, 1 << ((dy+2)*5+dx+2),
     tuple((i, j) for i in range(min(0, dx), max(0, dx)+1)
           for j in range(min(0, dy), max(0, dy)+1) if i or j))
    for dy in range(-2, 3) for dx in range(-2, 3) if 0 < dx*dx+dy*dy <= 5
)


_EMBERS = tuple(row for row in _POOL if abs(row[0])<=1 and abs(row[1])<=1)


def _spill(source, is_open, embers=False):
    x, y, z = source
    for dx, dy, bit, path in (_EMBERS if embers else _POOL):
        if all(is_open((x+i, y+j, z)) for i, j in path):
            yield (x+dx, y+dy, z), bit


def fire_spill(source, open_cells, embers=False):
    """GPU spill is limited to ground already admitted to the snapshot."""
    return sum(bit for _, bit in _spill(source, open_cells.__contains__, embers))


def _sources(sim, pos, radius, rim, embers):
    state, minute = sim.state, sim.clock.minute
    bounds = pos.x-radius, pos.y-radius, pos.x+radius, pos.y+radius, pos.z
    for flame in state.fires.near_rect(*bounds):
        if flame.fuel > 0 and flame.intensity > 0:
            yield flame.x, flame.y, flame.z
    for station in state.structures.near_rect(*bounds):
        if (station.x, station.y, station.z) not in rim:
            continue
        if station.structure_id==charcoal.STACK and station.condition>0:
            cell=station.x,station.y,station.z
            if charcoal.glowing(state,"stack:"+pos_key(*cell),minute):
                embers.add(cell)
            continue
        definition = sim.registry.structures.get(station.structure_id)
        if (station.condition > 0 and definition and 'fire' in definition.tags
                and brightness(remaining(station, minute))
                and not sim.building.wet_station(station, minute)):
            yield station.x, station.y, station.z
    night = lamps_lit(minute)
    if night:
        from .trauma import blackout
        for npc in sim.npcs.indexed_npcs_in_rect(*bounds):
            if (npc.x, npc.y, npc.z) not in rim:
                continue
            if (carries_torch(npc, minute) and npc.hp > 0 and npc.uid not in state.interior_actors
                    and state.combat_recovery.get(npc.uid, 0) <= minute and not blackout(npc.wounds, minute)):
                if state.cargo and any(t.get('shipment_uid') for t in npc.tasks):
                    from .cargo_state import loads
                    if loads(state, npc.uid):
                        continue
                yield npc.x, npc.y, npc.z
    if pos.z:
        return
    physical = sim.settlement_physicalization
    for cell in rim:
        placement=physical.cell_at(WorldPos(*cell))
        fixture = getattr(placement, 'fixture_piece_id', '')
        if (placement and getattr(state,"charcoal_stacks",None)
                and charcoal.glowing(state,charcoal.yard_uid(placement),minute)):
            embers.add(cell)
        if fixture == 'core:camp_bonfire' or (night and fixture == 'core:street_lantern'):
            yield cell
        elif placement and (workshop_fire.outdoor(sim,placement,fixture)
                or workshop_fire.outdoor(sim,placement,getattr(placement,"structure_piece_id",""))):
            yield cell


def attached_sight(sim, pos, radius, observed, opacity):
    """Only the original sight circle grants emitters, never a second pool."""
    # Inner pools, including the player's own torch, already fit entirely
    # in direct sight. No light can restore a blocked player ray.
    inner = max(0, radius-3)**2
    rim = {c for c in observed if (c[0]-pos.x)**2 + (c[1]-pos.y)**2 > inner}
    embers = set()
    sources = rim.intersection(_sources(sim, pos, radius, rim, embers))
    if not sources and not embers:
        return ()
    physical = sim.settlement_physicalization
    cabins = sim.homestead.completed_shells
    clear, visible = {}, {}

    def exposed(cell):
        point = WorldPos(*cell)
        roof = sim.state.roofs.get(pos_key(*cell))
        if (opacity.get(cell) or (roof and roof.condition > 0)
                or cell in cabins or physical.shell_at(point)):
            return False
        plan = physical.cell_at(point)
        if plan and (plan.room_id or plan.roof_piece_id):
            return False
        if plan and plan.structure_piece_role in ('entrance', 'interior_door'):
            door = sim.state.door_security.get(plan.structure_piece_uid)
            if door and door.locked and not door.forced:
                return False
        tile = sim.world.prepared_tile_at(point)
        if not tile or tile.terrain.blocks_sight or sim.building.blocks_sight(point):
            return False
        return not natural_obstruction(sim.resources, physical, point, 'blocks_sight')

    def open_ray(cell):
        if cell not in clear:
            clear[cell] = exposed(cell)
        return clear[cell]

    def in_view(cell):
        x, y, z = cell
        # Reuse the player's Bresenham geometry, but never generate terrain
        # or resources just to illuminate a cell beyond the original horizon.
        if cell not in visible:
            visible[cell] = open_ray(cell) and all(open_ray((pos.x+i, pos.y+j, z))
                for i, j in sim._sight_offsets(x-pos.x, y-pos.y))
        return visible[cell]

    extra = set()
    for source in sources | embers:
        if in_view(source):
            for cell, _ in _spill(source, in_view, source not in sources):
                if (cell[0]-pos.x)**2 + (cell[1]-pos.y)**2 > radius*radius:
                    extra.add(cell)
    return sorted(extra)

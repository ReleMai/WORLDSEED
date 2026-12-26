"""Bounded right-click approaches over already visible, prepared outdoor cells."""
from __future__ import annotations
from worldseed.core.coords import WorldPos
from worldseed.sim.commands import MoveCommand, PickupCommand
from worldseed.systems.pathfinding import local_path
from worldseed.systems.state import pos_key
from worldseed.world.region_blocks import region_coords

MAX_AUTO_MOVES=24
MAX_TARGET_DISTANCE=14

def _prepared_passable(sim,pos,visible):
    if pos_key(pos.x,pos.y,pos.z) not in visible:return False
    tile=sim.world.prepared_tile_at(pos)
    if tile is None:return False
    terrain=sim.registry.terrains.get(tile.terrain_id)
    if terrain is None or not terrain.passable:return False
    if sim.settlement_physicalization.shell_at(pos) is not None:return False
    if sim.resources.blocks_movement(pos) and not sim.settlement_physicalization.clears_natural_feature(pos):
        return False
    if not sim.building.passable(pos,True):return False
    if sim.property_security.blocks_player(pos):return False
    if not sim.environment.fluid_passable(pos):return False
    return True

def walk_to_visible_target(sim, actor, target, *, landing=None, budget=MAX_AUTO_MOVES):
    """Move within cardinal reach or onto an exact exterior landing.

    Plan only after confirmation. A command can change sight, location or
    combat state, so the original path never grants permission for later steps.
    """
    start = sim.player_pos
    if (sim.interiors.player_presence() is not None or target.z != start.z
            or abs(target.x-start.x) + abs(target.y-start.y) > MAX_TARGET_DISTANCE):
        return 0, 'Move closer to the target first.'
    key = pos_key(target.x,target.y,target.z)
    if key not in sim.visible_tiles_set:
        return 0, 'The target is no longer in sight.'
    if sim.combat_active():
        return 0, 'Automatic movement stopped. Combat needs your attention.'
    visible = sim.visible_tiles_set
    # A diagonally adjacent plant across a boundary can be reached from
    # either side. Prefer an equally short approach in the current region
    # instead of activating a new settlement just to stand beside the plant.
    region = region_coords(start.x, start.y)
    local_budget = 0
    path = []
    if landing is None and region != region_coords(target.x, target.y):
        distance = abs(target.x-start.x) + abs(target.y-start.y)
        if any(region_coords(target.x+dx, target.y+dy) == region
               for dx, dy in ((1,0), (-1,0), (0,1), (0,-1))):
            local_budget = distance
            path = local_path(start, target, lambda q: region_coords(q.x, q.y) == region
                              and _prepared_passable(sim, q, visible),
                              max_nodes=local_budget, goal_radius=1)
    if not path:
        path = local_path(start, landing or target, lambda q: _prepared_passable(sim,q,visible),
                          max_nodes=320-local_budget, goal_radius=0 if landing else 1)
    if not path or len(path)-1 > budget:
        return 0, 'No safe visible path. Move closer first.'
    for moved, step in enumerate(path[1:], 1):
        before = sim.player_pos
        if pos_key(step.x,step.y,step.z) not in sim.visible_tiles_set:
            return moved-1, 'The path is no longer visible.'
        sim.execute(MoveCommand(actor,step.x-before.x,step.y-before.y))
        if sim.player_pos != step or sim.interiors.player_presence() is not None:
            return moved, 'Automatic movement stopped at an obstacle.'
        if sim.combat_active():
            return moved, 'Automatic movement stopped. Combat needs your attention.'
        if key not in sim.visible_tiles_set:
            return moved, 'The target is no longer in sight.'
    return len(path)-1, ''

def nearby_piles(sim, target):
    """The same visible neighborhood drives both the choices and the walk."""
    visible = sim.visible_tiles_set
    for y in range(target.y-2, target.y+3):
        for x in range(target.x-2, target.x+3):
            key = pos_key(x,y,target.z)
            if (x,y) == (target.x,target.y) or key not in visible:
                continue
            pile = sim.state.ground_piles.get(key)
            if pile and pile.items:
                yield WorldPos(x,y,target.z), pile


def execute_visible_pickup(sim,actor,target:WorldPos,*,item_id='',nearby=False):
    """Only plan and walk; every actual move and transfer is engine-authoritative."""
    if sim.interiors.player_presence() is not None:
        return 'Leave the interior before collecting outdoor ground items.'
    if target.z!=sim.player_pos.z:
        return 'The target is on another level.'
    origin=sim.player_pos
    if abs(target.x-origin.x)+abs(target.y-origin.y)>MAX_TARGET_DISTANCE:
        return 'Move closer to collect those items.'
    if pos_key(target.x,target.y,target.z) not in sim.visible_tiles_set:
        return 'Move closer until those items are in sight.'
    targets=[target]
    if nearby and item_id:
        extra=[q for q,pile in nearby_piles(sim,target) if pile.items.get(item_id,0)>0]
        extra.sort(key=lambda q:(abs(q.x-target.x)+abs(q.y-target.y),q.y,q.x))
        targets.extend(extra[:7])
    moves=0;collected=0
    for destination in targets:
        pile=sim.state.ground_piles.get(pos_key(destination.x,destination.y,destination.z))
        if not pile or not pile.items or (item_id and not pile.items.get(item_id,0)):
            continue
        steps,problem=walk_to_visible_target(sim,actor,destination,budget=MAX_AUTO_MOVES-moves)
        if problem:
            return (f'Collected from {collected} pile(s). ' if collected else '') + problem
        moves+=steps
        p=sim.player_pos
        dx,dy=destination.x-p.x,destination.y-p.y
        if abs(dx)+abs(dy)>1:
            return 'Automatic pickup stopped before reaching the items.'
        remaining=sim.state.ground_piles.get(pos_key(destination.x,destination.y,destination.z))
        if not remaining or not remaining.items or (item_id and not remaining.items.get(item_id,0)):
            continue
        sim.execute(PickupCommand(actor,dx,dy,item_id))
        collected+=1
    return (f'Collected from {collected} ground pile(s).' if collected
            else 'Those items are no longer available.')

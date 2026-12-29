"""A bounded local search for one adjacent map hex. Never projects a new road."""
from __future__ import annotations
from functools import lru_cache

from worldseed.core.coords import WorldPos
from worldseed.world.hex_grid import Hex, containing
from . import walking
from .pathfinding import local_path
from .state import pos_key
from .swimming import exposure

# A leg may walk around a building, but never auto-navigate distant terrain.
MAX_STEPS = 32


def owns_settlement(state,uid):
    """A ruler's authority is different from owning a house or having good standing."""
    town = state.settlements.get(uid)
    if not town:
        return False
    ruler = state.offices.get(f"office:{town.faction_id}:ruler")
    return bool(town.faction_id=="player" or town.property_owners.get(uid)=="player"
                or ruler and ruler.holder_uid=="player")


def role(sim,p):
    cell = sim.settlement_physicalization.cell_at(p)
    return (cell.structure_piece_role,cell.settlement_id) if cell else ("","")


def gate_stop(sim,p):
    kind,uid = role(sim,p)
    return kind=="town_gate" and not owns_settlement(sim.state,uid)


def distance(a,b):
    return abs(a.x-b.x)+abs(a.y-b.y)


def entry_cost(sim,p,occupied,wet):
    """Use the same prepared ground, structure, road, toll and ford as walking."""
    if (p.x,p.y) in occupied:
        return 0
    physical = sim.settlement_physicalization
    tile = sim.world.prepared_tile_at(p)
    if tile is None:
        return 0
    if role(sim,p)[0]=="town_wall" or physical.shell_at(p):
        return 0
    if sim.property_security.blocks_player(p):
        return 0
    post = physical.border_post_at(p)
    minute = sim.clock.minute
    if post and post.toll_copper>0 and sim.state.player_toll_passes.get(post.uid,0)<=minute:
        return 0
    crossing = walking.crossing_mode(physical,sim.route_planner,p,minute)
    if physical.crossing_at(p) and not crossing:
        return 0
    if walking.built_bridge(sim.building,p):
        crossing = "bridge"
    if (not crossing and not sim.environment.fluid_passable(p)
            or exposure(sim,p,prepared_only=True).mode=="swimming"):
        return 0
    terrain = tile.terrain
    if not sim.building.passable(p,terrain.passable or "water" in terrain.tags):
        return 0
    if not physical.clears_natural_feature(p) and sim.resources.blocks_movement(p):
        return 0
    return walking.ground_cost(sim.state,physical,p,terrain.tags,crossing,wet)


def _wall_ahead(sim,start,goal):
    """Approach a visible entrance if a wall cuts across the requested heading."""
    for p in sim._bresenham(start,goal):
        if p==start or pos_key(p.x,p.y,0) not in sim.visible_tiles_set:
            continue
        kind,uid = role(sim,p)
        if kind in ("town_wall","town_gate"):
            return p,uid
    return None


def _gates_in_sight(sim,uid,start):
    physical = sim.settlement_physicalization
    return sorted((p for p in physical.watch_posts.get(uid,())
                   if pos_key(p.x,p.y,0) in sim.visible_tiles_set and role(sim,p)==("town_gate",uid)),
                  key=lambda p:(distance(start,p),p.y,p.x))


def route(sim,destination: Hex,*,avoid=()):
    """Only propose unseen space. The command verifies each step in current sight.

    Replan when the traveler sees a new obstruction or when a walker moves.
    This prevents the path from quietly scouting hidden gates or terrain.
    """
    start,goal = sim.player_pos,destination.center
    wet = walking.wet_ground(sim.building,start,sim.clock.minute)
    occupied,_ = walking.traffic(sim.state,sim.npcs,start,MAX_STEPS)
    visible = sim.visible_tiles_set

    @lru_cache(maxsize=1024)
    def cost(p):
        if p in avoid:
            return 0
        if pos_key(p.x,p.y,0) not in visible:
            return 12
        return entry_cost(sim,p,occupied,wet)

    def search(point,radius=0):
        return local_path(start,point,cost,max_nodes=480,goal_radius=radius,min_cost=walking.ROAD_COST)

    ahead = _wall_ahead(sim,start,goal)
    if ahead:
        wall,uid = ahead
        if role(sim,wall)[0]=="town_gate":
            gates = [wall]
        else:
            gates = _gates_in_sight(sim,uid,start)
        # Even rulers use the real gate. They may continue the journey through
        # it. Everyone else leaves the atlas on its approach tile.
        for gate in gates[:3]:
            if distance(start,gate)>MAX_STEPS:
                break
            if owns_settlement(sim.state,uid):
                if gate==wall or distance(start,gate)<=1:
                    break
                path = search(gate)
            else:
                path = search(gate,1)
            if path:
                return path,gate
        if not gates or not owns_settlement(sim.state,uid):
            return search(wall,1),wall
    # A blocked centre is common in forests and in town. Aim for a legal
    # nearby tile in the same hex rather than refusing the whole destination.
    candidates = [goal]
    if not cost(goal):
        candidates = sorted((goal.moved(dx,dy) for dx in range(-5,6) for dy in range(-5,6)
                             if abs(dx)+abs(dy)<=5 and cost(goal.moved(dx,dy))),
                            key=lambda p:(distance(p,goal),distance(p,start),p.y,p.x))
    for p in candidates[:4]:
        if containing(p)==destination and (path:=search(p)):
            return path,None
    return [],None

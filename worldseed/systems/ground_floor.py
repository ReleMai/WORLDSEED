"""Map precision room geometry onto the same cells as the town plan."""
from dataclasses import dataclass
from math import floor

from worldseed.core.coords import WorldPos
from worldseed.entities.components import Position

OUTWARD = {"south": (0, 1), "north": (0, -1), "east": (1, 0), "west": (-1, 0)}


@dataclass(frozen=True, slots=True)
class FloorSpace:
    left: float
    top: float
    sx: float
    sy: float
    shell: object

    def world(self, x, y):
        return self.left + x*self.sx, self.top + y*self.sy

    def local(self, x, y):
        return (x-self.left)/self.sx, (y-self.top)/self.sy

    def threshold(self, uid):
        cell = self.shell.entrances[self.shell.door_uids.index(uid)]
        dx, dy = outward(self.shell,cell)
        return (*cell, dx, dy)


def outward(shell,cell):
    if shell.building_form.startswith("log_cabin_"):
        return ((0,1),(-1,0),(0,-1),(1,0))[shell.orientation % 4]
    return OUTWARD[shell.door_side_at(cell)]


def floor_space(sim, plan):
    if plan is None or getattr(getattr(sim, 'world', None), 'settlement_plan_version', 0) < 14:
        return None
    physical = sim.settlement_physicalization
    shell = physical.shell_for_building(plan.building_id)
    if shell is None:
        cabins = getattr(getattr(sim,'homestead',None),'completed_shells',{})
        shell = cabins.get((plan.exterior_x, plan.exterior_y, plan.exterior_z))
    if not shell or shell.uid != plan.building_id or not shell.door_uids:
        return None
    left, top, right, bottom = shell.bounds
    if getattr(plan, "version", 0) == 5:
        # Interior bay boundaries are cut at the exact integer shell cells.
        return FloorSpace(left, top, (right-left+1)/plan.width, (bottom-top+1)/plan.height, shell)
    if getattr(plan,'layout_id','')=='core:modular_home':
        # Each six-metre room maps onto exactly three exterior cells. The
        # sealed edges of the plan, not a common rectangular inset, bound it.
        return FloorSpace(left,top,(right-left+1)/plan.width,(bottom-top+1)/plan.height,shell)
    # The cut corners of hipped plans are traversable street tiles. Keep
    # those outside the room even at its furthest walkable extremities.
    if len(shell.footprint) != (right-left+1)*(bottom-top+1):
        left = max(min(x for x,y in shell.footprint if y == row) for row in range(top,bottom+1))
        right = min(max(x for x,y in shell.footprint if y == row) for row in range(top,bottom+1))
    return FloorSpace(left+.07, top+.07, (right-left+.86)/plan.width,
                      (bottom-top+.86)/plan.height, shell)


def align_actor(sim, plan, uid, actor):
    space = floor_space(sim, plan)
    if not space:
        return
    x, y = space.world(actor.x, actor.y)
    tile = WorldPos(floor(x), floor(y), plan.exterior_z)
    if uid == 'player':
        sim.entities.get(sim.player_id, Position).value = tile
        sim.state.player_fx, sim.state.player_fy = x-tile.x, y-tile.y
    else:
        npc = sim.state.npcs.get(uid)
        if npc is not None:
            npc.x, npc.y, npc.z = tile.x, tile.y, tile.z
            npc.fx, npc.fy = x-tile.x, y-tile.y


def entrance_point(plan, space, uid):
    """Choose a clear landing connected to the furnished circulation space."""
    from worldseed.systems.interiors import interior_path, position_clear
    primary = plan.entry_x, plan.entry_y
    if not space or getattr(plan,'layout_id','')=='core:modular_home' or (uid == space.shell.door_uid and not space.shell.building_form.startswith("log_cabin_")):
        return primary
    x,y,dx,dy = space.threshold(uid)
    u,v = space.local(x+.5, y+.5)
    # Check a bounded fan inward from the jamb, never through a partition.
    for depth in (500, 900, 1350, 1800, 2250):
        for side in (0, 420, -420, 840, -840, 1260, -1260):
            px = (depth if dx < 0 else plan.width-depth) if dx else round(u)+side
            py = (depth if dy < 0 else plan.height-depth) if dy else round(v)+side
            if getattr(plan, "version", 0) == 5:
                # An opening can face the cut corner of an L-shaped house.
                px = round(u + .5*dx/space.sx) - dx*depth if dx else px
                py = round(v + .5*dy/space.sy) - dy*depth if dy else py
            if position_clear(plan, px, py) and interior_path(plan, (px,py), primary) is not None:
                return px,py
    return None


def walk_in_door(sim, before, after):
    """Only a cardinal crossing of the outside face can open a building."""
    if after.z or getattr(sim.world, 'settlement_plan_version', 0) < 14:
        return None
    shell = sim.settlement_physicalization.shell_at(after)
    if shell is None:
        cabins = getattr(getattr(sim,'homestead',None),'completed_shells',{})
        shell = cabins.get((after.x,after.y,after.z))
    cell = after.x, after.y
    if shell and cell in shell.entrances:
        dx,dy = outward(shell, cell)
        if after.moved(dx,dy) == before:
            return shell.door_uids[shell.entrances.index(cell)]
    return None

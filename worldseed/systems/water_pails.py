"""One pail takes one hand. Exchange the empty and full forms as one unit."""
from worldseed.core.coords import WorldPos
from .state import FluidCell, pos_key
from . import stolen_goods

EMPTY, FULL = "core:oak_bucket", "core:water_bucket"
MEASURES = 5


def transfer(sim, inv, cmd):
    from .hauling import near
    from .land_titles import player_work_allowed
    state, p = sim.state, sim.player_pos
    q = WorldPos(cmd.x, cmd.y, p.z)
    key = pos_key(q.x, q.y, q.z)
    if not near(p,q) or key not in sim.visible_tiles_set:
        return 0, "Choose a visible tile beside you."
    filling = cmd.op == "fill"
    old, new = (EMPTY, FULL) if filling else (FULL, EMPTY)
    if state.player_held_tool != old or inv.count(old) <= stolen_goods.count(state, old):
        return 0, "Ready the correct unmarked bucket first."
    ditch = state.channels.get(key)
    puddle = state.fluids.get(key)
    tile = sim.world.tile_at(q)
    if puddle and (puddle.fluid != "water" or puddle.contamination):
        return 0, "Choose clean water."
    if filling:
        from .pack_load import check
        if reason := check(state, sim.registry, inv, {FULL:1}, {EMPTY:1}):
            return 0, reason
        if ditch and ditch.water >= MEASURES:
            ditch.water -= MEASURES
        elif puddle and puddle.amount >= MEASURES:
            puddle.amount -= MEASURES
            if not puddle.amount:
                del state.fluids[key]
        elif ("water" not in tile.terrain.tags or tile.terrain_id.startswith(("core:ocean", "core:estuary"))
              or ditch or puddle):
            return 0, "Need five measures of fresh water."
    else:
        if (not p.z and not player_work_allowed(sim,q)) or key in state.structures:
            return 0, "Pick an open discharge point."
        if ditch:
            if ditch.water + MEASURES > 100:
                return 0, "That ditch is full."
            ditch.water += MEASURES
        elif tile.terrain.passable and "water" not in tile.terrain.tags and (not puddle or puddle.amount <= 175):
            state.fluids.setdefault(key, FluidCell(q.x,q.y,q.z,"water",0)).amount += MEASURES
        else:
            return 0, "Pour into a ditch or onto clear land."
    inv.remove(old, 1)
    inv.add(new, 1)
    state.player_held_tool = new
    return 2, "Filled the bucket." if filling else "Poured five measures of water."

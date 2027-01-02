"""Drag over visible resource nodes. Each gather still uses the ordinary command."""
from worldseed.core.coords import WorldPos
from worldseed.systems.field_orders import MAX_PLOTS, MAX_SIDE
from .auto_pickup import walk_to_visible_target
from .world_actions import harvest_action


def select_area(ctx, a, b):
    left,right = sorted((a[0],b[0]))
    top,bottom = sorted((a[1],b[1]))
    if right-left >= MAX_SIDE or bottom-top >= MAX_SIDE:
        return None
    p = ctx.sim.player_pos
    points = {}
    skipped = 0
    for y in range(top,bottom+1):
        for x in range(left,right+1):
            action = harvest_action(ctx, WorldPos(x,y,p.z), abs(x-p.x)+abs(y-p.y))
            if action and action.feature:
                if action.blocked:
                    skipped += 1
                else:
                    points[x,y] = action.feature
                    if len(points)>MAX_PLOTS:
                        return None
    return points,skipped


def gather(ctx, points, animation):
    from worldseed.app import _gather_positions
    if not points:
        return "No visible resources ready for your tools."
    sim = ctx.sim
    z = sim.player_pos.z
    count = 0
    while points:
        p = sim.player_pos
        if z!=p.z or sim.combat_active() or animation.interrupted():
            return f"Stopped after {count} sites."
        x,y = min(points,key=lambda q:(abs(p.x-q[0])+abs(p.y-q[1]),q[1],q[0]))
        feature = points.pop((x,y))
        target = WorldPos(x,y,z)
        action = harvest_action(ctx,target,abs(p.x-x)+abs(p.y-y))
        if not action or action.feature!=feature or action.blocked:
            continue
        _,problem = walk_to_visible_target(sim,ctx.player_id,target,animate=animation)
        if problem:
            return problem
        if sim.resources.prepared_feature_at(target)==feature and not sim.combat_active():
            result = _gather_positions(ctx,[target])
            if sim.resources.prepared_feature_at(target)==feature:
                return result
            count += 1
    return f"Gathered from {count} sites."

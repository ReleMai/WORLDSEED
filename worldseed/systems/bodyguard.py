"""One watch detail per founded district. Posts refer to actual planned entrances."""
from worldseed.core.coords import WorldPos
from . import party, remains

# Two close escorts and a threshold guard, plus fixed street posts.
POSTS = ("mayoral_manor", "mayoral_manor", "mayoral_manor", "mayoral_manor",
         "treasury", "armory", "command_post", "prison")


def muster(sim, district, seed):
    from .outlaws import KIT, _person
    for index, site in enumerate(POSTS, 2):
        if site not in district["sites"]:
            continue
        npc = _person(sim, district, site, "guard", index, (seed+index*7)%20, KIT["guard"], False)
        npc.backstory["detail"] = str(index - 2) if index < 5 else "street"
        npc.skills.update(melee=5, spears=6)


def sentry(sim, npc, district):
    if npc.backstory.get("detail") != "street":
        return False
    x, y = district["doors"][npc.backstory["post"]]
    post = WorldPos(x, y, 0)
    npc.goal = "guard entrance"
    if party._distance(npc, post) > 1:
        party.advance(sim, npc, post)
    return True


def begin_shift(sim, district):
    """Post a founding detail only after property binding and before the first tick."""
    from .interior_state import InteriorActor
    from .interiors import position_clear
    manor = district["sites"].get("mayoral_manor")
    if not manor:
        return
    plan = sim.interiors.prepare_workplace(manor)
    if not plan:
        return
    occupied = set()
    for uid in district["roster"]:
        npc = sim.state.npcs.get(uid)
        if not npc or not npc.alive or npc.workplace_id!=manor:
            continue
        number = npc.backstory.get("detail")
        if number not in ("0","1","2") or uid in sim.state.interior_actors:
            continue
        point = station(plan,number)
        if point not in occupied and position_clear(plan,*point):
            occupied.add(point)
            sim.interiors._put_actor(uid,InteriorActor(plan.uid,*point,action="patrol",last_tick=sim.clock.minute))
            sim.interiors._refresh_npc_index(uid)


def station(plan, number):
    from .interiors import position_clear
    if number == "2":
        return plan.entry_x, plan.entry_y - 650
    desk = next((f for f in plan.furniture if f.piece_id=="core:frontier_mayoral_manor"), None)
    if desk:
        for offset in (desk.w//2+600, desk.w//2+300, 1250, 950, 660):
            point = desk.x + desk.w//2 + (-offset if number == "0" else offset), desk.y + desk.h + 600
            if position_clear(plan,*point,radius=480):
                return point
    return plan.width//2, plan.height//2


def intercept(interiors, npc, actor, plan, player, minute, row):
    """Walk the same floor and use the same strike and obstruction tests as combat."""
    from . import encounter
    from .interiors import segment_clear
    from worldseed.entities.components import Vitals
    sim = interiors.sim
    if not player or actor.space_id != player.space_id or row.get("chase",0)<=minute:
        return False
    if npc.occupation not in ("guard","warden","general","scout") and row.get("defenders",{}).get(npc.uid,0)<=minute:
        return False
    if not segment_clear(plan,(actor.x,actor.y),(player.x,player.y),radius=1):
        return False
    dx, dy = actor.x-player.x, actor.y-player.y
    if dx*dx+dy*dy <= 1400**2 and remains.indoor_reach(sim,actor):
        vit = sim.entities.get(sim.player_id, Vitals)
        if vit.hp > 0 and sim.state.combat_recovery.get(npc.uid,0)<=minute:
            actor.action = "intercept"
            encounter._respond_one(sim,vit,npc,indoor_offset=(sim._step_sign(dx),sim._step_sign(dy)))
    else:
        goal = player.x, player.y
        if not actor.waypoints or (actor.target_x,actor.target_y) != goal:
            actor.target_x,actor.target_y = goal
            interiors._household_route(plan,actor,goal)
        if actor.waypoints:
            actor.action = "walking"
            interiors._walk_inside(npc,plan,actor)
    return True

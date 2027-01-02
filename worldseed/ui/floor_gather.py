"""Use the same drag controls on visible indoor piles, preserving physical reach."""
from contextlib import nullcontext
from worldseed.presentation.approach_walk import ApproachWalk
from worldseed.sim.commands import MoveCommand, PickupCommand
from worldseed.systems.interiors import reachable_floor_piles, interior_path
from .field_orders import drag
from .session import RouteState


def walk(sim, actor_id, plan, actor, ids, animation):
    budget = 320
    count = 0
    while ids:
        live = [p for p in plan.piles if p.uid in ids and p.items]
        if not live:
            break
        pile = min(live,key=lambda p:((actor.x-p.x)**2+(actor.y-p.y)**2,p.uid))
        ids.remove(pile.uid)
        route = [] if reachable_floor_piles(plan,actor,pile.uid) else interior_path(
            plan,(actor.x,actor.y),(pile.x,pile.y),walking=True)
        for x,y in route or ():
            while not reachable_floor_piles(plan,actor,pile.uid):
                if (budget <= 0 or animation.interrupted() or sim.combat_active()
                        or sim.interiors.player_presence() is not actor):
                    return f"Stopped after {count} piles."
                dx,dy = x-actor.x,y-actor.y
                if max(abs(dx),abs(dy)) <= 90:
                    break
                before = actor.x,actor.y
                sim.execute(MoveCommand(actor_id,(dx>90)-(dx<-90),(dy>90)-(dy<-90)))
                if sim.interiors.player_presence() is not actor or before == (actor.x,actor.y):
                    return "The way is blocked or you left the room."
                budget -= 1
                animation.paint()
                animation.clock.tick(30)
        if animation.interrupted() or sim.combat_active() or sim.interiors.player_presence() is not actor:
            return f"Stopped after {count} piles."
        if reachable_floor_piles(plan,actor,pile.uid):
            sim.execute(PickupCommand(actor_id,interior_pile_uid=pile.uid))
            if any(p.uid == pile.uid and p.items for p in plan.piles):
                return "Some items could not be carried."
            count += 1
            animation.paint()
    return f"Gathered from {count} floor piles."


def run(ctx,term,nav):
    from worldseed import app
    sim = ctx.sim
    driver = getattr(term,"_time_driver",None)
    if sim.combat_active() or driver and driver.paused:
        return "Resume walking before gathering."
    plan,actor = sim.interiors.current_plan(),sim.interiors.player_presence()
    def paint():
        app._present_game_frame(term,ctx,None,"Gather all · move or Esc to stop")
    nav.push(RouteState("field_selection","Select floor items"))
    try:
        with driver.pause_realtime() if driver else nullcontext():
            paint()
            room = term._interior_context
            art = {tuple(r["rect"].center): r["uid"] for r in room["object_regions"] if r["kind"]=="pile"}
            def select(start,end):
                left,right = sorted((start[0],end[0]))
                top,bottom = sorted((start[1],end[1]))
                return [p for p in art if left <= p[0] <= right and top <= p[1] <= bottom][:64],0
            view = dict(used=room["used"],tile_px=1,left=0,top=0,grid_x=0,grid_y=0)
            points = drag(term,sim,"gather",view=view,select=select)
            if points is None:
                return None
            return walk(sim,ctx.player_id,plan,actor,{art[p] for p in points},ApproachWalk(term,sim,paint))
    finally:
        nav.pop()

"""A clatter draws listeners toward a place. Hearing alone never identifies a thief."""
from worldseed.core.rng import hash_u64
from worldseed.core.coords import WorldPos


def disturb(sim,cmd):
    noise = getattr(cmd,"noise",0)
    if not noise:
        return
    minute = sim.clock.minute
    inside = sim.interiors.player_presence()
    risk = min(100,noise*(2 if inside else 1))
    if hash_u64(sim.seed,"clatter",minute,sim.turn,cmd.item_id)%100 >= risk:
        return
    sim._message("Clatter! The sound carries through the house." if inside else "Clatter! That was loud.")
    if inside:
        plan = sim.interiors.current_plan()
        for uid,actor in sim.interiors.actors_in_space(plan.uid):
            npc = sim.state.npcs.get(uid)
            if not npc or not npc.alive or npc.hp<=0:
                continue
            actor.action = "investigating noise"
            actor.target_x,actor.target_y = inside.x,inside.y
            sim.interiors._household_route(plan,actor,(inside.x,inside.y))
            note(npc,minute,inside.x,inside.y,plan.uid)
    else:
        p = sim.player_pos
        for npc in sim.npcs.indexed_npcs_in_rect(p.x-6,p.y-6,p.x+6,p.y+6,p.z):
            if (npc.alive and npc.hp>0 and npc.uid not in sim.state.interior_actors
                    and abs(npc.x-p.x)+abs(npc.y-p.y)<=6):
                note(npc,minute,p.x,p.y,"")


def note(npc,minute,x,y,space):
    npc.memories.append(dict(type="clatter",minute=minute,subject=space,x=x,y=y,salience=3,valence=-2))
    del npc.memories[:-40]


def investigate(sim,npc,minute,plan=None,actor=None):
    if not npc.memories:
        return False
    rec = npc.memories[-1]
    if (rec.get("type")!="clatter" or rec["minute"]+6<=minute
            or rec["subject"]!=(plan.uid if plan else "")):
        return False
    if plan:
        if actor.waypoints:
            sim.interiors._walk_inside(npc,plan,actor)
    else:
        from .party import advance
        advance(sim,npc,WorldPos(rec["x"],rec["y"],npc.z))
    return True

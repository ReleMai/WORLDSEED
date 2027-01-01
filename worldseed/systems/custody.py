"""Locked cells and local duty routes, using the same indoor actor and collision system."""
from .interior_state import InteriorActor
from . import watch_duty, watch_evidence
from .outlaws import active, company, _person
from .frontier_sites import OFFICES
from worldseed.entities.components import Position
from worldseed.core.coords import WorldPos


def _spot(plan,room):
    from .interiors import position_clear
    rect=room.rect
    # Stay in speaking range of a visitor on the other side of the bars.
    edge=rect.x+rect.w if rect.x<plan.width//2 else rect.x
    for distance in (550,850,1200,1750):
        x=edge+(-distance if rect.x<plan.width//2 else distance)
        for offset in (0,250,-250,500,-500):
            y=rect.y+rect.h//2+offset
            if rect.contains(x,y) and position_clear(plan,x,y):
                return x,y


def hold(sim,d,site,uid):
    if site not in d["sites"] or uid in d["captives"]:
        return False
    plan=sim.interiors.prepare_workplace(d["sites"][site])
    if not plan:
        return False
    full={c["room"] for c in d["captives"].values()}
    for room in plan.rooms:
        if not room.name.startswith("Cell ") or room.uid in full:
            continue
        point=_spot(plan,room)
        if point:
            if uid == "player" and site == "prison" and not watch_evidence.deposit(sim,d,plan):
                return False
            actor=InteriorActor(plan.uid,*point,action="captive",last_tick=sim.clock.minute)
            d["captives"][uid]={"site":site,"room":room.uid}
            sim.interiors._put_actor(uid,actor)
            if uid=="player":
                from .interiors import align_actor
                sim.entities.get(sim.player_id,Position).value=WorldPos(plan.exterior_x,plan.exterior_y,plan.exterior_z)
                align_actor(sim,plan,uid,actor)
                sim._visible_tile_set=set()
                sim._refresh_combat_candidates()
                sim.interiors.remember_player_sight(force=True)
            else:
                npc=sim.state.npcs[uid]
                npc.x,npc.y=plan.exterior_x,plan.exterior_y
                sim.interiors._refresh_npc_index(uid)
            return True
    return False


def seed(sim,d):
    if d.get("custody_seeded"):
        return
    d["custody_seeded"]=True
    from .bodyguard import begin_shift
    begin_shift(sim,d)
    for site,role,face in (("prison","poacher",2),("stockade","courier",1)):
        if site not in d["sites"] or not d["camp"]:
            continue
        npc=_person(sim,d,site,role,0,face,("patched_jerkin","hook_blade","","survival"),site=="prison")
        npc.equipment.pop("hand")
        npc.inventory.pop("core:hook_blade")
        # Captives can bargain with one personal effect, never a fabricated reward.
        npc.inventory["core:brass_glass" if role == "courier" else "core:stone_knife"] = 1
        if not hold(sim,d,site,npc.uid):
            d["roster"].remove(npc.uid)
            sim.state.npcs.pop(npc.uid)
            continue
        d[role]=npc.uid


def release(sim,d,uid):
    cell=d["captives"].pop(uid)
    if uid=="player":
        watch_evidence.return_effects(sim,d)
        d["sentence"]=0
        sim.interiors.player_presence().action="idle"
        return
    actor=sim.state.interior_actors.get(uid)
    if actor:
        actor.action="leaving"
        actor.waypoints.clear()
    npc=sim.state.npcs[uid]
    # Captured patrols return to their assignment. Only the original courier
    # can satisfy the courier contract.
    if uid in (d.get("courier"),d.get("poacher")):
        npc.home_id=npc.workplace_id=""
        npc.backstory["post"]=""
        d["rescued_"+cell["site"]]=True


def finish_sentence(sim, minute):
    player = sim.state.interior_actors.get("player")
    if not player:
        return
    plan = sim.state.interiors.get(player.space_id)
    if not plan or plan.function != "prison":
        return
    for d in active(sim):
        if (d["sites"].get("prison")==plan.building_id and d["sentence"]
                and minute>=d["sentence"] and "player" in d["captives"]):
            release(sim,d,"player")
            d["heat"]=0
            sim._message("Your sentence is served. The watch opens the cell.")
            break


def locked(sim,plan,old,actor):
    if plan.function not in ("prison","stockade"):
        return False
    d=next((row for row in active(sim) if row["sites"].get(plan.function)==plan.building_id),None)
    if not d:
        return False
    finish_sentence(sim, sim.clock.minute)
    room = watch_evidence.room_in(plan)
    if room and not d.get("evidence_open") and room.rect.contains(actor.x,actor.y) and not room.rect.contains(*old):
        return True
    for uid,c in d["captives"].items():
        if c["site"]!=plan.function:
            continue
        room=next((r.rect for r in plan.rooms if r.uid==c["room"]),None)
        if room and room.contains(*old)!=room.contains(actor.x,actor.y):
            return True
    return False


def outdoor(sim,npc,minute):
    from . import party
    from .frontier_patrol import outside
    post=npc.backstory.get("post")
    if post not in ("prison","stockade","mayoral_manor","command_post","armory","treasury"):
        return outside(sim,npc,minute)
    d=company(sim.state,npc)
    if not d or npc.uid in d["captives"]:
        return True
    from .bodyguard import sentry
    if sentry(sim,npc,d):
        return True
    if not npc.uid.startswith(("bandit:","office:")):
        return False
    x,y=d["doors"][post]
    target=WorldPos(x,y,0)
    if abs(npc.x-x)+abs(npc.y-y)>1:
        party.advance(sim,npc,target)
        return True
    # On shift the staff enter through the actual door with their workplace rights.
    if sim.property_security.blocks_actor(target,npc.uid):
        return True
    plan=sim.interiors.prepare_workplace(d["sites"][post])
    if plan:
        pos=sim.interiors._npc_entry_point(plan,plan.door_uid)
        if pos:
            sim.interiors._put_actor(npc.uid,InteriorActor(plan.uid,*pos,action="arriving",last_tick=minute))
            sim.interiors._refresh_npc_index(npc.uid)
    return True


def _pace(interiors, npc, actor, plan, minute, cell):
    """Stay on an unobstructed segment inside the cell, returning to the bars."""
    from .interiors import segment_clear, position_clear
    room = next((r for r in plan.rooms if r.uid == cell["room"]),None)
    if not room:
        return
    spot = _spot(plan,room)
    if not spot:
        return
    r=room.rect
    phase=watch_duty.phase(minute,1,int(room.name.endswith("B")))
    if minute%1440<360 or minute%1440>=1320:
        phase=2
    facing = -1 if r.x < plan.width//2 else 1
    target = (spot[0] + facing * min(r.w//2,phase*1150), spot[1])
    if (not r.contains(*target) or not position_clear(plan,*target)
            or not segment_clear(plan,(actor.x,actor.y),target)):
        target=spot
    if not segment_clear(plan,(actor.x,actor.y),target):
        return
    if (actor.target_x,actor.target_y)!=target:
        actor.target_x,actor.target_y=target
        actor.waypoints=[list(target)]
    if actor.waypoints:
        actor.action="walking"
        interiors._walk_inside(npc,plan,actor)
    else:
        actor.action="resting" if phase==2 else "captive"


def duty(interiors,npc,actor,plan,minute):
    d=company(interiors.state,npc)
    if not d:
        return False
    if npc.uid in d["captives"]:
        _pace(interiors,npc,actor,plan,minute,d["captives"][npc.uid])
        return True
    post=npc.backstory.get("post")
    if not post or post!=plan.function or post not in (*OFFICES,"stockade"):
        return False
    if npc.occupation=="guard":
        task="patrol"
        targets=[(plan.entry_x,plan.entry_y),(plan.width//2,plan.height//3),
                 (plan.width//2,plan.height//2)]
        point=targets[watch_duty.phase(minute,2,sum(map(ord,npc.uid))%3)]
        if "detail" in npc.backstory:
            from .bodyguard import station
            point=station(plan,npc.backstory["detail"])
    else:
        hour=minute//60%24
        task="sleep" if hour<6 or hour>=22 else "eat" if hour in (7,12,19) else "work"
        # Walk to the actual furnished desk or bunk before taking up duty.
        from .interior_furnishing import is_bed_piece
        fixture=next((f for f in plan.furniture if
                     (is_bed_piece(f.piece_id) if task=="sleep" else "table" in f.piece_id if task=="eat"
                      else f.piece_id=="core:frontier_"+post)),None)
        point=interiors.fixture_target(plan,fixture) or (plan.entry_x,plan.entry_y)
    if (actor.target_x,actor.target_y)!=point:
        actor.target_x,actor.target_y=point
        interiors._household_route(plan,actor,point)
    if actor.waypoints:
        actor.action="walking"
        interiors._walk_inside(npc,plan,actor)
    else:
        actor.action=task
        if task=="sleep":
            npc.rest=max(0,npc.rest-1)
        elif (task=="work" and npc.occupation=="mayor" and fixture is not None
              and (actor.x,actor.y)==point and point!=(plan.entry_x,plan.entry_y)):
            from .mayor_office import desk_duty
            desk_duty(interiors.sim,npc,actor,minute)
    return True

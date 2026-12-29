"""Prison warrants. One contract for each selected member of a living company."""
from worldseed.entities.components import Inventory
from . import assault_response, custody, outlaws, party
from .state import pos_key

PRICES={"chieftain":120,"outrider":95,"lookout":75,"raider":60}


def valid(d):
    rows=d.get("warrants",{})
    return (isinstance(rows,dict) and len(rows)<=4 and
            all(uid in d["roster"] and uid.startswith("bandit:") and isinstance(r,dict)
                and r.get("status") in ("open","bound","slain","paid","failed")
                and all(type(r.get(k)) is int for k in ("x","y"))
                for uid,r in rows.items()))


def near(sim,sid):
    p=getattr(sim.settlement_physicalization,"bounty_points",{}).get(sid)
    return (p and not sim.interiors.player_presence() and party._distance(p,sim.player_pos)<=2
            and pos_key(p.x,p.y,p.z) in sim.visible_tiles_set)


def notices(sim,d):
    seen=set()
    for uid in d["roster"]:
        npc=sim.state.npcs[uid]
        role=npc.occupation
        if role in seen or role not in PRICES or not uid.startswith("bandit:"):
            continue
        seen.add(role)
        status=d.get("warrants",{}).get(uid,{}).get("status","")
        if role=="chieftain" and d["jobs"].get("bounty")=="paid":
            continue
        if status in ("paid","failed") or not npc.alive and status!="slain":
            continue
        if uid not in d["captives"]:
            yield npc,status,PRICES[role]


def agree(d,npc):
    # Store a coarse last sighting. Opening the atlas never tracks a moving actor.
    d.setdefault("warrants",{}).setdefault(npc.uid,dict(status="open",x=npc.x//16*16+8,y=npc.y//16*16+8))


def accepted(sim,npc):
    d=outlaws.company(sim.state,npc)
    return bool(d and d.get("warrants",{}).get(npc.uid,{}).get("status")=="open")


def capture(sim,npc):
    if not accepted(sim,npc):
        return "There is no active warrant for this person."
    d=outlaws.company(sim.state,npc)
    d["warrants"][npc.uid]["status"]="bound"
    from .aftermath import _release
    _release(sim,npc)
    npc.tasks.clear()
    npc.goal="bound"
    sim._message("“Easy. I’ll walk.” Keep your prisoner close. Escort them to the prison board.")
    return 1


def escort(sim,npc,minute):
    if not npc.uid.startswith("bandit:"):
        return False
    d=outlaws.company(sim.state,npc)
    r=d and d.get("warrants",{}).get(npc.uid)
    if not r or r["status"]!="bound":
        return False
    npc.goal="bound"
    if party._distance(npc,sim.player_pos)>12:
        r["status"]="open"
        npc.goal="flee"
        sim._message("Your prisoner escaped. The warrant is still open.")
        return False
    if not sim.interiors.player_presence():
        party.advance(sim,npc,sim.player_pos)
    return True


def resolve(sim,sid,uid):
    d=sim.state.frontier.get(sid)
    if not d or not near(sim,sid):
        return "Stand beside the prison board to review a warrant."
    for npc,status,fee in notices(sim,d):
        if npc.uid!=uid:
            continue
        if not status:
            agree(d,npc)
            if uid==d.get("chief"):
                d["jobs"]["bounty"]="active"
            return f"Warrant accepted for {npc.name}. Search the marked area on your map."
        if status=="open":
            return "Knock them out and bind them, or return after killing them."
        town=sim.state.settlements[sid]
        if town.wealth<fee:
            return "The treasury cannot cover your reward yet."
        if status=="bound":
            if party._distance(npc,sim.player_pos)>4:
                return "Bring the prisoner closer to the board."
            if not custody.hold(sim,d,"prison",uid):
                return "No cell is free. Keep your prisoner close."
            npc.goal="captive"
            sim.state.combat_recovery.pop(uid,None)
        town.wealth-=fee
        sim.entities.get(sim.player_id,Inventory).add(outlaws.COIN,fee)
        d["warrants"][uid]["status"]="paid"
        if uid==d.get("chief"):
            d["jobs"]["bounty"]="paid"
        return f"“That is {npc.name}. The warrant is closed.” You receive {fee} copper."
    return "That notice is no longer active."


def circles(sim):
    for d in getattr(sim.state,"frontier",{}).values():
        for uid,r in d.get("warrants",{}).items():
            if r["status"]=="open":
                yield r["x"],r["y"],16,sim.state.npcs[uid].name


def journal(sim,add):
    for d in getattr(sim.state,"frontier",{}).values():
        for uid,r in d.get("warrants",{}).items():
            if r["status"]=="paid" or uid==d.get("chief") and d["jobs"].get("bounty")=="paid":
                continue
            npc=sim.state.npcs[uid]
            add("Quests","warrant:"+uid,"Wanted · "+npc.name,r["status"].title(),
                f"{npc.occupation.title()} · {d['name']} · {PRICES[npc.occupation]} copper",
                "Bind the unconscious target and escort them back, or kill them. Return to the prison board.")

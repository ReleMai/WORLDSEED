"""Finite contracts tied to one live company and its physical captives."""
from worldseed.entities.components import Inventory
from .outlaws import COIN, company
from .artifacts import available_inventory_quantity, transfer_inventory_metadata
from .progression import award

FEES={"rescue":90,"bounty":120,"ring":55,"clear":180}
TITLES={"rescue":"Bring the courier home","ring":"Recover the stores ring",
        "clear":"Break the road company","bounty":"Hunt the captain"}
RANKS=("Stranger","Runner","Reaver","Lieutenant","Underboss")
PROOFS=("","watch_horn","field_colors","civic_seal")


def defenders(state,d):
    for uid in d["roster"]:
        npc=state.npcs.get(uid)
        if (npc and npc.alive and uid.startswith("bandit:") and uid not in d["captives"]
                and npc.occupation not in ("poacher","gaoler","fence")):
            yield npc


def on_death(state,npc):
    """Free occupied slots even when patrol combat or untreated wounds cause a death."""
    d=company(state,npc)
    if not d or npc.uid not in d["roster"]:
        return
    if d["parley"]==npc.uid:
        d["parley"]=""
    d["captives"].pop(npc.uid,None)
    if npc.uid==d.get("courier") and d["jobs"].get("rescue")=="active" and not d.get("rescued_stockade"):
        d["jobs"]["rescue"]="failed"
    if npc.uid==d.get("chief") and d["jobs"].get("bounty")=="active":
        # A direct killing blow is confirmed separately by the player's combat action.
        d["jobs"]["bounty"]="failed"
    if npc.uid.startswith("bandit:") and not any(defenders(state,d)):
        d["cleared"]=True


def on_kill(sim,npc):
    d=company(sim.state,npc)
    if not d:
        return
    if npc.uid==d.get("chief") and d["jobs"].get("bounty") in ("active","failed"):
        d["jobs"]["bounty"]="active"
        d["slain"]=True
    if npc.uid.startswith("bandit:"):
        d["member"]=False
        d["rank"]=0
        sim.state.player_faction_reputation[d["faction"]]=-70
        d["truce"]=0
        if not any(defenders(sim.state,d)):
            d["cleared"]=True
            sim._message(f"The {d['name']} camp has fallen. Its civilians are free to leave.")
    elif npc.uid not in d["captives"]:
        d["heat"]=min(100,d["heat"]+55)


def conditions(sim,d):
    inv=sim.entities.get(sim.player_id,Inventory)
    return {"rescue":d.get("rescued_stockade",False),
            "ring":available_inventory_quantity(sim.state,inv,"core:stores_ring")>0,
            "bounty":d.get("slain",False),"clear":not any(defenders(sim.state,d))}


def title(state,d,key):
    if key=="bounty":
        return "Hunt "+state.npcs[d["chief"]].name
    return TITLES[key]


def offers(sim,d):
    ready=conditions(sim,d)
    for key,fee in FEES.items():
        state=d["jobs"].get(key)
        if not state:
            if key=="rescue" and d.get("courier") not in d["captives"]:continue
            if key=="bounty" and not sim.state.npcs[d["chief"]].alive:continue
            if key=="clear" and ready[key]:continue
            if key=="ring" and not d["loot"].get("core:stores_ring") and not ready[key]:continue
        if state in ("paid","failed"):continue
        action="Report" if state and ready[key] else "Review" if state else "Accept"
        yield "job:"+key,f"{action} · {title(sim.state,d,key)} · {fee}c"


def resolve(sim,d,key):
    if key not in FEES or d["jobs"].get(key) in ("paid","failed"):
        return "That contract is closed."
    town=sim.state.settlements[d["town"]]
    x,y=d["camp"]
    if not d["jobs"].get(key):
        d["jobs"][key]="active"
        return f"The {d['name']} camp is at {x}, {y}. Report to the watch or the mayor."
    if not conditions(sim,d)[key]:
        return f"Still open at {x}, {y}. See your quest journal."
    fee=FEES[key]
    if town.wealth<fee:
        return "The town vault is short. The watch still owes you."
    inv=sim.entities.get(sim.player_id,Inventory)
    if key=="ring":
        item="core:stores_ring"
        if not inv.remove(item,1):
            return "Bring the ring."
        town.stocks[item]=town.stocks.get(item,0)+1
        transfer_inventory_metadata(sim.state,sim.registry,{item:1},"player",town.uid,sim.clock.minute,"Returned property")
    d["jobs"][key]="paid"
    town.wealth-=fee
    inv.add(COIN,fee)
    d["heat"]=max(0,d["heat"]-12)
    reputation=sim.state.player_faction_reputation
    reputation[town.faction_id]=min(100,reputation.get(town.faction_id,0)+5)
    award(sim,65)
    return f"The town pays {fee} copper. Your standing rises by 5."


def journal(sim,add):
    for sid,d in getattr(sim.state,"frontier",{}).items():
        if d["member"]:
            need=PROOFS[d["rank"]].replace("_"," ") if d["rank"]<4 else ""
            add("Journey","company:"+sid,d["name"],RANKS[d["rank"]],
                f"Notoriety {d['heat']} · Standing {sim.state.player_faction_reputation.get(d['faction'],0)}",
                f"Take a {need} to the captain for promotion." if need else "You are the captain’s second.")
        for key,status in d["jobs"].items():
            x,y=d["camp"]
            summary={"rescue":"Buy the courier’s release or recover the stockade key.",
                     "bounty":"Kill the named captain after accepting the warrant.",
                     "ring":"Search the treasure chest or bargain with the fence.",
                     "clear":"Defeat the captain and the armed patrols. Spare the prisoners and staff."}[key]
            next_step = {"paid":"The town paid the agreed reward.",
                         "failed":"The target died before you could fulfill the contract."}.get(
                             status,f"Report to the watch or mayor for {FEES[key]} copper.")
            add("Quests","outlaw:"+sid+key,title(sim.state,d,key),status.title(),
                f"{d['name']} · {x}, {y}",summary,next_step)

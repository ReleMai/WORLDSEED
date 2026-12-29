"""Context choices and command-side authority for the road companies."""
from worldseed.entities.components import Inventory
from . import custody, frontier_contracts as contracts, assault_response
from .artifacts import available_inventory_quantity, transfer_inventory_metadata
from .outlaws import COIN, active, company
from .progression import award


def nearby(sim,uid,challenge=False):
    n=sim.state.npcs.get(uid)
    if not n or not n.alive or n.hp<=0:
        return None
    if challenge:
        from .encounter import visible
        return n if visible(sim,n) and abs(n.x-sim.player_pos.x)+abs(n.y-sim.player_pos.y)<=4 else None
    from .conversation import speaker
    return speaker(sim,uid)


def choices(sim,n):
    d=company(sim.state,n)
    if not d or n.uid not in d["roster"]:
        return []
    state=sim.state
    rep=state.player_faction_reputation.get(d["faction"],0)
    role=n.occupation
    bandit=n.uid.startswith("bandit:")
    rows=[]
    if n.uid in d["captives"]:
        return [("unlock","Use the cell key"),("ransom","Pay the keeper · 35c")]
    if role in ("mayor","guard","general","scout") and d["camp"]:
        rows.extend(contracts.offers(sim,d))
    if role in ("warden","gaoler"):
        if n.inventory.get("core:cell_key"):
            rows.append(("lift","Slip the key off their belt"))
        if d.get("poacher" if role=="warden" else "courier") in d["captives"]:
            rows.append(("release","Negotiate a release · 35c"))
    if bandit:
        if not d["member"] and not d["cleared"]:
            rows.append(("pledge","Offer 15 copper for safe passage and goodwill"))
            if rep>=8:
                rows.append(("join","Swear in as a runner"))
        if role=="chieftain" and d["member"] and d["rank"]<4:
            proof=contracts.PROOFS[d["rank"]]
            rows.append(("rank","Offer "+proof.replace("_"," ")+" for promotion"))
        if rep>=8 and role in ("fence","chieftain","gaoler"):
            if d.get("courier") in d["captives"]:
                rows.append(("release","Buy the courier’s freedom · 35c"))
            for i,v in sorted(d["loot"].items()):
                if v>0 and i in sim.registry.items:
                    rows.append(("buy:"+i,f"Buy {sim.registry.items[i].name} · {price(sim,i)}c"))
    return rows


def price(sim,i):
    return max(5,sim.registry.items[i].base_value)


def challenge(sim,d):
    n=nearby(sim,d["parley"],True)
    if not n:
        return []
    if n.uid.startswith("bandit:"):
        return [("pledge","Pay the road toll · 15c"),("refuse","Draw your weapon"),("withdraw","Back away")]
    return [("explain","Give your name and answer questions"),("submit","Submit to arrest"),
            ("refuse","Resist the watch"),("withdraw","Leave before they close in")]


def fixture_options(sim,plan,f):
    if f is None or not f.uid.startswith("frontier:") or not sim.interiors.furniture_in_reach(f.uid):
        return []
    site=plan.function
    d=next((d for d in active(sim) if d["sites"].get(site)==plan.building_id),None)
    if not d:
        return []
    if site=="treasury":
        coins=sim.state.settlements[d["town"]].wealth
        return [("vault",f"Steal the reserve · {coins}c")] if coins>0 else []
    if site not in ("armory","loot_tent"):
        return []
    goods=d["stores" if site=="armory" else "loot"]
    verb="Take" if site=="loot_tent" and (d["member"] or d["cleared"]) else "Steal"
    return [("take:"+i,f"{verb} {sim.registry.items[i].name} · {v} stored")
            for i,v in sorted(goods.items()) if v and i in sim.registry.items]


def move_item(sim,d,item,site):
    goods=d["stores" if site=="armory" else "loot"]
    inv=sim.entities.get(sim.player_id,Inventory)
    goods[item]-=1
    if not goods[item]:
        del goods[item]
    inv.add(item,1)
    transfer_inventory_metadata(sim.state,sim.registry,{item:1},d["sites"][site],"player",sim.clock.minute,"From stores")


def steal(state,d,site):
    if site=="loot_tent":
        if not (d["member"] or d["cleared"]):
            state.player_faction_reputation[d["faction"]]=-40
            d["truce"]=0
    else:
        d["heat"]=min(100,d["heat"]+45)
        fid=state.settlements[d["town"]].faction_id
        state.player_faction_reputation[fid]=max(-100,state.player_faction_reputation.get(fid,0)-20)


def fixture(sim,uid,action):
    plan=sim.interiors.current_plan()
    f=plan and next((f for f in plan.furniture if f.uid==uid),None)
    if not f or action not in dict(fixture_options(sim,plan,f)):
        return "You cannot reach those goods."
    d=next(r for r in active(sim) if r["sites"].get(plan.function)==plan.building_id)
    steal(sim.state,d,plan.function)
    if action=="vault":
        town=sim.state.settlements[d["town"]]
        value=town.wealth
        town.wealth=0
        sim.entities.get(sim.player_id,Inventory).add(COIN,value)
        return f"You empty the vault of {value} copper. Town payments now depend on new income."
    item=action[5:]
    move_item(sim,d,item,plan.function)
    return f"You take the {sim.registry.items[item].name}."


def _challenge(sim,d,n,action):
    if action=="submit":
        if not custody.hold(sim,d,"prison","player"):
            return "No cell is available. The watch orders you to leave."
        d["sentence"]=sim.clock.minute+120
        assault_response.disengage(sim.state)
        return "The watch escorts you to a cell. Serve two hours by waiting, or post bail."
    if action=="refuse":
        sim.state.tactical_foe=n.uid
        d["truce"]=0
        if n.uid.startswith("bandit:"):
            d["warned"]=n.uid
            sim.state.player_faction_reputation[d["faction"]]=-30
        else:
            d["heat"]=max(70,d["heat"])
        return "Weapons come out."
    if action=="withdraw":
        d["truce"]=sim.clock.minute+15
        return "They give you a few minutes to get away."
    if d["heat"]>=40:
        return _challenge(sim,d,n,"submit")
    d["truce"]=sim.clock.minute+180
    d["heat"]=max(0,d["heat"]-6)
    return "The guard checks your story and waves you through for now."


def resolve(sim,uid,action):
    if uid.startswith("frontier:"):
        return fixture(sim,uid,action)
    inv=sim.entities.get(sim.player_id,Inventory)
    state=sim.state
    if uid=="player":
        d=next((r for r in active(sim) if uid in r["captives"]),None)
        if not d or action!="bail" or not inv.remove(COIN,40):
            return "Bail requires 40 copper."
        state.settlements[d["town"]].wealth+=40
        custody.release(sim,d,uid)
        d["heat"]=0
        return "Bail paid. The cell is open."
    n=state.npcs.get(uid)
    d=company(state,n)
    if not d or not any(r is d for r in active(sim)):
        return "They have moved away."
    if d["parley"]==uid and action in dict(challenge(sim,d)):
        if action!="pledge":
            d["parley"]=""
            return _challenge(sim,d,n,action)
    elif not nearby(sim,uid) or action not in dict(choices(sim,n)):
        return "Those terms are no longer available."
    if action.startswith("job:"):
        return contracts.resolve(sim,d,action[4:])
    if action=="lift":
        if not state.player_stealth_mode:
            return "Conceal yourself first."
        n.inventory.pop("core:cell_key")
        inv.add("core:cell_key",1)
        site=n.backstory["post"]
        d.setdefault("keys",[]).append(site)
        steal(state,d,"loot_tent" if site=="stockade" else "prison")
        return "You take the key to this keeper’s cells."
    if action in ("ransom","release","unlock"):
        prisoner=uid if action!="release" else d["poacher" if n.occupation=="warden" else "courier"]
        site=d["captives"][prisoner]["site"]
        if action=="unlock":
            if site not in d.get("keys",()) or not inv.count("core:cell_key"):
                return "This lock needs the local keeper’s key."
        else:
            if not inv.remove(COIN,35):
                return "You need 35 copper."
            if site=="prison":
                state.settlements[d["town"]].wealth+=35
            else:
                state.factions[d["faction"]].treasury+=35
        custody.release(sim,d,prisoner)
        if site=="prison":
            state.player_faction_reputation[d["faction"]]=min(100,state.player_faction_reputation.get(d["faction"],0)+15)
        award(sim,15)
        return "The lock opens. The prisoner goes free."
    if action=="pledge" or action.startswith("buy:"):
        cost=15 if action=="pledge" else price(sim,action[4:])
        if not inv.remove(COIN,cost):
            return f"You need {cost} copper."
        n.wealth+=cost
        if action=="pledge":
            d["parley"]=""
            d["truce"]=sim.clock.minute+720
            state.player_faction_reputation[d["faction"]]=min(100,state.player_faction_reputation.get(d["faction"],0)+8)
            return "You have safe passage. The company will trade with you."
        move_item(sim,d,action[4:],"loot_tent")
        return "The goods are yours."
    if action in ("join","rank"):
        if action=="rank":
            item="core:"+contracts.PROOFS[d["rank"]]
            if not available_inventory_quantity(state,inv,item) or not inv.remove(item,1):
                return "Bring the insignia in your pack."
            n.inventory[item]=n.inventory.get(item,0)+1
            transfer_inventory_metadata(state,sim.registry,{item:1},"player",uid,sim.clock.minute,"Proof of service")
        d["member"]=True
        d["heat"]=min(100,d["heat"]+25)
        d["rank"]+=1
        town=state.settlements[d["town"]]
        state.player_faction_reputation[town.faction_id]=max(-100,state.player_faction_reputation.get(town.faction_id,0)-25)
        state.player_faction_reputation[d["faction"]]=min(100,state.player_faction_reputation.get(d["faction"],0)+12)
        award(sim,25)
        return f"You now serve as {contracts.RANKS[d['rank']]} of the {d['name']}."
    return "No agreement."

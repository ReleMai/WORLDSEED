"""Context choices and command-side authority for the road companies."""
from worldseed.entities.components import Inventory
from . import custody, frontier_contracts as contracts, assault_response
from .artifacts import available_inventory_quantity, transfer_inventory_metadata
from . import cell_doors, fence_trade, prisoner_promises, road_talk, stolen_goods, justice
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
    from .language import barrier
    rows=[]
    if n.occupation in justice.WATCH and n.settlement_id in sim.state.settlements:
        debt = justice.debt(sim, n)
        if debt:
            rows.append(("pay", f"Settle my warrant · {debt}c"))
    d=company(sim.state,n)
    if (d and n.occupation in justice.WATCH and n.uid in sim.state.introduced_npcs
            and not barrier(sim.state,n) and d.get("poacher") in d["captives"]):
        rel=n.relationships.get("player",{})
        if rel.get("trust",0)>=5 or rel.get("affection",0)>=8:
            rows.append(("cell_record","Why is the poacher still here?"))
    if not d or n.uid not in d["roster"]:
        return rows
    state=sim.state
    rep=state.player_faction_reputation.get(d["faction"],0)
    role=n.occupation
    bandit=n.uid.startswith("bandit:")
    understands = not barrier(state,n)
    if understands:
        rows.extend(road_talk.topics(n,d))
    if n.uid in d["captives"]:
        return rows + (prisoner_promises.offers(sim,d,n) if understands else []) + [
            ("unlock","Use the cell key"), ("ransom","Pay the keeper · 35c")]
    if understands and role in ("mayor","guard","general","scout") and d["camp"]:
        rows.extend(contracts.offers(sim,d))
    if role in ("warden","gaoler"):
        if n.inventory.get("core:cell_key"):
            from .prison_watch import lift_test
            _, chance = lift_test(sim,n)
            rows.append(("lift",f"Slip the key off their belt · {chance}% success"))
        if d.get("poacher" if role=="warden" else "courier") in d["captives"]:
            rows.append(("release","Negotiate a release · 35c"))
    if bandit:
        if not d["member"] and not d["cleared"]:
            rows.append(("pledge","Offer 15 copper for safe passage and goodwill"))
            if rep>=8 and understands:
                rows.append(("join","Swear in as a runner"))
        if role=="chieftain" and understands and d["member"] and d["rank"]<4:
            proof=contracts.PROOFS[d["rank"]]
            rows.append(("rank","Offer "+proof.replace("_"," ")+" for promotion"))
        if role == "fence" and not barrier(state,n,"trade") and (d["member"] or rep >= 8):
            rows.extend(fence_trade.requests(sim, d))
            rows.extend(fence_trade.offers(sim, d, n))
        if rep>=8 and role in ("chieftain","gaoler") and not barrier(state,n,"trade"):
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


def move_item(sim,d,item,site,*,received=None):
    goods=d["stores" if site=="armory" else "loot"]
    inv=sim.entities.get(sim.player_id,Inventory)
    goods[item]-=1
    if not goods[item]:
        del goods[item]
    inv.add(item,1)
    origin = d["sites"].get(site,d["sites"].get("captain_pavilion"))
    moved = stolen_goods.relocate(sim.state,{item:1},origin,"player")
    transfer_inventory_metadata(sim.state,sim.registry,{item:1},origin,"player",sim.clock.minute,"From stores",received=received)
    return moved


def fixture(sim,uid,action,*,received=None):
    plan=sim.interiors.current_plan()
    f=plan and next((f for f in plan.furniture if f.uid==uid),None)
    if not f or action not in dict(fixture_options(sim,plan,f)):
        return "You cannot reach those goods."
    d=next(r for r in active(sim) if r["sites"].get(plan.function)==plan.building_id)
    from .pack_load import refusal
    if action=="vault":
        town=sim.state.settlements[d["town"]]
        value=town.wealth
        if reason := refusal(sim,{COIN:value}):
            return reason
        town.wealth=0
        sim.entities.get(sim.player_id,Inventory).add(COIN,value)
        if received:
            received(COIN,value)
        stolen_goods.record(sim, COIN, value, owner=town.uid, settlement=town.uid,
                            source="treasury", origin=plan.building_id)
        return f"You empty the vault of {value} copper. Town payments now depend on new income."
    item=action[5:]
    if reason := refusal(sim,{item:1}):
        return reason
    label = sim.registry.items[item].name
    if plan.function == "loot_tent":
        # Purchases draw on this stock too. Only a physical chest search qualifies.
        from .recovered_gear import bind_recovered
        label = bind_recovered(sim, "chest", plan.building_id, item, 1, d["loot"][item])
    moved = move_item(sim,d,item,plan.function,received=received)
    if plan.function != "loot_tent" or not (d["member"] or d["cleared"]):
        owner = d["chief"] if plan.function == "loot_tent" else d["town"]
        stolen_goods.record(sim, item, 1 - moved, owner=owner, settlement=d["town"],
                            source=plan.function, origin=plan.building_id)
    return f"You take the {label}."


def _challenge(sim,d,n,action):
    if action=="submit":
        if not custody.hold(sim,d,"prison","player"):
            return "No cell is available. The watch orders you to leave."
        justice.clear(sim,d["town"])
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
        if not n.uid.startswith("bandit:"):
            from . import justice
            minute=sim.clock.minute
            row=sim.state.watch.setdefault(n.settlement_id,{})
            row.update(search=minute+24,chase=minute+24,x=sim.player_pos.x,y=sim.player_pos.y)
            justice.intervene(sim,n,row,minute,engage=False)
            d["truce"]=minute+3
            return "The watch sounds the alarm and gives chase."
        d["truce"]=sim.clock.minute+15
        return "They give you a few minutes to get away."
    if d["heat"]>=40:
        return _challenge(sim,d,n,"submit")
    d["truce"]=sim.clock.minute+180
    d["heat"]=max(0,d["heat"]-6)
    return "The guard checks your story and waves you through for now."


def resolve(sim,uid,action,*,received=None):
    if not isinstance(uid,str) or not isinstance(action,str):
        return "Invalid terms."
    if uid.startswith("road:"):
        from .highway import act
        return act(sim,uid[5:],action)
    if uid.startswith("board:"):
        from .bounty_board import resolve as warrant
        return warrant(sim,uid[6:],action)
    if uid.startswith("watch:"):
        from .justice import decision
        return decision(sim,uid[6:],action)
    if uid.startswith("gate:"):
        return cell_doors.resolve(sim,uid[5:],action)
    if uid.startswith("frontier:"):
        return fixture(sim,uid,action,received=received)
    inv=sim.entities.get(sim.player_id,Inventory)
    state=sim.state
    if uid=="player":
        d=next((r for r in active(sim) if uid in r["captives"]),None)
        if not d or action!="bail":
            return "No bail is due."
        return cell_doors.free(sim,d,uid,action)
    if action=="pay":
        target = nearby(sim,uid)
        if target and target.settlement_id in state.settlements:
            return justice.pay(sim,target)
        return "The watch officer has left."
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
    if action=="cell_record":
        captive=state.npcs.get(d.get("poacher"))
        name=captive.name if captive and captive.uid in state.introduced_npcs else "The poacher"
        return (f"{name} is being held for ransom, not serving a timed sentence. "
                "Speak to the warden about the 35 copper release fee.")
    if action in ("story","camp"):
        from .place_knowledge import remember
        reply = road_talk.answer(n,d,action)
        if action=="camp":
            d["camp_known"]=True
        remember(state,n,action,dict(road_talk.topics(n,d))[action],reply,sim.clock.minute)
        return reply
    if action.startswith("promise"):
        return prisoner_promises.agree(sim,d,n,action)
    if action.startswith("request:"):
        return fence_trade.contract(sim,d,n,action[8:])
    if n.occupation == "fence" and action.startswith(("buy:", "sell:", "stock:")):
        return fence_trade.exchange(sim,d,n,action)
    if action.startswith("job:"):
        return contracts.resolve(sim,d,action[4:])
    if action=="lift":
        if not state.player_stealth_mode:
            return "Conceal yourself first."
        from .prison_watch import lifted
        from .pack_load import refusal
        if reason := refusal(sim,{"core:cell_key":1}):
            return reason
        if not lifted(sim,n,d):
            return "The keeper catches your wrist. The key stays on their belt."
        n.inventory["core:cell_key"] -= 1
        if not n.inventory["core:cell_key"]:
            del n.inventory["core:cell_key"]
        inv.add("core:cell_key",1)
        site=n.backstory["post"]
        d.setdefault("keys",[]).append(site)
        stolen_goods.record(sim,"core:cell_key",1,owner=n.uid,settlement=d["town"],
                            source="pickpocket",origin=site)
        return "You take the key to this keeper’s cells."
    if action in ("ransom","release","unlock"):
        prisoner=uid if action!="release" else d["poacher" if n.occupation=="warden" else "courier"]
        return cell_doors.free(sim,d,prisoner,action)
    if action=="pledge" or action.startswith("buy:"):
        cost=15 if action=="pledge" else price(sim,action[4:])
        from .pack_load import trade_refusal
        if action!="pledge" and (reason := trade_refusal(sim, action[4:], 1, cost)):
            return reason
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

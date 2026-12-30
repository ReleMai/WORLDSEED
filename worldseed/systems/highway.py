"""Violent encounters with an admitted wagon train. Crew are promoted only on contact."""
from collections import Counter
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from . import assault_response, justice, stolen_goods
from .state import NPCState
from .caravan_trade import visible_caravans
from .artifacts import transfer_inventory_metadata

COIN = "core:copper_coin"


def crew(view):
    positions = {i:(x,y) for i,x,y in view.crew_spots}
    positions[0] = view.leader_spot or (view.x,view.y)
    cells = ((view.x,view.y),*view.trail)
    yield "leader",view.leader,"merchant",positions[0]
    for i in range(view.porters+view.guards):
        slot = 1 + 3*view.wagons + i
        if slot >= len(cells):
            break
        role = "porter" if i<view.porters else "guard"
        n = i+1 if role=="porter" else i+1-view.porters
        yield f"{role}{n}",f"{role.title()} {n}",role,positions.get(slot,cells[slot])


def _resist(sim,c,view,target):
    from .npc_equipment import road_gear
    from .road_crew import captain, passenger, variant
    state = sim.state
    town = state.settlements[c.home_uid]
    members = tuple(crew(view))
    if target not in {row[0] for row in members}:
        return "That member has moved out of sight."
    # End the charter exactly once. Its purse and load go to the captain.
    # People off the visible trace remain aggregate workers back at the origin.
    people = {}
    for key,name,role,(x,y) in members:
        ident,sex,age = passenger(c.uid,key)
        if key=="leader":
            name = name or c.uid
            sex,age = captain(name,variant(name,"leader",0))
        kit = road_gear(role)
        rank = 5 if role=="guard" else 2
        npc = NPCState(ident,name,age,role,["bold"],x,y,0,town.uid,town.faction_id,
                       sex=sex,portrait_version=2,
                       wealth=0,skills={"melee":rank},culture_id=town.culture_id,
                       equipment=kit,inventory=dict(Counter(kit.values())),outfitted=2)
        people[key] = npc
    leader = people["leader"]
    from .caravan_orders import broken
    broken(sim.economy, c, sim.clock.minute)
    leader.wealth = c.wealth
    for iid,n in c.goods.items():
        leader.inventory[iid] = leader.inventory.get(iid,0)+n
    for npc in people.values():
        state.npcs[npc.uid] = npc
        sim.npcs._index_npc(npc)
    transfer_inventory_metadata(state,sim.registry,c.goods,c.uid,leader.uid,sim.clock.minute,"Broken charter")
    stolen_goods.relocate(state,c.goods,c.uid,leader.uid)
    c.wealth = c.cargo_value = 0
    c.goods = {}
    c.status = "lost"
    sim.economy.freight.by_road[sim.state.trade_routes[c.route_id].physical_route_id].discard(c.uid)
    chosen = people[target]
    state.tactical_foe = chosen.uid
    state.tactical_support = [n.uid for n in people.values() if n is not chosen and
                              n.occupation=="guard"][:assault_response.MAX_SUPPORT]
    justice._charge(sim,town.uid,"robbery",60,chosen.uid)
    assault_response.report(sim,chosen,"assault")
    return f"The caravan breaks ranks. You face {chosen.name}. The leader carries the cargo."


def act(sim,uid,action):
    view = next((v for v in visible_caravans(sim) if v.uid==uid and v.near),None)
    c = sim.state.caravans.get(uid)
    if not view or not c or c.status!="traveling" or c.home_uid not in sim.state.settlements:
        return "The caravan is out of reach."
    if sim.combat_active():
        return "Finish your confrontation first."
    if action.startswith("attack:"):
        return _resist(sim,c,view,action[7:])
    demand = action=="demand"
    if demand:
        iid,qty = COIN,c.wealth
        if not qty:
            return "The captain shows you an empty purse."
        if c.guards and not sim.state.player_readied_weapon:
            return _resist(sim,c,view,"leader")
    elif action.startswith("steal:"):
        iid,qty = action[6:],1
        if c.goods.get(iid,0)<1 or iid not in sim.registry.items:
            return "That stack has already moved."
        chance = 40+35*bool(sim.state.player_stealth_mode)+3*sim.player_skill("stealth")-8*c.guards
        if hash_u64(sim.seed,"wagon-lift",uid,sim.turn,sim.clock.minute,iid)%100>=min(chance,95):
            return _resist(sim,c,view,"leader")
    else:
        return "Choose a member, the purse or a cargo stack."
    if demand:
        c.wealth = 0
        justice._charge(sim,c.home_uid,"robbery",45,c.uid)
    else:
        c.goods[iid] -= 1
        if not c.goods[iid]:
            del c.goods[iid]
        town = sim.state.settlements[c.home_uid if c.returning else c.market_uid]
        c.cargo_value = sum(n*sim.economy._import_price(town,item) for item,n in c.goods.items())
        transfer_inventory_metadata(sim.state,sim.registry,{iid:1},uid,"player",sim.clock.minute,"Wagon theft")
    sim.entities.get(sim.player_id,Inventory).add(iid,qty)
    stolen_goods.record(sim,iid,qty,owner=uid,settlement=c.home_uid,source="caravan",origin=uid,
                        witness_uids=() if demand else None)
    sim.turn += 1
    sim._advance_time(1)
    sim._post_action(allow_hostile_attacks=False)
    return (f"The captain understands your threat and hands over {qty} copper." if demand
            else f"You slip one {sim.registry.items[iid].name} out of the wagon.")

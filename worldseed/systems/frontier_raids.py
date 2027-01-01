"""A local raid takes a real unit. Only returning carriers can stock the camp."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from . import caravan_routes, npc_trauma, party
from .caravan_freight import RAW, SUPPLIES, TOOLS
from .artifacts import transfer_inventory_metadata
from .hex_path import distance
from .state import pos_key

COOLDOWN = 480


def _goods(sim,stock,freight=False):
    # A pack of imported tools is ordinary freight. Town arsenals, reserved
    # tills and unique documents are never eligible for this transfer.
    return sorted(iid for iid,count in stock.items() if count>0 and iid in sim.registry.items
                  and (freight and (iid in RAW or iid in SUPPLIES or iid in TOOLS)
                       or iid in sim.economy.foods or iid in
                       ("core:wood","core:stone","core:iron_ingot","core:leather","core:cloth")))


def _carry(sim,iid,source,stock,owner,bag,minute):
    if stock.get(iid,0)<=0:
        return False
    stock[iid] -= 1
    if not stock[iid]:
        del stock[iid]
    bag[iid] = bag.get(iid,0)+1
    transfer_inventory_metadata(sim.state,sim.registry,{iid:1},source,owner,minute,"Road raid")
    return True


def _return(sim,npc,d,minute,iid):
    # A dead, robbed or released carrier cannot create a duplicate at the tent.
    if npc.inventory.get(iid,0)<=0:
        npc.backstory.pop("plunder",None)
        return
    site = d["sites"].get("loot_tent")
    if not site:
        return
    tent = sim.settlement_physicalization.structure_by_id(site)
    if not tent or tent.destroyed:
        return
    door = WorldPos(*d["doors"]["loot_tent"])
    # If another person occupies the doorstep, the storekeeper can take
    # delivery personally. Never credit a tent merely because it exists.
    for keeper in sim.npcs.nearby_npcs(door,1):
        if (keeper.occupation=="fence" and keeper.uid in d["roster"]
                and keeper.uid not in d["captives"] and party._ready(sim.state,keeper,minute)
                and not party.reserved(sim.state,keeper.uid,minute)):
            door = WorldPos(keeper.x,keeper.y)
            break
    if distance(npc,door)>1:
        return door
    from .stolen_goods import relocate
    if _carry(sim,iid,npc.uid,npc.inventory,site,d["loot"],minute):
        relocate(sim.state, {iid: 1}, npc.uid, site)
    npc.backstory.pop("plunder",None)
    return door


def _attack(sim,npc,d,minute,town,train,point=None,can_see=None):
    source,stock = (train.uid,train.goods) if train else (town.uid,town.stocks)
    goods = _goods(sim,stock,train is not None)
    if not goods:
        return
    d["raided"] = minute
    roll = hash_u64(sim.seed,"frontier-raid",source,npc.uid,minute)
    watch = min(4,train.guards) if train else 0
    support = 0
    if train:
        caravan_routes.halt(train,minute,5)
        if watch:
            for other in sim.npcs.nearby_npcs(point,4):
                if (other.uid!=npc.uid and other.uid in d["roster"] and other.hp>=18
                        and other.occupation in ("raider","outrider")
                        and other.uid not in d["captives"] and not other.backstory.get("plunder")
                        and party._ready(sim.state,other,minute)
                        and not party.reserved(sim.state,other.uid,minute)
                        and can_see(sim,other,point)):
                    support += 1
    if watch and roll%100<max(8,watch*22-support*12):
        npc_trauma.injure(sim.npcs,npc,minute,"left_arm","blunt",3+watch)
        if pos_key(npc.x,npc.y,0) in sim.visible_tiles_set:
            sim._message("The wagon escort fights off a raider.")
        return
    iid = goods[(roll//100)%len(goods)]
    from .stolen_goods import mark
    if not _carry(sim,iid,source,stock,npc.uid,npc.inventory,minute):
        return
    mark(sim.state, iid, 1, owner=source, settlement=town.uid, faction=town.faction_id,
         source="raid", minute=minute, holder=npc.uid)
    npc.backstory["plunder"] = iid
    # The bounded market ledger records the loss without scheduling a sale.
    sim.economy.record_transaction(town.uid,"raid",npc.uid,source,minute=minute,
                                   copper_value=0,requested={iid:1})
    if train:
        target = sim.state.settlements.get(train.home_uid if train.returning else train.market_uid)
        target = target or sim.state.settlements.get(train.destination,town)
        train.cargo_value = sum(q*sim.economy._import_price(target,k) for k,q in stock.items())
    label = "a wagon" if train else "the market"
    note = f"A raider stole {sim.registry.items[iid].name} from {label}."
    sim.economy.history.record("raid",note,minute,town.region_x,town.region_y,
                               [town.uid,npc.uid,source],salience=16)
    if pos_key(npc.x,npc.y,0) in sim.visible_tiles_set:
        sim._message(note)


def duty(sim,npc,d,minute):
    """One extra sentry scouts the road after dark between handovers."""
    bunk = npc.backstory.get("bunk","")
    if bunk not in ("0","1","2","3","4","5"):
        return None,"patrol"
    slot = int(bunk)
    shift = (slot//2+1-minute//480)%3
    physical = sim.settlement_physicalization
    # One of the two camp sentries joins the road watch in darkness.
    # Sleeping raiders, truce, injury and the camp roster remain authoritative.
    night = minute%1440 < 360 or minute%1440 >= 1140
    from . import watch_duty
    if shift==0 or (night and shift==1 and slot%2 and watch_duty.phase(minute,3)!=0):
        trail = physical.ambush_paths.get(d["town"],())
        if trail:
            position = len(trail)-1 if shift==1 else min(3*(slot%2),len(trail)-1)
            return WorldPos(*trail[position]),"ambush"
    if shift==2:
        tents = physical.camp_tents.get(d["town"],())
        if slot<len(tents):
            return tents[slot],"sleep"
    return None,"patrol"


def _intercept(sim,npc,d,town,minute,can_see):
    # Keep the leader and every wagon targetable even if a fast train moves
    # several road cells between ticks. A distant escort carries no freight.
    for train,trace,i,step,blocked in caravan_routes.projected_trains(sim,minute):
        if blocked or not _goods(sim,train.goods,True):
            continue
        candidates = []
        for offset in range(1+train.wagons*3):
            j = i-step*offset
            if not 0<=j<len(trace.cells):
                break
            point = WorldPos(*trace.cells[j])
            gap = distance(npc,point)
            if gap<=10:
                candidates.append((gap,offset,point))
        for gap,_,point in sorted(candidates):
            if can_see(sim,npc,point):
                if gap<=1:
                    _attack(sim,npc,d,minute,town,train,point,can_see)
                return point


def objective(sim,npc,d,minute,can_see):
    """Return a real doorstep/road waypoint; resolve only at contact distance."""
    if iid:=npc.backstory.get("plunder"):
        return _return(sim,npc,d,minute,iid)
    town = sim.state.settlements.get(d["town"])
    if not town:
        return
    elapsed = minute-d["raided"] if d["raided"]>=0 else COOLDOWN
    if sim.state.caravans and elapsed>=60:
        if point:=_intercept(sim,npc,d,town,minute,can_see):
            return point
    if npc.backstory.get("bunk") or elapsed<COOLDOWN:
        return
    # Alternating watch gives the other rider time to guard the camp. Market
    # stock is only reachable at the actual, materialized market.
    if (minute//120)%2!=int(npc.occupation=="outrider"):
        return
    point = sim.settlement_physicalization.market_points.get(town.uid)
    if point and distance(npc,point)<=1 and can_see(sim,npc,point):
        _attack(sim,npc,d,minute,town,None)
    return point

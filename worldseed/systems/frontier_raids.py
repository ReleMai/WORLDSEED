"""A local raid takes a real unit. Only returning carriers can stock the camp."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from . import caravan_routes, npc_trauma
from .artifacts import transfer_inventory_metadata
from .hex_path import distance
from .state import pos_key

COOLDOWN = 480


def _goods(sim,stock):
    # Leave weapons, reserved tills and unique documents alone.
    return sorted(iid for iid,count in stock.items() if count>0 and iid in sim.registry.items
                  and (iid in sim.economy.foods or iid in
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
    if distance(npc,door)>1:
        return door
    _carry(sim,iid,npc.uid,npc.inventory,site,d["loot"],minute)
    npc.backstory.pop("plunder",None)
    return door


def _attack(sim,npc,d,minute,town,train):
    source,stock = (train.uid,train.goods) if train else (town.uid,town.stocks)
    goods = _goods(sim,stock)
    if not goods:
        return
    d["raided"] = minute
    roll = hash_u64(sim.seed,"frontier-raid",source,npc.uid,minute)
    watch = min(4,train.guards) if train else 0
    if roll%100<watch*22:
        npc_trauma.injure(sim.npcs,npc,minute,"left_arm","blunt",3+watch)
        if pos_key(npc.x,npc.y,0) in sim.visible_tiles_set:
            sim._message("The wagon escort fights off a raider.")
        return
    iid = goods[(roll//100)%len(goods)]
    _carry(sim,iid,source,stock,npc.uid,npc.inventory,minute)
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


def objective(sim,npc,d,minute,can_see):
    """Return a real doorstep/road waypoint; resolve only at contact distance."""
    if iid:=npc.backstory.get("plunder"):
        return _return(sim,npc,d,minute,iid)
    town = sim.state.settlements.get(d["town"])
    if not town or d["raided"]>=0 and minute-d["raided"]<COOLDOWN:
        return
    if sim.state.caravans:
        for train,trace,i,_,_ in caravan_routes.projected_trains(sim,minute):
            point = WorldPos(*trace.cells[i])
            if distance(npc,point)>10 or not can_see(sim,npc,point) or not _goods(sim,train.goods):
                continue
            if distance(npc,point)<=1:
                _attack(sim,npc,d,minute,town,train)
            return point
    # Alternating watch gives the other rider time to guard the camp. Market
    # stock is only reachable at the actual, materialized market.
    if (minute//120)%2!=int(npc.occupation=="outrider"):
        return
    point = sim.settlement_physicalization.market_points.get(town.uid)
    if point and distance(npc,point)<=1 and can_see(sim,npc,point):
        _attack(sim,npc,d,minute,town,None)
    return point

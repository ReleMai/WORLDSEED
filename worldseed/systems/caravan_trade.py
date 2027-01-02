"""Roadside observation and atomic cash exchange with one visible wagon train."""
from __future__ import annotations

from dataclasses import dataclass

from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from .artifacts import available_inventory_quantity, transfer_inventory_metadata
from .caravan_routes import local_trains, motion_plan, stop_formation
from .caravan_order_state import reserved


@dataclass(frozen=True, slots=True)
class CaravanView:
    uid: str
    leader: str
    origin: str
    destination: str
    x: int
    y: int
    z: int
    dx: int
    dy: int
    guards: int
    goods: tuple[tuple[str,int], ...]
    wealth: int
    returning: bool
    wagons: int
    porters: int
    blocked: bool
    near: bool
    trail: tuple[tuple[int,int], ...]
    capacity: int = 0
    stopped: bool = False
    leader_spot: tuple[int,int] | None = None
    crew_spots: tuple[tuple[int,int,int], ...] = ()
    travel_seconds: float = 0.
    past: tuple[tuple[int,int], ...] = ()
    ferry: frozenset = frozenset()


def visible_caravans(sim):
    rows = []
    p = sim.player_pos
    def name(uid):
        town = sim.state.settlements.get(uid)
        return town.name if town and uid in sim.state.discovered_settlements else 'Unknown settlement'
    trains = tuple(local_trains(sim))
    occupied = {pt for _,x,y,_,_,trail,_ in trains for pt in ((x,y),*trail)}
    for c,x,y,dx,dy,trail,blocked in trains:
        stopped,leader,crew = stop_formation(sim,c,x,y,trail,blocked,occupied)
        footprint = ((x,y),*trail,leader or (x,y),*((cx,cy) for _,cx,cy in crew))
        crossing_at = getattr(sim.settlement_physicalization,"crossing_at",None)
        ferry = frozenset(cell for cell in footprint if crossing_at
                          and (span:=crossing_at(WorldPos(*cell))) and span.kind == "ferry" and cell in span.cells)
        near = any((cx,cy) not in ferry and abs(cx-p.x)+abs(cy-p.y)<=1 for cx,cy in footprint)
        seconds,past = (0.,()) if stopped else motion_plan(sim,c,trail)
        rows.append(CaravanView(c.uid,c.leader,name(c.origin),name(c.destination),
                                x,y,0,dx,dy,c.guards,tuple(sorted(c.goods.items())),
                                c.wealth,c.returning,c.wagons,c.porters,blocked,near,trail,c.capacity-reserved(sim.state,c),
                                stopped,leader,crew,seconds,past,ferry))
    return tuple(rows)


def caravan_at(sim, pos):
    if pos.z:
        return None
    point = pos.x,pos.y
    return next((row for row in visible_caravans(sim)
                 if point in ((row.x,row.y),row.leader_spot) or point in row.trail
                 or any(point==(x,y) for _,x,y in row.crew_spots)),None)


def _near(sim, uid):
    return any(view.uid==uid and view.near for view in visible_caravans(sim))


def trade_quote(sim, uid, item_id, buy):
    """Per-unit copper, from the player's perspective. Zero means unavailable."""
    if not isinstance(item_id,str):
        return 0
    return trade_quotes(sim,uid,(item_id,),buy).get(item_id,0)


def trade_quotes(sim, uid, items, buy):
    if type(buy) is not bool or not isinstance(uid,str):
        return {}
    c = sim.state.caravans.get(uid)
    if not c or not c.leader or c.status != 'traveling' or not _near(sim,uid):
        return {}
    if c.home_uid not in sim.state.settlements or c.market_uid not in sim.state.settlements:
        return {}
    dest = sim.state.settlements.get(c.home_uid if c.returning else c.market_uid)
    if not dest or (not buy and sum(c.goods.values()) + reserved(sim.state,c) >= c.capacity):
        return {}
    prices = {}
    for item_id in items:
        if item_id in ('core:copper_coin','core:book') or item_id not in sim.registry.items:
            continue
        if buy and not c.goods.get(item_id):
            continue
        if not buy and item_id not in sim.economy.targets and item_id not in dest.stocks and item_id not in c.goods:
            continue
        price = sim.economy._import_price(dest,item_id)
        prices[item_id] = max(1,(price*115+99)//100) if buy else max(1,price*75//100)
    return prices


def trade_caravan(sim, uid, item_id, quantity, buy, unit_price):
    """Revalidate after a live UI wait. No simulated market stock is substituted."""
    if type(quantity) is not int or quantity<=0 or type(unit_price) is not int or unit_price<=0:
        return 'Choose a positive whole quantity and a current quote.'
    unit = trade_quote(sim,uid,item_id,buy)
    if not unit or unit != unit_price:
        return 'The caravan moved or its offer changed. Check the wagon again.'
    c = sim.state.caravans[uid]
    inv = sim.entities.get(sim.player_id,Inventory)
    total = quantity*unit
    coin = 'core:copper_coin'
    from .pack_load import trade_refusal
    if reason := trade_refusal(sim, item_id, quantity, total, buy):
        return reason
    if buy:
        if quantity > c.goods.get(item_id,0):
            return 'The wagon does not carry that many.'
        if total > inv.count(coin):
            return f'You need {total} copper.'
        inv.remove(coin,total)
        inv.add(item_id,quantity)
        c.wealth += total
        c.goods[item_id] -= quantity
        if not c.goods[item_id]:
            del c.goods[item_id]
        old,new = uid,'player'
    else:
        if quantity > available_inventory_quantity(sim.state,inv,item_id):
            return 'You do not have that many unequipped items.'
        if item_id==sim.state.player_readied_weapon and quantity>=inv.count(item_id):
            return 'Put away your readied weapon before selling it.'
        if quantity+sum(c.goods.values())+reserved(sim.state,c) > c.capacity:
            return 'The wagon cannot hold that many.'
        if total > c.wealth:
            return 'The caravan does not have enough coin.'
        from . import stolen_goods
        if stolen_goods.refused(sim,inv,item_id,quantity,uid):
            return "The caravan recognizes those stolen goods."
        inv.remove(item_id,quantity)
        stolen_goods.sold(sim,item_id,quantity,uid)
        inv.add(coin,total)
        c.wealth -= total
        c.goods[item_id] = c.goods.get(item_id,0)+quantity
        old,new = 'player',uid
    transfer_inventory_metadata(sim.state,sim.registry,{item_id:quantity},old,new,
                                sim.clock.minute,'Roadside trade')
    dest = sim.state.settlements[c.home_uid if c.returning else c.market_uid]
    c.cargo_value = sum(q*sim.economy._import_price(dest,iid) for iid,q in c.goods.items())
    sim.economy.record_transaction(c.home_uid,'wagon_purchase' if buy else 'wagon_sale',
        'player',uid,copper_value=total,minute=sim.clock.minute,
        requested={item_id:quantity} if buy else {},offered={} if buy else {item_id:quantity})
    from .skills import practice
    practice(sim, "trading", 2)
    verb = 'Purchased' if buy else 'Sold'
    return f'{verb} {quantity} {sim.registry.items[item_id].name} for {total} copper.'

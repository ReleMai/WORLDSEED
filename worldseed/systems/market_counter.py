"""Market hall sales use the assigned trader, a real counter and a real storeroom."""
from .merchant_counters import GOODS, MEALS, SUPPLIES
from .physical_goods import SettlementPhysicalGoodsSystem


def line_limits(rows):
    return [min(count, purse//price) for count, price, purse in rows]


def stock_room(sim, plan, bindings, *, replenish=False):
    """Stage a first consignment once, out of existing stocks and treasury."""
    prop = sim.state.properties.get(plan.building_id)
    town = prop and sim.state.settlements.get(prop.settlement_id)
    if not town or prop.owner_uid == 'player':
        return
    goods = SettlementPhysicalGoodsSystem(sim.state, sim.registry)
    for tag in (('market_stock',) if replenish else ('market_stock','cashbox')):
        store = bindings.get(plan.uid+':furnishing:'+tag)
        if not store or store.picked or store.last_tampered_minute >= 0:
            continue
        if store.items or store.owner == 'player' or store.condition <= 0:
            continue
        if store.seeded_from_settlement and not replenish:
            continue
        store.seeded_from_settlement = True
        if tag == 'cashbox':
            from .personal_trade import COIN
            amount = min(25, town.wealth//50, goods.container_fit(store,COIN))
            if amount > 0:
                store.items[COIN] = store.items.get(COIN,0)+amount
                town.wealth -= amount
            continue
        stock = {}
        for item in GOODS + MEALS + SUPPLIES:
            count = town.stocks.get(item,0)
            if count > 1 and item in sim.registry.items and not (item in MEALS and town.food_stress>=40):
                stock[item] = min(4, count//2)
            if len(stock) == 14:
                break
        goods.stage_from_settlement(town, store, sim.state.clock_minute, items=stock,
                                    source_kind='settlement_stock',source_uid=town.uid)


def counter(sim, npc):
    if npc.occupation != 'merchant' or not getattr(sim, 'interiors', None):
        return None
    actor = sim.state.interior_actors.get(npc.uid)
    if not actor:
        return None
    plan = sim.interiors.current_plan()
    if (not plan or plan.function != 'market' or plan.uid != actor.space_id
            or npc.workplace_id != plan.building_id):
        return None
    store = sim.interiors._storage_by_space.get(plan.uid,{}).get(plan.uid+':furnishing:market_stock')
    if store and store.condition > 0 and store.owner != 'player':
        return store
    return None


def pack_up(sim, npc, town, minute):
    """Close a staffed stall once daily. Carry two surplus wares off the shared ledger."""
    day = str(minute//1440)
    if not town or not 18*60+45 <= minute%1440 < 19*60 or npc.backstory.get("packed_day") == day:
        return
    from .artifacts import transfer_inventory_metadata
    goods = SettlementPhysicalGoodsSystem(sim.state, sim.registry)
    packed = {}
    for item in GOODS + SUPPLIES:
        if item in packed or item not in sim.registry.items or town.stocks.get(item,0) < 3:
            continue
        if goods.add_to_actor(npc,item,1):
            packed[item] = 1
            town.stocks[item] -= 1
            if len(packed) == 2:
                break
    npc.backstory["packed_day"] = day
    if packed:
        transfer_inventory_metadata(sim.state,sim.registry,packed,town.uid,npc.uid,minute,
                                    "Stall closing")


def attend(system, npc, plan, actor):
    desk = next((f for f in plan.furniture if f.piece_id=='core:market_stall_piece'),None)
    if not desk:
        return False
    from .interiors import position_clear
    target = next((p for p in sorted(system.fixture_faces(desk),key=lambda q:q[1])
                   if position_clear(plan,*p)),None)
    if target is None:
        return False
    if abs(actor.x-target[0])+abs(actor.y-target[1]) > 200:
        if actor.action != 'serving' or not actor.waypoints:
            system._household_route(plan,actor,target)
            if not actor.waypoints:
                return False
        system._walk_inside(npc,plan,actor)
    else:
        # A staffed counter can request another consignment when sold out.
        # Bind the attempt to an actual hour of attendance, never UI refreshes.
        sim = system.sim
        pack_up(sim,npc,sim.state.settlements.get(npc.settlement_id),sim.state.clock_minute)
        hour = str(sim.state.clock_minute // 60)
        if npc.backstory.get("stock_hour") != hour:
            npc.backstory["stock_hour"] = hour
            stock_room(sim, plan, system._storage_by_space.get(plan.uid,{}), replenish=True)
        actor.waypoints.clear()
        npc.facing_dx, npc.facing_dy = 0,1
    actor.action = 'serving'
    return True


def across_desk(sim, npc, player, seller):
    if (not seller or not player or seller.space_id != player.space_id
            or npc.occupation != 'merchant' or abs(player.x-seller.x)>2400
            or abs(player.y-seller.y)>3400 or not counter(sim,npc)):
        return False
    from .interiors import _visible, _expanded_obstacles
    plan = sim.interiors.current_plan()
    for f in plan.furniture:
        if f.piece_id != 'core:market_stall_piece':
            continue
        if (all(f.x-300 <= a.x <= f.x+f.w+300 for a in (seller,player))
                and min(seller.y,player.y) <= f.y and max(seller.y,player.y) >= f.y+f.h):
            obstacles = plan.walls + [o for o in plan.furniture if o.solid and o != f]
            return _visible((seller.x,seller.y),(player.x,player.y),_expanded_obstacles(obstacles,1))
    return False


def deliver(sim, npc, order, present=None):
    """Synchronous counter service. Validate both routes before moving a coin.
    No world ticks or saving can split this command in two. Return any pending
    cargo if the route changes or the presentation is closed during collection.
    """
    from copy import copy
    from . import conversation, personal_trade
    from .interiors import interior_path
    from .artifacts import transfer_inventory_metadata
    from .household_economy import record_work_trade
    from worldseed.entities.components import Inventory
    store = counter(sim,npc)
    if (not store or not order or len(order)>8 or conversation.speaker(sim,npc.uid) is not npc
            or npc.uid not in sim.state.introduced_npcs or not personal_trade.willing(sim,npc)):
        return False, 'Please bring your order to the counter.'
    lots = {l.item:l for l in personal_trade.offers(sim,npc,'buy') if l.container==store.uid}
    total = 0
    items = {}
    for iid,(qty,price) in order.items():
        lot = lots.get(iid)
        if (not lot or type(qty) is not int or not 1<=qty<=lot.quantity or
                personal_trade.total(sim,npc,lot,True,qty)!=price):
            return False, 'The stock or price changed. Please check the list.'
        items[iid] = qty
        total += price
    inv = sim.entities.get(sim.player_id, Inventory)
    # Each lot is quoted as a whole (quality can differ between units).
    purse = inv.count(personal_trade.COIN)
    lines = []
    for _, quoted in order.values():
        lines.append((1, quoted, max(0, purse)))
        purse -= quoted
    if not all(line_limits(lines)):
        return False, f'This order costs {total} copper.'
    from .pack_load import refusal
    if reason := refusal(sim, items, {personal_trade.COIN:total}):
        return False, reason
    goods = SettlementPhysicalGoodsSystem(sim.state,sim.registry)
    carrier = copy(npc)
    carrier.inventory = dict(npc.inventory)
    for item, count in items.items():
        if goods.add_to_actor(carrier,item,count) != count:
            return False, 'That is too heavy for one trip. Please split the order.'
    system, plan = sim.interiors, sim.interiors.current_plan()
    actor = sim.state.interior_actors[npc.uid]
    fixture = next((f for f in plan.furniture if f.uid==store.interior_furniture_uid),None)
    start = actor.x,actor.y
    if fixture is None:
        return False, 'The storeroom is unavailable.'
    target = system.fixture_target(plan,fixture)
    path = target and interior_path(plan,start,target,walking=True)
    if path is None:
        return False, 'I cannot reach the stockroom.'
    previous = actor.action, actor.waypoints, actor.target_x, actor.target_y
    before = dict(npc.inventory)
    carrying = False
    try:
        for returning in (False, True):
            actor.action = 'delivering' if returning else 'collecting'
            actor.waypoints = list(reversed([start]+path[:-1])) if returning else list(path)
            for _ in range(80):
                if not actor.waypoints:
                    break
                system._walk_inside(npc,plan,actor)
                if present:
                    present(actor.action)
            if (actor.x,actor.y) != (start if returning else target):
                return False, 'The aisle is blocked. No payment taken.'
            if not returning:
                for iid,count in items.items():
                    store.items[iid] -= count
                    if not store.items[iid]:
                        del store.items[iid]
                npc.inventory.update(carrier.inventory)
                carrying = True
        if not inv.remove(personal_trade.COIN,total):
            return False, 'Please check your purse.'
        npc.wealth += total
        for iid,count in items.items():
            inv.add(iid,count)
        carrying = False
        npc.inventory.clear()
        npc.inventory.update(before)
        transfer_inventory_metadata(sim.state,sim.registry,items,'container:'+store.uid,
                                    'player',sim.clock.minute,'Counter sale')
        record_work_trade(sim.state,npc,sim.clock.minute,'sale',total,items)
        sim.crafting.sync_discoveries(inv)
        personal_trade.practice(sim,'trading',2)
        personal_trade.practice(sim,'haggling',3)
        return True, f'Here is your order. That comes to {total} copper.'
    finally:
        actor.action, actor.waypoints, actor.target_x, actor.target_y = previous
        if carrying:
            npc.inventory.clear()
            npc.inventory.update(before)
            for iid,count in items.items():
                store.items[iid] = store.items.get(iid,0)+count

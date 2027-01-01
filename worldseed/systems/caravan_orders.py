"""Guild-funded orders. Waiting requests own nothing. Sealed parcels own their goods."""
from __future__ import annotations

from .artifacts import transfer_inventory_metadata
from .caravan_order_state import FreightOrder, LIFETIME, LOCAL_LIMIT, MAX_ORDERS, PLAYER_LIMIT, reserved
from .guilds import fund
from .regional_markets import SOURCING


def eligible(registry, iid):
    item = registry.items.get(iid)
    return bool(item and iid != "core:copper_coin" and
                not {"book", "key", "currency", "quest"}.intersection(item.tags))


def available(state, town, owner, item, *, consignment=False):
    if len(state.freight_orders) >= MAX_ORDERS:
        return False
    local = players = 0
    for order in state.freight_orders.values():
        players += order.requester_uid == "player"
        if order.town_uid != town.uid:
            continue
        local += 1
        if consignment and order.site_uid and order.requester_uid == owner:
            return False
        if (not consignment and not order.site_uid and order.item_id == item
                and (owner == "player") == (order.requester_uid == "player")):
            return False
    protected = owner == "player" or item.endswith("_seed")
    return local < (LOCAL_LIMIT if protected else LOCAL_LIMIT-4) and (owner != "player" or players < PLAYER_LIMIT)


def ceiling(registry, iid):
    # An explicit cap survives price changes between order and pickup.
    from .economy import BASE_PRICE
    return min(1000000, 4*max(1, BASE_PRICE.get(iid,0), registry.items[iid].base_value))


def post(economy, town, owner, iid, amount, minute, chapter):
    state = economy.state
    if (not eligible(economy.registry, iid) or type(amount) is not int or not 1 <= amount <= 24
            or state.settlements.get(town.uid) is not town or not available(state, town, owner, iid)):
        return None
    uid = state.uid("core:freight")
    note = FreightOrder(uid, town.uid, owner, iid, amount, ceiling(economy.registry, iid), chapter, minute)
    state.freight_orders[uid] = note
    fund(town, minute)
    return note


def request_supply(economy, npc, town, item_id, quantity, minute, *, chapter="craft"):
    """One local shortage per item. A later caller can use the same market delivery."""
    if (not economy or not npc.alive or npc.age < 16 or npc.migration_uid or quantity <= 0
            or npc.settlement_id != town.uid or town.stocks.get(item_id, 0) >= quantity
            or not economy.state.trade_routes):
        return False
    missing = min(24, quantity - town.stocks.get(item_id, 0))
    return bool(post(economy, town, npc.uid, item_id, missing, minute, chapter))


def request_seed(economy, npc, town, item_id, quantity, minute):
    if (not economy or npc.occupation != "farmer"
            or not any(c.seed_item == item_id for c in economy.registry.crops.values())):
        return False
    return request_supply(economy, npc, town, item_id, quantity, minute, chapter="commons")


def transfer(economy, note, source, target, minute, reason):
    transfer_inventory_metadata(economy.state, economy.registry, {note.item_id:note.quantity},
                                source, target, minute, reason)


def _release(economy, town, note, minute):
    """The local market receives the sealed lot. Recover only money the town actually has."""
    if note.paid:
        recovery = min(note.paid, max(0, town.wealth-town.population))
        town.wealth -= recovery
        town.guild_funds[note.guild] = town.guild_funds.get(note.guild, 0) + recovery
    town.stocks[note.item_id] = town.stocks.get(note.item_id, 0)+note.quantity
    transfer(economy, note, note.uid, town.uid, minute, "Guild supply released")
    del economy.state.freight_orders[note.uid]


def upkeep(economy, minute):
    state = economy.state
    for town in state.settlements.values():
        if town.charter_faction_id or town.guild_day >= 0:
            fund(town, minute)
    for note in list(state.freight_orders.values()):
        if note.train_uid:
            continue
        town = state.settlements[note.town_uid]
        if note.status == "open":
            if (minute-note.created >= LIFETIME or
                    (note.requester_uid != "player" and town.stocks.get(note.item_id, 0) >= note.quantity)):
                del state.freight_orders[note.uid]
        elif note.site_uid:
            from .caravan_consignments import recall
            recall(economy, town, note, minute)
        elif note.status == "ready" and minute-note.received >= LIFETIME:
            _release(economy, town, note, minute)


def workshop_requests(economy, minute):
    """An assigned worker missing inputs can sponsor a public requisition once per day."""
    from .regional_markets import inbound
    state = economy.state
    if not state.trade_routes:
        return
    pending = inbound(state)
    seen = set()
    for npc in state.npcs.values():
        if not npc.alive or not npc.assigned_process_id or npc.occupation == "farmer":
            continue
        town = state.settlements.get(npc.settlement_id)
        proc = economy.registry.settlement_processes.get(npc.assigned_process_id)
        if not town or not proc or not town.charter_faction_id or not proc.inputs:
            continue
        key = town.uid, npc.occupation
        if key in seen:
            continue
        for iid, qty in proc.inputs.items():
            if (town.stocks.get(iid,0)+pending[town.uid,iid]+npc.inventory.get(iid,0) < qty
                    and request_supply(economy, npc, town, iid, min(24,qty*2), minute)):
                seen.add(key)
                break


def regional_pickups(economy, busy, minute):
    """Hire one direct supplier per underserved market on an existing open road."""
    from .regional_markets import open_road
    from .state import CaravanState
    state = economy.state
    wanted = {o.town_uid for o in state.freight_orders.values() if o.status == "open"}
    if not wanted:
        return
    roads = (r for r in state.trade_routes.values() if r.destination in wanted
             and r.physical_route_id and open_road(state,r))
    # A town can be marked busy as a *destination* or a potential charter
    # partner, even when it has sent no wagon. Only an actual outbound load
    # consumes its shipping opportunity.
    providers = {c.origin for c in state.caravans.values() if c.status == "traveling"}
    for route in sorted(roads, key=lambda r: (r.danger, r.travel_minutes, r.uid)):
        if route.destination not in wanted or route.origin in providers:
            continue
        a, b = state.settlements[route.origin], state.settlements[route.destination]
        if not a.labor_pool.get("merchant"):
            continue
        train = CaravanState("", a.uid, b.uid, {}, 0, minute, minute+max(180,route.travel_minutes),
                             route_id=route.uid, capacity=min(24,route.capacity),
                             guards=a.labor_pool.get("guard",0)//3)
        units = source_orders(economy, train, a, b, minute)
        if not units:
            continue
        from .water_freight import passage_delay
        train.arrive_minute += passage_delay(economy, route, train.goods, minute, train.uid)
        state.caravans[train.uid] = train
        route.last_used_minute = minute
        providers.add(a.uid)
        busy.add(a.uid)
        wanted.remove(b.uid)
        economy.history.record("caravan_departure",
            f"{a.name} dispatched {units} ordered goods to {b.name}.", minute,
            a.region_x, a.region_y, [train.uid,a.uid,b.uid], salience=10)


def public_reserve(economy, source, iid, guild):
    if iid in economy.foods:
        if source.food_stress >= 40:
            return source.stocks.get(iid, 0)
        return 2*economy._food_need_for_population(source.population)
    if guild == "commons" or iid.endswith("_seed"):
        return max(2, min(24, source.labor_pool.get("farmer", 0)))
    return 1


def source_orders(economy, train, source, target, minute, sold=()):
    """Buy physical stock at this stop, subject to freight space, price limits and public reserves."""
    state = economy.state
    room = train.capacity - sum(train.goods.values()) - reserved(state, train)
    if not state.freight_orders or room <= 0 or source.uid == target.uid:
        return 0
    if (source.population <= 0 or source.quarantine_level >= 90 or target.quarantine_level >= 95
            or (target.faction_id in state.factions and
                source.faction_id in state.factions[target.faction_id].at_war)):
        return 0
    notes, rows = [], []
    for note in state.freight_orders.values():
        if (note.town_uid != target.uid or note.status != "open" or minute-note.created >= LIFETIME
                or note.item_id in sold):
            continue
        stock = source.stocks.get(note.item_id, 0)
        if not stock:
            continue
        price = economy._import_price(source, note.item_id)
        priority = 4 if note.guild == "commons" else 3 if note.requester_uid == "player" else 2
        rows.append((stock, public_reserve(economy, source, note.item_id, note.guild), note.quantity, price, note.limit,
                     target.guild_funds.get(note.guild,0), room, priority, max(0,minute-note.created)//1440))
        notes.append(note)
    if not rows:
        return 0
    bids = economy.regional_calculation(SOURCING, rows)
    loaded = 0
    for i in sorted(range(len(notes)), key=lambda j: (-bids[2*j+1], notes[j].created, notes[j].uid)):
        note = notes[i]
        iid, price = note.item_id, rows[i][3]
        purse = target.guild_funds.get(note.guild,0)
        units = min(bids[2*i], room, purse//price, source.stocks[iid]-rows[i][1])
        if units <= 0:
            continue
        if not train.uid:
            train.uid = state.uid("caravan")
        note.quantity, note.paid = units, units*price
        note.status, note.train_uid = "aboard", train.uid
        target.guild_funds[note.guild] -= note.paid
        source.stocks[iid] -= units
        source.wealth += note.paid
        transfer(economy, note, source.uid, note.uid, minute, "Guild purchase")
        economy.record_transaction(source.uid, "guild_purchase", note.uid, source.uid,
                                   copper_value=note.paid, requested={iid:units}, minute=minute)
        room -= units
        loaded += units
    return loaded


def arrive(economy, train, town, minute):
    sold = set()
    for note in list(economy.state.freight_orders.values()):
        if note.train_uid != train.uid:
            continue
        if note.site_uid:
            from .caravan_consignments import settle
            settle(economy, train, town, note, minute)
            if note.uid not in economy.state.freight_orders:
                sold.add(note.item_id)
        elif note.town_uid == town.uid:
            if note.requester_uid == "player":
                note.status, note.train_uid, note.received = "ready", "", minute
            else:
                _release(economy, town, note, minute)
                sold.add(note.item_id)
    return sold


def next_leg(state, current, following):
    for note in state.freight_orders.values():
        if note.train_uid == current.uid:
            note.train_uid = following.uid


def broken(economy, train, minute):
    """A lost or captured train retains physical goods, with all private claims closed."""
    for note in list(economy.state.freight_orders.values()):
        if note.train_uid == train.uid:
            train.goods[note.item_id] = train.goods.get(note.item_id,0)+note.quantity
            transfer(economy, note, note.uid, train.uid, minute, "Charter lost")
            del economy.state.freight_orders[note.uid]

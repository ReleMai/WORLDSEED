"""An owner seals surplus at work. A porter collects only from connected, public frontage."""
from .caravan_order_state import FreightOrder, LIFETIME, reserved
from .caravan_orders import available, transfer
from .caravan_routes import unloading_streets
from .household_economy import record_work_trade


def _booth(commerce, town, npc):
    site = npc.workplace_id
    if (not site or town.property_owners.get(site) != npc.uid or npc.settlement_id != town.uid
            or not npc.alive or npc.migration_uid or npc.z or npc.uid in commerce.state.interior_actors
            or npc.uid in commerce.state.combat_recovery or npc.age < 16 or npc.occupation != "merchant"):
        return None
    lookup = getattr(commerce.physicalization, "structure_by_id", None)
    booth = lookup(site) if lookup else None
    if (booth and booth.function == "market" and not booth.destroyed
            and getattr(booth, "building_form", "") == "street_stall"
            and not getattr(booth, "enclosed", False) and (npc.x,npc.y) in booth.footprint):
        return booth
    return None


def seal(commerce, npc, town, minute):
    """Sign one packet from the owner's actual display. Leave the last retail unit for locals."""
    from .merchant_counters import WARES, stores
    state, economy = commerce.state, commerce.economy
    if (not state.trade_routes or town.uid not in getattr(commerce.physicalization,"active_settlement_ids",())
            or not _booth(commerce, town, npc)
            or not available(state, town, npc.uid, "", consignment=True)):
        return
    for box in stores(commerce, npc, town):
        if box.interior_space_id:
            continue
        for iid, units in sorted(box.items.items(), key=lambda pair: (-pair[1], pair[0])):
            if units < 2 or iid not in WARES or iid in economy.foods or iid.endswith("_seed"):
                continue
            quantity = min(3, units-1)
            uid = state.uid("core:freight")
            minimum = max(1, economy.trade_price(town.uid, iid, False))
            note = FreightOrder(uid, town.uid, npc.uid, iid, quantity, minimum, "trade",
                                minute, status="sealed", site_uid=npc.workplace_id)
            box.items[iid] -= quantity
            state.freight_orders[uid] = note
            transfer(economy, note, "container:"+box.uid, uid, minute, "Private consignment sealed")
            return note


def counter_shift(commerce, npc, town, minute):
    """A merchant can reopen a refused packet on returning to the stall."""
    for note in commerce.state.freight_orders.values():
        if note.requester_uid == npc.uid and note.site_uid:
            if note.status == "ready":
                recall(commerce.economy, town, note, minute)
            return
    seal(commerce, npc, town, minute)


def _packets(economy, train, route, town, minute, departure):
    """A pre-authorized packet is already outside the locked bin, even after closing."""
    commerce = economy.commerce
    if not commerce or not train.porters:
        return
    eligible = [o for o in economy.state.freight_orders.values()
                if o.status == "sealed" and o.town_uid == town.uid and minute-o.created < LIFETIME]
    if not eligible:
        return
    roads = unloading_streets(commerce.physicalization, town, train, route, departure=departure)
    if not roads:
        return
    for note in sorted(eligible, key=lambda o: (o.created, o.uid)):
        if town.property_owners.get(note.site_uid) != note.requester_uid:
            continue
        booth = commerce.physicalization.structure_by_id(note.site_uid)
        if (not booth or booth.destroyed or booth.enclosed or booth.building_form != "street_stall"
                or booth.entrance not in roads):
            continue
        yield note


def load(economy, train, route, town, buyer, minute):
    room = train.capacity - sum(train.goods.values()) - reserved(economy.state, train)
    for note in _packets(economy, train, route, town, minute, True):
        if note.quantity > room:
            continue
        price = economy._import_price(buyer, note.item_id)
        if price < note.limit or buyer.wealth < price*note.quantity:
            continue
        if not train.uid:
            train.uid = economy.state.uid("caravan")
        note.status, note.train_uid = "aboard", train.uid
        room -= note.quantity


def buy_for_return(economy, train, town, home, minute, budget):
    """City merchants can sell packets to a visiting train with actual proceeds."""
    route = economy.state.trade_routes.get(train.route_id)
    if not route or not budget:
        return budget
    space = train.capacity-1-sum(train.goods.values())-reserved(economy.state, train)
    for note in _packets(economy, train, route, town, minute, False):
        item = note.item_id
        price = max(note.limit, economy._import_price(town, item))
        cost = price*note.quantity
        need = economy.targets.get(item, 30)-home.stocks.get(item,0)-train.goods.get(item,0)
        if (cost > budget or note.quantity > min(space,need) or note.requester_uid == train.sponsor_uid
                or price > economy._import_price(home,item)):
            continue
        train.wealth -= cost
        train.goods[item] = train.goods.get(item,0)+note.quantity
        transfer(economy,note,note.uid,train.uid,minute,"Merchant supplied returning charter")
        _pay(economy, note, train.uid, town, cost, minute)
        budget -= cost
        space -= note.quantity
    return budget


def settle(economy, train, town, note, minute):
    if town.uid == note.town_uid:
        note.status, note.train_uid, note.received = "ready", "", minute
        recall(economy, town, note, minute)
        return
    if town.uid != train.market_uid:
        return
    price = economy._import_price(town, note.item_id)
    gross = price*note.quantity
    if price < note.limit or town.wealth < gross or town.quarantine_level >= 95:
        return  # Outbound quote failed. It stays sealed for the return trip.
    town.wealth -= gross
    town.stocks[note.item_id] = town.stocks.get(note.item_id, 0)+note.quantity
    transfer(economy, note, note.uid, town.uid, minute, "Private freight sold")
    _pay(economy, note, town.uid, town, gross, minute)


def _pay(economy, note, buyer_uid, town, gross, minute):
    state = economy.state
    origin = state.settlements[note.town_uid]
    owner = state.npcs.get(note.requester_uid)
    fee = gross//10
    origin.guild_funds["trade"] = origin.guild_funds.get("trade",0)+fee
    goods = {note.item_id:note.quantity}
    if owner and owner.alive:
        owner.wealth += gross-fee
        record_work_trade(state, owner, minute, "sale", gross-fee, goods)
    else:
        origin.wealth += gross-fee
    economy.record_transaction(town.uid, "private_consignment", note.requester_uid, buyer_uid,
                               copper_value=gross, offered=goods, minute=minute)
    del state.freight_orders[note.uid]


def recall(economy, town, note, minute):
    """A failed packet waits at its local counter. Never enter a private building to put it away."""
    from .merchant_counters import stores
    state, commerce = economy.state, economy.commerce
    if note.status == "sealed" and minute-note.created < LIFETIME:
        return
    npc = state.npcs.get(note.requester_uid)
    if commerce and npc and note.site_uid == npc.workplace_id and _booth(commerce, town, npc):
        for box in stores(commerce, npc, town):
            if not box.interior_space_id and commerce.goods.container_fit(box, note.item_id) >= note.quantity:
                box.items[note.item_id] = box.items.get(note.item_id,0)+note.quantity
                transfer(economy, note, note.uid, "container:"+box.uid, minute, "Returned consignment")
                del state.freight_orders[note.uid]
                return
    if note.status == "sealed":
        note.status, note.received = "ready", minute
    if minute-note.received >= LIFETIME:
        # Abandoned lots go to the public exchange after a full claim period.
        town.stocks[note.item_id] = town.stocks.get(note.item_id,0)+note.quantity
        transfer(economy, note, note.uid, town.uid, minute, "Unclaimed freight")
        del state.freight_orders[note.uid]

"""An owner seals surplus at work. A porter collects only from connected, public frontage."""
from .caravan_order_state import FreightOrder, LIFETIME, reserved
from .caravan_orders import available, transfer
from .caravan_routes import porter_streets, unloading_streets
from .household_economy import record_work_trade


def _attended(commerce, town, npc):
    site = npc.workplace_id
    if (not site or town.property_owners.get(site) != npc.uid or npc.settlement_id != town.uid
            or not npc.alive or npc.migration_uid or npc.z
            or npc.uid in commerce.state.combat_recovery or npc.age < 16 or npc.occupation != "merchant"):
        return None
    lookup = getattr(commerce.physicalization, "structure_by_id", None)
    shop = lookup(site) if lookup else None
    if not shop or shop.uid != site or shop.function != "market" or shop.destroyed:
        return None
    actor = commerce.state.interior_actors.get(npc.uid)
    if shop.enclosed:
        plan = commerce.state.interiors.get(actor.space_id) if actor else None
        if plan and plan.building_id == site and plan.function == "market" and not plan.floor_index:
            return shop
    elif not actor and shop.building_form == "street_stall" and (npc.x,npc.y) in shop.footprint:
        return shop
    return None


def _surplus(economy, box):
    from .merchant_counters import WARES
    for iid, units in sorted(box.items.items(), key=lambda pair: (-pair[1], pair[0])):
        if units >= 2 and iid in WARES and iid not in economy.foods and not iid.endswith("_seed"):
            return iid, min(3, units-1)
    return None


def seal(commerce, npc, town, minute, *, container_uid=""):
    """Sign one packet from the owner's actual display. Leave the last retail unit for locals."""
    from .merchant_counters import stores
    state, economy = commerce.state, commerce.economy
    if (not state.trade_routes or town.uid not in getattr(commerce.physicalization,"active_settlement_ids",())
            or not _attended(commerce, town, npc)
            or not available(state, town, npc.uid, "", consignment=True)):
        return
    for box in stores(commerce, npc, town):
        if container_uid and box.uid != container_uid:
            continue
        if lot := _surplus(economy, box):
            iid, quantity = lot
            uid = state.uid("core:freight")
            minimum = max(1, economy.trade_price(town.uid, iid, False))
            note = FreightOrder(uid, town.uid, npc.uid, iid, quantity, minimum, "trade",
                                minute, status="packed" if box.interior_space_id else "sealed",
                                site_uid=npc.workplace_id)
            box.items[iid] -= quantity
            state.freight_orders[uid] = note
            transfer(economy, note, "container:"+box.uid, uid, minute, "Private consignment sealed")
            return note


def counter_shift(commerce, npc, town, minute):
    """An indoor counter may be several rooms away from the actual stock."""
    from .merchant_counters import owned_stores
    state = commerce.state
    note = next((o for o in state.freight_orders.values()
                 if o.requester_uid == npc.uid and o.site_uid and o.town_uid == town.uid), None)
    if note:
        if note.status != "ready" or note.site_uid != npc.workplace_id:
            return
        recall(commerce.economy, town, note, minute)
        if note.uid not in state.freight_orders:
            return
    elif seal(commerce, npc, town, minute):
        return
    actor = state.interior_actors.get(npc.uid)
    if (not actor or npc.tasks or not _attended(commerce, town, npc)
            or town.uid not in getattr(commerce.physicalization, "active_settlement_ids", ())
            or (not note and (not state.trade_routes or not available(state, town, npc.uid, "", consignment=True)))):
        return
    for box in owned_stores(commerce, npc, town):
        if box.interior_space_id != actor.space_id:
            continue
        if note:
            if (commerce.storage_access.in_reach(npc, box)
                    or commerce.goods.container_fit(box, note.item_id) < note.quantity):
                continue
        elif not _surplus(commerce.economy, box):
            continue
        steps = commerce.storage_access.transfer_tasks(npc, box,
            "commerce_deposit_consignment" if note else "commerce_consign", {},
            commerce_task=True, order_uid=note.uid if note else "")
        if steps:
            # Already inside. The storage tick walks to the fixture before
            # executing the transfer. No units are reserved during the walk.
            npc.tasks.append(steps[-1])
            return


def finish_visit(commerce, npc, town, task, minute):
    """Recheck the order, title, fixture, stock and distance after the walk."""
    uid = task.get("container_uid")
    if not uid or not task.get("storage_task") or npc.uid not in commerce.state.interior_actors:
        return False
    if task["action"] == "commerce_consign":
        return bool(seal(commerce, npc, town, minute, container_uid=uid))
    note = commerce.state.freight_orders.get(task.get("order_uid"))
    if (not note or not note.site_uid or note.requester_uid != npc.uid
            or note.town_uid != town.uid or note.status != "ready"):
        return False
    recall(commerce.economy, town, note, minute, container_uid=uid)
    return note.uid not in commerce.state.freight_orders


def _public_exit(state, town, site, uid):
    door = state.door_security.get(uid)
    return bool(door and door.property_id == site and door.settlement_id == town.uid
                and door.role == "entrance" and door.access == "public"
                and not door.forced and door.condition > 0 and not door.z)


def stage_at_exit(state, npc, plan, door_uid):
    """The merchant carries the packed lot out. Porters never enter a shop at night."""
    town = state.settlements.get(npc.settlement_id)
    if (not town or plan.building_id != npc.workplace_id or town.property_owners.get(plan.building_id) != npc.uid
            or not _public_exit(state, town, plan.building_id, door_uid)):
        return
    for note in state.freight_orders.values():
        if (note.status == "packed" and note.requester_uid == npc.uid
                and note.town_uid == town.uid and note.site_uid == plan.building_id):
            note.status, note.door_uid = "sealed", door_uid
            return


def _connected(commerce, town, note, streets):
    """An enclosed shop's entrance occupies a wall. Its public landing is on the road."""
    physical = commerce.physicalization
    site = note.site_uid
    shop = physical.structure_by_id(site)
    if not shop or shop.uid != site or shop.destroyed or shop.function != "market":
        return False
    if not shop.enclosed:
        return not note.door_uid and shop.building_form == "street_stall" and shop.entrance in streets
    return _shop_landing(commerce, town, site, note.door_uid, streets)


def _shop_landing(commerce, town, site, uid, streets):
    physical = commerce.physicalization
    shell = physical.shell_for_building(site)
    if (not shell or shell.settlement_id != town.uid or uid not in shell.door_uids
            or not _public_exit(commerce.state, town, site, uid)):
        return False
    point = physical.frontage_for(site, uid)
    return bool(point and (point.x, point.y) in streets)


def _can_receive(commerce, town, note):
    """A returned shop packet waits at the exchange until a public door can be reached."""
    physical = commerce.physicalization
    shell = physical.shell_for_building(note.site_uid)
    market = physical.market_points.get(town.uid)
    if not shell or not market or town.uid not in physical.active_settlement_ids:
        return False
    streets = porter_streets(physical, town, (market.x, market.y))
    return any(_shop_landing(commerce, town, note.site_uid, uid, streets) for uid in shell.door_uids)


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
        if not _connected(commerce, town, note, roads):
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
        note.status, note.train_uid, note.door_uid = "aboard", train.uid, ""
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


def recall(economy, town, note, minute, *, container_uid=""):
    """A failed packet waits at its local counter. Never enter a private building to put it away."""
    from .merchant_counters import stores
    state, commerce = economy.state, economy.commerce
    if (state.freight_orders.get(note.uid) is not note or not note.site_uid or note.town_uid != town.uid
            or note.status not in ("sealed", "packed", "ready")):
        return
    if note.status in ("sealed", "packed") and minute-note.created < LIFETIME:
        return
    npc = state.npcs.get(note.requester_uid)
    if commerce and npc and note.site_uid == npc.workplace_id and _attended(commerce, town, npc):
        for box in stores(commerce, npc, town):
            if container_uid and box.uid != container_uid:
                continue
            if box.interior_space_id and note.status == "ready" and not _can_receive(commerce, town, note):
                break
            if commerce.goods.container_fit(box, note.item_id) >= note.quantity:
                box.items[note.item_id] = box.items.get(note.item_id,0)+note.quantity
                transfer(economy, note, note.uid, "container:"+box.uid, minute, "Returned consignment")
                del state.freight_orders[note.uid]
                return
    if note.status in ("sealed", "packed"):
        note.status, note.received, note.door_uid = "ready", minute, ""
    if minute-note.received >= LIFETIME:
        # Abandoned lots go to the public exchange after a full claim period.
        town.stocks[note.item_id] = town.stocks.get(note.item_id,0)+note.quantity
        transfer(economy, note, note.uid, town.uid, minute, "Unclaimed freight")
        del state.freight_orders[note.uid]

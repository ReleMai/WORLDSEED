"""A counter is the operator's carried stock and the fixtures they can reach."""
from collections import Counter
from worldseed.core.rng import hash_u64
from .artifacts import transfer_inventory_metadata
from .household_economy import record_work_trade
from .smith_shop import ARMOR_HAMMER, HAMMER, TONGS


def _ids(names):
    return tuple("core:" + i for i in names.split())


SMITH_TOOLS = (TONGS, HAMMER, ARMOR_HAMMER)
COMMON_GOODS = _ids("wooden_bowl clay_pot bone_needle soap leather_hood walking_boot linen_shirt "
                    "herbal_tonic jointed_fishing_rod harvest_sickle felt_cap woven_cloth leather_vest")
GOODS = SMITH_TOOLS + COMMON_GOODS + _ids(
    "wood_round_shield iron_helmet steel_helmet steel_sword iron_pick steel_pick counting_vest alder_robe")
MEALS = _ids("bread hearth_root_stew berry_barley_bun bean_crispbread smoked_fish twice_baked_rusk milk egg "
             "wheat turnip beans carrot")
SUPPLIES = _ids("wood iron_ore iron_bloom coal leather hide flour fiber steel_billet plant_cordage")
WARES = GOODS + MEALS + SUPPLIES


def founding_stock(town, registry, seed):
    """Initial endowment for a new v18 settlement only, before private allocation."""
    lots = 1 + town.population//50
    # Existing craftsmen must have a first batch to work with before freight
    # arrives. This is part of generation, never a recurring supply.
    if town.is_capital:
        for item, units in (("hide", 12), ("steel_billet", 4), ("leather", 6), ("wood", 20),
                            ("clay_lump", 12), ("turnip", 12), ("carrot", 8), ("beans", 8)):
            iid = "core:" + item
            if iid in registry.items:
                town.stocks[iid] = town.stocks.get(iid, 0) + units
    for iid in GOODS:
        if iid not in registry.items:
            continue
        if iid not in COMMON_GOODS and not town.is_capital:
            continue
        if not town.is_capital and hash_u64(seed, "market-stock", town.uid, iid)%100 > town.founding_prosperity:
            continue
        quantity = lots if iid in COMMON_GOODS else max(1, lots//2)
        if iid in SMITH_TOOLS:
            quantity = max(2, quantity)
        town.stocks[iid] = town.stocks.get(iid, 0) + quantity


def assortment(seed, site, stock):
    """Rotate each site's display without taking more goods than its container accepts."""
    available = [i for i in GOODS if stock.get(i, 0) > 0]
    return sorted(available, key=lambda i: (hash_u64(seed, "stall-display", site, i), i))


def opening_pack(goods, town, merchant, seed):
    """One existing sample per line. Activation cannot replenish lost displays."""
    state = goods.state
    moved = {}
    for iid in assortment(seed, merchant.uid, town.stocks):
        if town.stocks[iid] <= 1 or merchant.inventory.get(iid) or not goods.add_to_actor(merchant, iid, 1):
            continue
        town.stocks[iid] -= 1
        moved[iid] = 1
        if len(moved) >= 3 + int(town.is_capital)*2:
            break
    if moved:
        transfer_inventory_metadata(state, goods.registry, moved, town.uid, merchant.uid,
                                    state.clock_minute, "Founding merchant's stock")


def owned_stores(commerce, merchant, town):
    """Planning candidates only. Every transfer must recheck actual reach."""
    if (merchant.occupation != "merchant" or not merchant.workplace_id
            or town.property_owners.get(merchant.workplace_id) != merchant.uid
            or not getattr(commerce, "storage_access", None)):
        return ()
    access = commerce.storage_access
    return tuple(c for c in access.own_storages(merchant, town)
                 if c.owner == merchant.uid and c.property_id == merchant.workplace_id
                 and c.kind == "property" and c.condition > 0)


def stores(commerce, merchant, town):
    return tuple(c for c in owned_stores(commerce, merchant, town)
                 if commerce.storage_access.in_reach(merchant, c))


def display(commerce, merchant, town):
    """One tagged price per product. Prefer the seller's pack, then an owned fixture."""
    from .aftermath import belongings
    reserved = Counter(merchant.equipment.values())
    for lot in belongings(commerce, merchant):
        if not lot.purse and lot.item in WARES:
            count = lot.count - reserved[lot.item] - int(lot.item in MEALS)
            if count > 0:
                yield lot.item, count, merchant.uid, merchant.inventory
    for c in stores(commerce, merchant, town):
        for iid, count in c.items.items():
            if iid in WARES and count > 0:
                yield iid, count, "container:"+c.uid, c.items


def street_order(commerce, town, customer, action, order):
    """Walk to an attended trading booth. Settle only after a fresh quote on arrival."""
    lookup = getattr(commerce.physicalization, "structure_by_id", None)
    if not lookup or not any(iid in WARES for iid in order):
        return None
    best = None
    for site, uid in town.property_owners.items():
        n = commerce.state.npcs.get(uid)
        if (not n or n.occupation != "merchant" or n.workplace_id != site or n.uid == customer.uid
                or not n.alive or n.migration_uid or n.uid in commerce.state.interior_actors
                or n.uid in commerce.state.combat_recovery or n.z != customer.z
                or (customer.family_uid and n.family_uid == customer.family_uid)):
            continue
        stand = lookup(site)
        if (not stand or stand.destroyed or getattr(stand, "building_form", "") != "street_stall"
                or (n.x, n.y) not in stand.footprint):
            continue
        if action == "commerce_buy":
            lines = {item for item, qty, _, _ in display(commerce, n, town)
                     if item in order and qty >= order[item]}
            if any(item not in lines and town.stocks.get(item, 0) < required
                   for item, required in order.items()):
                continue
        else:
            lines = {i for i in order if i in WARES and not n.inventory.get(i, 0)
                     and commerce.economy.trade_price(town.uid, i, False) <= (n.wealth-12)//3}
        if not lines:
            continue
        distance = abs(n.x-customer.x)+abs(n.y-customer.y)
        score = (-len(lines), distance - 2*n.skills.get("trading", 0), site)
        if best is None or score < best[0]:
            best = score, n
    return best[1] if best else None


def _neighbors(commerce, customer, town):
    state = commerce.state
    actor = state.interior_actors.get(customer.uid)
    for merchant in state.npcs.values():
        if (merchant.occupation != "merchant" or merchant.settlement_id != town.uid
                or not merchant.alive or merchant.migration_uid or merchant.age < 16
                or merchant.uid == customer.uid or merchant.uid in state.combat_recovery
                or (customer.family_uid and customer.family_uid == merchant.family_uid)):
            continue
        seller = state.interior_actors.get(merchant.uid)
        if seller or actor:
            if (not seller or not actor or seller.space_id != actor.space_id
                    or abs(seller.x-actor.x)+abs(seller.y-actor.y) > 1400):
                continue
        elif customer.z != merchant.z or max(abs(customer.x-merchant.x), abs(customer.y-merchant.y)) > 1:
            continue
        yield merchant


def quotes(commerce, buyer, town, wanted):
    """Only face-to-face stock is offered. A lower ask wins a contested sale."""
    if not getattr(commerce, "goods", None):
        return {}
    out = {}
    for seller in _neighbors(commerce, buyer, town):
        for iid, qty, uid, items in display(commerce, seller, town):
            if iid not in wanted:
                continue
            base = commerce.economy.trade_price(town.uid, iid, True)
            price = max(1, base - base*min(10, seller.skills.get("trading", 0))//100)
            if uid in commerce.state.meal_grades:
                from .meal_quality import lots
                price, qty = next(lots(commerce.state, uid, iid, qty, price))
            bid = (price, -qty, seller.uid, uid)
            if iid not in out or bid < out[iid][0]:
                out[iid] = (bid, seller, items)
    return out


def wholesale_buyer(commerce, worker, town, iid, price):
    """A merchant can beat the public offer for one missing retail line."""
    if iid not in WARES or worker.occupation == "merchant" or (iid in MEALS and town.food_stress >= 40):
        return None
    buyers = []
    retail = commerce.economy.trade_price(town.uid, iid, True)
    if worker.uid in commerce.state.meal_grades:
        from .meal_quality import quote
        retail = quote(commerce.state, worker.uid, iid, 1, retail)
    for n in _neighbors(commerce, worker, town):
        if n.inventory.get(iid, 0) or not commerce.goods.carry_fit(n, iid):
            continue
        if any(c.items.get(iid, 0) for c in stores(commerce, n, town)):
            continue
        rank = min(10, max(0, n.skills.get("trading", 0)))
        bid = min(retail-1, price + 1 + (retail-price)*rank//18, (n.wealth-12)//3)
        if bid >= price:
            buyers.append((bid, rank, n.uid))
    if buyers:
        bid, _, uid = max(buyers)
        return commerce.state.npcs[uid], bid
    return None


def settle(commerce, town, buyer, order, offers, minute, *, serving=False):
    """Apply a fully funded purchase. Withdraw from the exact quoted source."""
    payments = {}
    for iid, count in order.items():
        if not count:
            continue
        if iid in offers:
            (price, _, _, source), seller, stock = offers[iid]
        else:
            seller, source, stock = town, town.uid, town.stocks
            price = commerce.economy.trade_price(town.uid, iid, True)
        stock[iid] -= count
        if seller is not town and not stock[iid]:
            stock.pop(iid)
        cost = price*count
        seller.wealth += cost
        if seller is not town:
            record_work_trade(commerce.state, seller, minute, "sale", cost, {iid: count})
        goods, total = payments.get(seller.uid, ({}, 0))
        goods[iid] = count
        payments[seller.uid] = goods, total+cost
        # Counter meals go straight to the table. They never displace a
        # better serving already in the buyer's pack.
        transfer_inventory_metadata(commerce.state, commerce.registry, {iid:count}, source,
                                    buyer.uid, minute, "Market purchase",
                                    meal_holder="serving:"+buyer.uid if serving else None)
    return payments


def unload_charter(commerce, town, train, route, minute):
    """One missing retail line per attended street booth before municipal unloading."""
    from .caravan_routes import unloading_streets
    if (not commerce or not train.returning or not train.porters or not train.goods
            or train.destination != town.uid or not town.property_owners):
        return 0
    physical = commerce.physicalization
    streets = unloading_streets(physical, town, train, route)
    if not streets:
        return 0
    state, economy = commerce.state, commerce.economy
    sponsor = state.npcs.get(train.sponsor_uid)
    candidates = []
    for site, uid in town.property_owners.items():
        n = state.npcs.get(uid)
        if (not n or uid == train.sponsor_uid or n.occupation != "merchant" or n.workplace_id != site
                or n.settlement_id != town.uid or not n.alive or n.age < 16 or n.migration_uid or n.z
                or uid in state.interior_actors or uid in state.combat_recovery
                or (sponsor and sponsor.family_uid and n.family_uid == sponsor.family_uid)):
            continue
        booth = physical.structure_by_id(site)
        if (not booth or booth.destroyed or booth.function != "market" or booth.enclosed
                or booth.building_form != "street_stall" or booth.entrance not in streets
                or (n.x,n.y) not in booth.footprint):
            continue
        candidates.append((streets[booth.entrance], -n.skills.get("trading", 0), uid))
    delivered = 0
    for _, _, uid in sorted(candidates):
        n = state.npcs[uid]
        bins = [c for c in stores(commerce, n, town) if not c.interior_space_id]
        if not bins:
            continue
        for item in sorted(train.goods):
            if (item not in WARES or train.goods[item] <= 0 or n.inventory.get(item, 0)
                    or any(c.items.get(item, 0) for c in bins)
                    or (item in economy.foods and town.food_stress >= 40)):
                continue
            price = economy._import_price(town, item)
            if price > (n.wealth-12)//3:
                continue
            target = next((c for c in bins if commerce.goods.container_fit(c, item)), None)
            if not target:
                continue
            train.goods[item] -= 1
            if not train.goods[item]:
                del train.goods[item]
            target.items[item] = 1
            n.wealth -= price
            train.wealth += price
            order = {item:1}
            transfer_inventory_metadata(state, commerce.registry, order, train.uid,
                                        "container:"+target.uid, minute, "Charter delivery")
            record_work_trade(state, n, minute, "inputs", price, order)
            economy.record_transaction(town.uid, "npc_input_purchase", uid, train.uid,
                                       copper_value=price, minute=minute, requested=order)
            delivered += 1
            break
    return delivered


def restock(commerce, merchant, town, minute):
    """A completed shift can buy a missing line at wholesale from the local market."""
    from .npc_commerce import at_market
    bins = stores(commerce, merchant, town)
    if not bins and not at_market(commerce.state, commerce.physicalization, merchant, town,
                                  commerce.market_position(town)):
        return
    carried = Counter(merchant.inventory)
    for c in bins:
        carried.update(c.items)
    economy = commerce.economy
    # A rotating wholesale list keeps every counter from carrying the same goods.
    offset = hash_u64(economy.seed, "stall-inputs", merchant.uid) % len(SUPPLIES)
    samples = (SUPPLIES+SUPPLIES)[offset:offset+3]
    for iid in (*samples, *MEALS, *assortment(economy.seed, merchant.uid, town.stocks)):
        if town.stocks.get(iid, 0) < 3 or iid not in commerce.registry.items:
            continue
        if carried[iid] >= (2 if iid in MEALS or iid in SUPPLIES else 1):
            continue
        if iid in MEALS and (town.food_stress >= 40 or town.stocks[iid] <= economy._food_need_for_population(town.population)):
            continue
        cost = economy.trade_price(town.uid, iid, False)
        if cost > max(0, merchant.wealth-12)//3:
            continue
        store = next((c for c in bins if commerce.goods.container_fit(c, iid)), None)
        if store:
            if not commerce.goods.stage_from_settlement(town, store, minute, items={iid:1},
                                                        source_kind="merchant_restock"):
                continue
        else:
            if not commerce.goods.add_to_actor(merchant, iid, 1):
                continue
            town.stocks[iid] -= 1
            transfer_inventory_metadata(commerce.state, commerce.registry, {iid:1}, town.uid,
                                        merchant.uid, minute, "Wholesale counter purchase")
        merchant.wealth -= cost
        town.wealth += cost
        record_work_trade(commerce.state, merchant, minute, "inputs", cost, {iid:1})
        economy.record_transaction(town.uid, "npc_input_purchase", merchant.uid, town.uid,
                                   copper_value=cost, minute=minute, requested={iid:1})
        return

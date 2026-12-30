"""Freight limits for strategic ferries and player skiffs. No second cargo ledger."""
from .regional_markets import FREIGHT


def bulk(registry, good):
    item = registry.items.get(good)
    if not item:
        return 1
    # One loading slot holds up to a kilogram or two litres.
    return max(1, (item.mass_g+999)//1000, (item.volume_ml+1999)//2000)


def crossing(economy, route, minute):
    planner = getattr(economy, 'route_planner', None)
    if not route.physical_route_id or not hasattr(planner, "plan_by_uid"):
        return
    road = economy.state.route_infrastructure.get(route.physical_route_id)
    plan = planner.plan_by_uid(route.physical_route_id)
    if not road or not plan:
        return
    legs = road.detour_crossings if road.detour_regions else plan.crossings
    ferries = [c for c in legs if c.get('kind') == 'ferry']
    if not ferries:
        return
    depth, condition, storm = 5, road.condition, 0
    weather = getattr(economy, "weather", None)
    for leg in ferries:
        key = leg["uid"]
        if weather and "x" in leg and "y" in leg:
            conditions = weather.at(minute, leg["x"], leg["y"])
            storm = max(storm, int(conditions.get("storm_intensity", 0)))
        depth = min(depth, max(1, int(leg.get("river_class", 4))))
        condition = min(condition, road.crossing_conditions.get(key, 100))
        if (road.blocked or key in road.blocked_crossings
                or road.temporary_crossing_closures.get(key, 0) > minute):
            condition = 0

    return depth, condition, storm, len(ferries)


def ferry_load(economy, route, good, qty, minute):
    legs = crossing(economy, route, minute)
    if not legs:
        return qty, 0
    row = (qty, route.capacity, bulk(economy.registry, good), *legs)
    return economy.regional_calculation(FREIGHT, [row])


def passage_delay(economy, route, goods, minute, uid=""):
    """Already committed cargo can take several shuttles. Never unseal a private lot."""
    legs = crossing(economy, route, minute)
    if not legs:
        return 0
    load = sum(qty * bulk(economy.registry, iid) for iid, qty in goods.items())
    if uid:
        load += sum(o.quantity * bulk(economy.registry, o.item_id)
                    for o in economy.state.freight_orders.values() if o.train_uid == uid)
    if not load:
        return 0
    # Express mixed manifests in handling slots. A closed ferry is held
    # by the normal crossing closure checks, with cargo still on the train.
    row = (load, max(0, route.capacity), 1, *legs)
    units, duration = economy.regional_calculation(FREIGHT, [row])
    if not units:
        return 60
    full, remainder = divmod(load, units)
    delay = full * duration
    if remainder:
        delay += economy.regional_calculation(FREIGHT, [(remainder, *row[1:])])[1]
    return delay

"""Emergency grain purchases share the market, roads and faction treasury."""
from collections import Counter, defaultdict

from .regional_markets import RELIEF, inbound, open_road


def dispatch(economy, busy, committed, minute):
    state = economy.state
    distressed = {t.uid for t in state.settlements.values() if t.food_stress >= 60 and t.population > 0}
    if not distressed:
        return
    incoming = Counter()
    for (uid, item), qty in inbound(state).items():
        if item in economy.foods:
            incoming[uid] += qty
    # All the hungry towns served by a starving neighbor share its pressure.
    neighbors = defaultdict(set)
    candidates = []
    for route in state.trade_routes.values():
        if route.destination not in distressed or not open_road(state, route):
            continue
        if route.origin in distressed:
            neighbors[route.destination].add(route.origin)
        elif route.origin not in busy:
            candidates.append(route)
    portions = {}
    for road in candidates:
        for uid in (road.origin, road.destination):
            if uid not in portions:
                stock = state.settlements[uid].stocks
                portions[uid] = sum(stock.get(iid, 0) for iid in economy.foods)
    need, funds, rows, quotes = {}, {}, [], []
    for road in candidates:
        a, b = state.settlements[road.origin], state.settlements[road.destination]
        faction = state.factions.get(b.faction_id)
        if a.food_stress >= 40 or a.population <= 0 or (faction and a.faction_id in faction.at_war):
            continue
        surplus = portions[a.uid] - 2*economy._food_need_for_population(a.population)
        if surplus <= 0:
            continue
        deficit = 2*economy._food_need_for_population(b.population) - portions[b.uid] - incoming[b.uid]
        if deficit <= 0:
            continue
        need[b.uid] = deficit
        if faction:
            funds[b.faction_id] = max(0, faction.treasury//8)
        cash = max(0, b.wealth-committed.get(b.uid, 0)) + funds.get(b.faction_id, 0)
        for item in economy.foods:
            available = min(surplus, a.stocks.get(item, 0))
            if not available:
                continue
            price = economy._import_price(b, item)
            rows.append((available, deficit, road.capacity, cash, price, b.food_stress,
                         len(neighbors[b.uid]), road.danger, road.travel_minutes//60))
            quotes.append((road.uid, item, price))
    if not rows:
        return
    offers = economy.regional_calculation(RELIEF, rows)
    ordered = [(-offers[2*i+1], *quote, offers[2*i]) for i, quote in enumerate(quotes) if offers[2*i]]
    for _, uid, item, price, offered in sorted(ordered):
        road = state.trade_routes[uid]
        if road.origin in busy:
            continue
        b = state.settlements[road.destination]
        cash = max(0, b.wealth-committed.get(b.uid, 0))
        qty = min(offered, need[b.uid], (cash+funds.get(b.faction_id, 0))//price)
        if qty <= 0:
            continue
        from .water_freight import ferry_load
        qty, _ = ferry_load(economy, road, item, qty, minute)
        if not qty:
            continue
        grant = max(0, qty*price-cash)
        if grant:
            state.factions[b.faction_id].treasury -= grant
            funds[b.faction_id] -= grant
            b.wealth += grant
        need[b.uid] -= qty
        committed[b.uid] = committed.get(b.uid, 0) + qty*price
        busy.add(road.origin)
        economy._dispatch(road, item, qty, minute)
        economy.history.record("famine", f"{b.name} requested {qty} portions by road with {grant}c in aid.",
                               minute, b.region_x, b.region_y, [b.uid, road.origin], salience=35)

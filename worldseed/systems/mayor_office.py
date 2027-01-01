"""Office work reuses the weekly chapter budget and the public freight book."""
from . import caravan_orders, guilds, regional_markets


def _requisition(economy, town, mayor, minute):
    state = economy.state
    needs, portions, _ = regional_markets.requirements(economy, town)
    inbound = regional_markets.inbound(state)
    food_gap = max(0, portions - sum(inbound[town.uid, iid] for iid in economy.foods))
    faction = state.factions.get(town.faction_id)
    # Select one reachable correspondent. A request is public, so a different
    # carrier may ultimately fill it. Only a real pickup moves goods or money.
    bids, rows = [], []
    for route in state.trade_routes.values():
        if (route.destination != town.uid or not route.physical_route_id
                or not regional_markets.open_road(state, route)):
            continue
        source = state.settlements[route.origin]
        if not source.population or (faction and source.faction_id in faction.at_war):
            continue
        for iid, stock in source.stocks.items():
            food = iid in economy.foods
            shortage = food_gap if food else needs.get(iid, 0) - inbound[town.uid, iid]
            if (not stock or shortage <= 0 or town.stocks.get(iid, 0)
                    or not caravan_orders.eligible(economy.registry, iid)
                    or not caravan_orders.available(state, town, mayor.uid, iid)):
                continue
            chapter = "commons" if food else "craft"
            bids.append((route.danger, route.travel_minutes, route.uid, iid, chapter, source.uid))
            rows.append((stock, caravan_orders.public_reserve(economy, source, iid, chapter),
                         min(24, shortage), economy._import_price(source, iid),
                         caravan_orders.ceiling(economy.registry, iid), town.guild_funds.get(chapter, 0),
                         route.capacity, 4 if food else 3, 0))
    if not rows:
        return
    scores = economy.regional_calculation(regional_markets.SOURCING, rows)
    best = min(range(len(bids)), key=lambda i: (-scores[2*i+1], bids[i]))
    _, _, _, iid, chapter, partner = bids[best]
    amount = scores[2*best]
    if amount and caravan_orders.request_supply(economy, mayor, town, iid, amount, minute, chapter=chapter):
        mayor.backstory["letter_to"] = partner


def desk_duty(sim, mayor, actor, minute):
    town = sim.state.settlements.get(mayor.settlement_id)
    if not town or not getattr(sim, "economy", None):
        return
    mayor.facing_dx, mayor.facing_dy = 0, 1
    actor.action = "mayor_count" if minute//60 % 2 else "mayor_write"
    if actor.action == "mayor_count":
        guilds.fund(town, minute)  # Idempotent weekly allocation, also run by distant upkeep.
        return
    day = str(minute // 1440)
    if mayor.backstory.get("office_day") == day:
        return
    mayor.backstory["office_day"] = day
    mayor.backstory.pop("letter_to", None)
    guilds.fund(town, minute)
    _requisition(sim.economy, town, mayor, minute)

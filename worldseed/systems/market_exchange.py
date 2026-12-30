"""Small work orders can support trade between towns below their full stock targets."""
from collections import Counter, defaultdict


def input_orders(economy, minute, busy, pending):
    """Match current non-food production needs to stable working inventories."""
    state = economy.state
    if not state.trade_routes:
        return
    # A missing input can prevent today's reservation. Keep orders from the
    # last three allocation passes, counted once by the process's stable ID.
    inputs = defaultdict(Counter)
    for reservation in state.labor_reservations.values():
        if not reservation.active or not 0 <= minute // 1440 - reservation.assigned_day < 3:
            continue
        proc = economy.registry.settlement_processes.get(reservation.process_id)
        if not proc:
            continue
        batches = reservation.workers // max(1, proc.workers)
        for good, units in proc.inputs.items():
            if good not in economy.foods and not good.endswith("_seed"):
                inputs[reservation.settlement_id][good] += batches * units

    bids = []
    for route in state.trade_routes.values():
        if route.origin in busy or route.destination in pending or route.capacity <= 0 or route.danger >= 90:
            continue
        road = state.route_infrastructure.get(route.physical_route_id)
        if route.physical_route_id and (not road or road.blocked):
            continue
        a = state.settlements.get(route.origin)
        b = state.settlements.get(route.destination)
        if (not a or not b or not a.labor_pool.get("merchant") or a.quarantine_level >= 90
                or b.quarantine_level >= 95 or b.food_stress >= 40):
            continue
        # Small shipments protect two shifts of local inputs. Food and planting
        # stocks stay under the normal bulk export reserve.
        for good, daily in inputs[b.uid].items():
            target = economy.targets.get(good, 30)
            stock = a.stocks.get(good, 0)
            needed = min(2 * daily, (target + 2) // 3) - b.stocks.get(good, 0)
            keep = max(2 * inputs[a.uid][good], (2 * target + 2) // 3)
            if stock <= keep or needed <= 0:
                continue
            # A single windfall cannot justify selling below the full target.
            recent = a.market_history.get(good, [])[-3:]
            if len(recent) < 3 or recent[0][0] < minute - 3 * 1440 or min(row[2] for row in recent) <= keep:
                continue
            # Do not put more than a fifth of the buyer's cash on one order.
            price = economy._import_price(b, good)
            qty = min(needed, stock - keep, route.capacity, b.wealth // (5 * price))
            from .water_freight import ferry_load
            qty, delay = ferry_load(economy, route, good, qty, minute)
            if qty <= 0:
                continue
            # Compare the buyer's price after delivery with replacement cost
            # after dispatch. Discount receipts by route risk and account for toll.
            bid = min(price, economy._price(good, b.stocks.get(good, 0) + qty))
            cost = max(economy._import_price(a, good), economy._price(good, stock - qty))
            gain = qty * bid * (100 - route.danger) // 100 - qty * cost - route.toll_copper
            if gain > 2 + (route.travel_minutes + delay) // 360:
                bids.append((-gain, route.uid, good, qty))

    for _, route_id, good, qty in sorted(bids):
        route = state.trade_routes[route_id]
        if route.origin in busy or route.destination in pending:
            continue
        busy.add(route.origin)
        pending.add(route.destination)
        yield route, good, qty

"""Order books are transient projections of current stocks, cargo and strategic roads."""
from __future__ import annotations

from collections import Counter, defaultdict

# Rows only contain quantities. World identities and stock transfers stay with
# each system. The Blood preview replaces this same pure function per session.
BIDS, HARDSHIP, RIVALRY, MANIFEST, WORKMANSHIP, RELIEF, CHARTER, SOURCING, FREIGHT, EXPORT, SAIL, HANDLING, SEAWATCH, RESCUE = range(14)


def manifest(rows):
    """Allocate one wagon's cash and capacity. Keep slot order for the committer."""
    if not rows:
        return ()
    space, cash = rows[0][-2:]
    quantities = [0] * len(rows)
    # Priority classes are emergency needs, productive tools or local
    # specialties, then ordinary cargo. Ties stay in catalog order.
    order = sorted(range(len(rows)), key=lambda i: (-rows[i][3], -rows[i][1]*rows[i][2]))
    for i in order:
        available, needed, price, _, _, _ = rows[i]
        n = min(available, needed, space, cash // price)
        quantities[i] = n
        space -= n
        cash -= n * price
    return tuple(quantities)


def calculate(mode, rows):
    if mode == HANDLING:
        from .cargo_rules import freight
        return freight(rows)
    if mode == MANIFEST:
        return manifest(rows)
    result = []
    for row in rows:
        if mode == BIDS:
            (stock, reserve, own_input, available, demand, ask, bid, capacity,
             budget, risk, toll, hours, hunger, home, relations) = row
            surplus = stock - max(reserve, own_input)
            missing = max(0, max(reserve, demand) - available)
            margin = bid - ask
            quantity = min(capacity, surplus // 2, budget // bid, missing)
            # Scarcity reallocates profitable orders. Money only changes hands
            # on delivery, at the actual market price at that time.
            if surplus <= 10 or margin <= 0 or surplus * margin <= 20 or quantity <= 0:
                result.extend((0, 0))
                continue
            benefit = quantity * margin * (100 - risk) // 100 - toll
            urgency = 100 + min(100, missing * 100 // max(1, reserve, demand)) + hunger
            affinity = 20 if home else relations // 5
            score = max(0, benefit) * (urgency + affinity) // (24 + hours)
            result.extend((quantity if score else 0, min(1000000000, score)))
        elif mode == EXPORT:
            # Compare the expected freight commission per ship-day. No
            # agreement is signed if the price spread cannot pay the voyage.
            spare, shortage, slots, ask, bid, funds, minutes, urgency = row
            n = min(spare, shortage, slots, funds // bid)
            margin = (bid - ask) * n
            score = max(0, margin) * (100 + urgency) // (60 + minutes)
            result.extend((n if score else 0, min(1000000000, score)))
        elif mode == RESCUE:
            elapsed, storm, hull, helm, casualty, cargo, opened, towing = row
            drag = (28 + (100-casualty)//4 + cargo//3) if towing else 0
            speed = 96 + helm*2 - storm - (100-hull)//3 - drag
            held = not opened or storm >= (45 if towing else 55) or not hull
            result.extend((0 if held else elapsed*max(10, speed), int(held)))
        elif mode == SEAWATCH:
            # Three overlapping watches. The gale summons every healthy hand.
            role, hour, hp, hunger, thirst, rest, rank, storm, food, water = row
            duty = hp >= 15 and ((hour + 8*role) % 24 < 12 or storm >= 55)
            fatigue = min(100, rest + 1 + storm//25) if duty else max(0, rest-8)
            strain = (hunger//40 + thirst//35 + fatigue//40 + (100-hp)//25)
            power = max(0, 2 + rank - strain) if duty else 0
            wage = (3-role + rank//5) if duty and hour%4 == 0 else 0
            result.extend((int(duty), fatigue, int(hunger >= 35 and food),
                           int(thirst >= 30 and water), power, wage))
        elif mode == SAIL:
            # Work is in hundredths of a sailing minute. Keeping the fraction
            # makes six calm hours identical on hourly and offline boundaries.
            elapsed, storm, hull, skill, load, space, opened = row
            speed = 85 + skill*3 - storm - (100-hull)//3 - 15*load//space
            held = not opened or storm >= 55 or not hull
            result.extend((0 if held else elapsed*max(15, speed), int(held)))
        elif mode == FREIGHT:
            # A lighter must clear the shallowest leg with its entire load.
            requested, space, bulk, channel, integrity, storm, legs = row
            lift = space * min(100, channel * 20) * integrity * max(0, 100 - storm)
            units = min(requested, lift // (1000000 * bulk)) if storm < 55 else 0
            handling = legs * (6 + storm // 4 + (100 - integrity) // 5 + (units * bulk + 2) // 3)
            result.extend((units, handling if units else 0))
        elif mode == HARDSHIP:
            people, idle, families, short, distress, load = row
            # Shortfalls must persist for several days. Unfilled market work
            # can offset the push of unemployment but cannot erase hunger.
            idle_pressure = min(18, max(0, idle - load) * 45 // max(1, people))
            shortages = (short * 18 + distress // 10) // max(1, families)
            result.append(min(40, idle_pressure + shortages))
        elif mode == RIVALRY:
            contested, shortages, deliveries, tolls = row
            tension = min(7, contested * 2 + shortages + min(2, tolls // 20))
            result.append(min(4, deliveries) - tension)
        elif mode == WORKMANSHIP:
            rank, station, prosperity, guild, hunger, variation = row
            mark = 24 + rank*5 + station + prosperity//10 + guild + variation - hunger//6
            result.append(max(10, min(99 if rank >= 9 else 89, mark)))
        elif mode == RELIEF:
            spare, missing, capacity, cash, price, hunger, neighbors, danger, hours = row
            qty = min(spare, missing, capacity, cash//price)
            # Serious shortages on adjacent roads strengthen a regional appeal.
            priority = (100 + hunger + 15*min(4, neighbors)) * (100-danger)
            score = qty * priority // ((hours+6) * price)
            result.extend((qty, min(1000000000, score)))
        elif mode == CHARTER:
            capital, skill, influence, recent, strain = row
            # Access to capital matters up to the largest contract size.
            # Recent winners let capable competitors take the next charter.
            score = min(240, capital) + skill*12 + influence//2 - recent*45 - strain
            result.append(max(0, score))
        elif mode == SOURCING:
            stock, reserve, needed, price, ceiling, funds, space, priority, days = row
            units = min(max(0, stock-reserve), needed, funds//price, space) if price <= ceiling else 0
            # Protect planting seasons. Within a class, a long wait outweighs
            # a small discount. The committer checks shared budgets again.
            saving = max(0, ceiling-price)*100//ceiling
            score = priority*10000 + min(days, 30)*200 + saving + min(99, units)
            result.extend((units, score if units else 0))
        else:
            raise ValueError("unknown regional calculation")
    return tuple(result)


def open_road(state, route):
    a = state.settlements.get(route.origin)
    b = state.settlements.get(route.destination)
    if (not a or not b or a.uid == b.uid or route.capacity <= 0 or route.danger >= 90
            or a.quarantine_level >= 90 or b.quarantine_level >= 95):
        return False
    if route.physical_route_id:
        road = state.route_infrastructure.get(route.physical_route_id)
        if not road or road.blocked:
            return False
    return True


def inbound(state):
    orders = Counter()
    for c in state.caravans.values():
        if c.status == "traveling" and not c.returning:
            for item, qty in c.goods.items():
                orders[c.market_uid or c.destination, item] += qty
    from .fleet_state import manifest as ship_manifest
    for ship in getattr(state, "merchant_ships", {}).values():
        for item, qty in ship_manifest(state, ship).items():
            orders[ship.destination, item] += qty
    return orders


def requirements(economy, town):
    from worldseed.systems.industry import input_requirements
    need = dict(input_requirements(economy, town))
    # A short market competes for *substitutable* food, instead of requesting
    # a full population's ration of every ingredient.
    portions = sum(town.stocks.get(g, 0) for g in economy.foods)
    daily = economy._food_need_for_population(town.population)
    return need, max(0, daily * 2 - portions), max(0, portions - daily)


def bulk_orders(economy, busy, committed, minute=0):
    state = economy.state
    cargo = inbound(state)
    sending_food = Counter()
    for (uid, good), qty in cargo.items():
        if good in economy.foods:
            sending_food[uid] += qty
    needs = {}
    rows, quotes = [], []
    for route in state.trade_routes.values():
        if route.origin in busy or not open_road(state, route):
            continue
        a, b = state.settlements[route.origin], state.settlements[route.destination]
        budget = b.wealth - committed.get(b.uid, 0)
        if budget <= 0:
            continue
        for town in (a, b):
            if town.uid not in needs:
                needs[town.uid] = requirements(economy, town)
        own, _, spare = needs[a.uid]
        wanted, gap, _ = needs[b.uid]
        faction = state.factions.get(a.faction_id)
        relation = faction.relations.get(b.faction_id, 0) if faction else 0
        for good, stock in a.stocks.items():
            target = economy.targets.get(good, 30)
            if stock <= target + 10:
                continue
            food = good in economy.foods
            if food and (not spare or a.food_stress >= 40):
                continue
            bid = economy._import_price(b, good)
            demand = wanted.get(good, 0)
            keep = own.get(good, 0)
            if food:
                keep = max(keep, stock - spare)
                demand = max(demand, gap + b.stocks.get(good, 0)
                             - sending_food[b.uid] + cargo[b.uid, good])
            rows.append((stock, target, keep, b.stocks.get(good, 0) + cargo[b.uid, good],
                         demand, economy._import_price(a, good), bid, route.capacity, budget,
                         route.danger, route.toll_copper, route.travel_minutes // 60,
                         b.food_stress if food else 0, int(bool(faction and a.faction_id == b.faction_id)),
                         relation))
            quotes.append((route.uid, good, bid))
    # Price the actual load and transit time before choosing a winning road.
    from .water_freight import bulk, crossing
    legs, indices, loads = {}, [], []
    for i, (uid, good, _) in enumerate(quotes):
        route = state.trade_routes[uid]
        if uid not in legs:
            legs[uid] = crossing(economy, route, minute)
        if legs[uid]:
            indices.append(i)
            loads.append((route.capacity, route.capacity, bulk(economy.registry, good), *legs[uid]))
    if loads:
        result = economy.regional_calculation(FREIGHT, loads)
        for offset, i in enumerate(indices):
            capacity, delay = result[2*offset:2*offset+2]
            row = rows[i]
            rows[i] = (*row[:7], capacity, *row[8:11], row[11]+(delay+59)//60, *row[12:])
    result = economy.regional_calculation(BIDS, rows)
    offers = [(-result[2*i+1], uid, good, price, result[2*i], max(rows[i][1], rows[i][4]))
              for i, (uid, good, price) in enumerate(quotes) if result[2*i]]
    # An earlier win may have filled part of the same order or used the
    # buyer's cash. Recheck commitments before mutating the next source.
    for _, uid, good, price, units, target in sorted(offers):
        route = state.trade_routes[uid]
        if route.origin in busy:
            continue
        b = state.settlements[route.destination]
        qty = min(units, (b.wealth - committed.get(b.uid, 0)) // price,
                  target - b.stocks.get(good, 0) - cargo[b.uid, good])
        if good in economy.foods:
            # Other staples already awarded this round also fill the food gap.
            wanted, gap, _ = needs[b.uid]
            specific = max(economy.targets.get(good, 30), wanted.get(good, 0))
            qty = min(qty, max(specific - b.stocks.get(good, 0) - cargo[b.uid, good],
                               gap - sending_food[b.uid]))
        if qty > 0:
            if good in economy.foods:
                sending_food[b.uid] += qty
            busy.add(route.origin)
            committed[b.uid] += qty * price
            cargo[b.uid, good] += qty
            yield route, good, qty


def hardship(system, towns):
    from worldseed.systems.market_work import LOAD_PER_HOUR
    groups = defaultdict(list)
    for h in system.state.households.values():
        if h.member_uids:
            groups[h.settlement_id].append(h)
    rows = []
    for t in towns:
        group = groups[t.uid]
        rows.append((t.population, t.unemployment, len(group), sum(h.days_short >= 3 for h in group),
                     sum(h.hardship_score for h in group), t.market_load // LOAD_PER_HOUR if t.wealth else 0))
    return dict(zip((t.uid for t in towns), system.regional_calculation(HARDSHIP, rows)))


def competition(system, minute):
    """One claim per corridor, even on a two-way road. Only actual trade cools rivalry."""
    state = system.state
    seen = set()
    rows = defaultdict(lambda: [0, 0, 0, 0])
    for r in sorted(state.trade_routes.values(), key=lambda road: (not road.contested, road.uid)):
        a, b = state.settlements.get(r.origin), state.settlements.get(r.destination)
        if not a or not b or a.faction_id == b.faction_id or not a.faction_id or not b.faction_id:
            continue
        key = tuple(sorted((a.faction_id, b.faction_id)))
        road = r.physical_route_id or tuple(sorted((a.uid, b.uid)))
        if road not in seen:
            seen.add(road)
            rows[key][0] += int(r.contested)
            rows[key][1] += int(min(a.food_stress, b.food_stress) >= 40)
            rows[key][1] += int(min(a.border_pressure, b.border_pressure) >= 50 and
                                max(a.stocks.get('core:iron_ore', 0), b.stocks.get('core:iron_ore', 0)) < 5)
    for c in state.caravans.values():
        if (c.status != 'arrived' or c.returning or c.wealth <= 0
                or not minute - 30 * 1440 < c.arrive_minute <= minute):
            continue
        a, b = state.settlements.get(c.origin), state.settlements.get(c.destination)
        if a and b and (key := tuple(sorted((a.faction_id, b.faction_id)))) in rows:
            rows[key][2] += 1
            rows[key][3] += c.toll_paid
    return dict(zip(rows, system.regional_calculation(RIVALRY, rows.values())))

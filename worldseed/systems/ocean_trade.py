"""Daily charter market and hourly voyage settlement on the strategic sea graph."""
from collections import Counter, defaultdict

from . import shipyard, dock_work, ship_crews, crew_watch, sea_rescue
from .fleet_state import DECK_ROLES, HOLD, MAX_HOME, MAX_SHIPS
from .household_economy import record_work_trade
from .regional_markets import EXPORT, FREIGHT, SAIL, inbound, requirements
from .water_freight import bulk


def _weather(economy, minute, cell):
    weather = getattr(economy, "weather", None)
    if weather is None:
        return 0
    return min(100, max(0, int(weather.at(minute, *cell).get("storm_intensity", 0))))


def _open(economy, lane):
    towns = economy.state.settlements
    return (all(towns[uid].population > 0 and towns[uid].quarantine_level < 90
                for uid in (lane.origin, lane.destination))
            and economy.route_planner.ocean_open(lane))


def _offer(economy, lanes, pending, minute, hull, materials, finance=None):
    """Price a single hold at a time against live stock and prepaid orders."""
    towns = economy.state.settlements
    source = towns[lanes[0].origin]
    own, _, spare_food = requirements(economy, source)
    quotes, loads = [], []
    for lane in lanes:
        target = towns[lane.destination]
        storm = _weather(economy, minute, lane.cells[0])
        if storm >= 55 or target.wealth <= 0:
            continue
        buyer = finance(lane) if finance else None
        if finance and buyer is None:
            continue
        needs, gap, _ = requirements(economy, target)
        gap -= sum(pending[target.uid, g] for g in economy.foods)
        for item, stock in sorted(source.stocks.items()):
            if item not in economy.registry.items or item in ("core:copper_coin", "core:book"):
                continue
            reserve = economy.targets.get(item, 30)
            spare = stock - materials.get(item, 0) - max(reserve, own.get(item, 0))
            if spare <= 0:
                continue
            available = target.stocks.get(item, 0) + pending[target.uid, item]
            shortage = max(reserve, needs.get(item, 0)) - available
            urgency = 0
            if item in economy.foods:
                if source.food_stress >= 40:
                    continue
                spare = min(spare, spare_food)
                shortage = max(shortage, gap)
                urgency = target.food_stress
            if shortage <= 0 or spare <= 0:
                continue
            ask = economy._import_price(source, item)
            bid = economy._import_price(target, item)
            loads.append((min(spare, shortage), HOLD, bulk(economy.registry, item), lane.depth, hull, storm, 1))
            quotes.append((lane, item, buyer, spare, shortage, ask, bid, target.wealth, urgency))
    if not loads:
        return None
    capacity = economy.regional_calculation(FREIGHT, loads)
    bids = [(spare, shortage, capacity[2*i], ask, bid, funds, lane.travel_minutes + capacity[2*i+1], urgency)
            for i, (lane, _, _, spare, shortage, ask, bid, funds, urgency) in enumerate(quotes)]
    result = economy.regional_calculation(EXPORT, bids)
    i = max(range(len(bids)), key=lambda j: result[2*j+1])
    qty = result[2*i]
    if qty:
        lane, item, buyer, _, _, ask, bid, _, _ = quotes[i]
        return lane, buyer, item, qty, qty*bid, max(1, (bid-ask)*qty//3), capacity[2*i+1]


def _depart(economy, minute, ship, lane, pending, offer, *, yard_minutes=0, pool=None):
    state = economy.state
    handling = 0
    if offer:
        _, _, item, qty, ship.escrow, ship.commission, handling = offer
        state.settlements[lane.destination].wealth -= ship.escrow
        state.settlements[ship.port].stocks[item] -= qty
        ship.goods[item] = qty
        pending[lane.destination, item] += qty
        economy.freight._move(ship.goods, ship.port, ship.uid, minute)
    if ship.port == ship.home:
        # The charter already hired the captain. Fill remaining watches from
        # unassigned hands and keep the same crew for both legs of the voyage.
        modern = (getattr(getattr(economy, "world", None), "settlement_plan_version", 0) >= 21
                  or dock_work.site_at(economy, ship.home) is not None)
        home = state.settlements[ship.home]
        slots = min(len(DECK_ROLES), pool.capacity(home, ship)-1) if pool else len(DECK_ROLES)
        count = hire_crew(home, slots) if modern else 0
        dock_work.muster(economy, ship, count)
    ship.destination = lane.destination
    ship.lane = lane.uid
    ship.departed = ship.checked = minute
    ship.required = (lane.travel_minutes + handling)*100
    if dock_work.begin(economy, ship, "load"):
        ship.yard_minutes = yard_minutes
    else:
        economy.passing_ships.setdefault((*lane.cells[0], 0), ship.uid)
    if pool and ship.port == ship.home:
        pool.assign(ship,home,dock_work.site_at(economy,ship.home),minute)


def hire_crew(town, count):
    hired = min(count, town.labor_pool.get("general", 0))
    if hired:
        pool = town.labor_pool
        pool["general"] -= hired
        pool["sailor"] = pool.get("sailor", 0) + hired
        town.unemployment = pool["general"]
    return hired


def reserve_crews(state):
    counts = Counter()
    for ship in state.merchant_ships.values():
        if ship.destination or ship.port != ship.home:
            counts[ship.home] += 1 + len(ship.crew)
    return counts


def dispatch(economy, minute, merchants):
    state, planner = economy.state, economy.route_planner
    if not hasattr(planner, "ocean_lanes") or not (merchants or state.merchant_ships):
        return
    lanes = defaultdict(list)
    for lane in planner.ocean_lanes():
        if _open(economy, lane):
            lanes[lane.origin].append(lane)
    physical_crew = getattr(getattr(economy,"world",None),"settlement_plan_version",0) >= 21
    pool = ship_crews.HiringPool(economy,lanes) if physical_crew and lanes else None
    if pool:
        sea_rescue.dispatch(economy, minute, pool=pool)
    pending = inbound(state)
    fleet, owners = Counter(), Counter()
    for ship in sorted(state.merchant_ships.values(), key=lambda s: s.uid):
        fleet[ship.home] += 1
        owners[ship.owner_uid] += 1
        if ship.destination:
            continue
        home = state.settlements[ship.home]
        if ship.port != ship.home:
            # A new port may displace the old one in the nearest-neighbour
            # graph. The original reverse passage remains a valid way home.
            lane = planner.ocean_lane(ship.port, ship.home)
            if lane and _open(economy, lane) and _weather(economy, minute, lane.cells[0]) < 55:
                offer = _offer(economy, [lane], pending, minute, ship.condition, {})
                _depart(economy, minute, ship, lane, pending, offer)
            continue
        if ship.wages:
            crew_watch.settle(state,ship,minute)
        if (not lanes[home.uid] or not home.labor_pool.get("general") or ship.wages
                or pool and not pool.capacity(home, ship)):
            continue
        refit = ship.condition <= 50
        if refit:
            owner = state.npcs.get(ship.owner_uid, home)
            quote = shipyard.estimate(economy, home, repair=True)
            if not quote or quote[1] > owner.wealth:
                continue
            shipyard.finish(economy, minute, home, owner, quote, ship)
        offer = _offer(economy, lanes[home.uid], pending, minute, ship.condition, {})
        if offer and hire_crew(home, 1):
            _depart(economy, minute, ship, offer[0], pending, offer, yard_minutes=20 if refit else 0, pool=pool)

    # At most one launch per yard per day, only against a paying charter.
    for uid, routes in sorted(lanes.items()):
        if len(state.merchant_ships) >= MAX_SHIPS:
            break
        town = state.settlements[uid]
        if (not routes or fleet[uid] >= min(MAX_HOME, 1 + town.population//80)
                or town.labor_pool.get("general", 0) <= 0 or pool and not pool.capacity(town)):
            continue
        quote = shipyard.estimate(economy, town)
        if not quote:
            continue
        offer = _offer(economy, routes, pending, minute, 100, quote[0],
                       lambda lane: shipyard.investor(merchants, lane, quote[1], owners))
        if offer and hire_crew(town, 1):
            lane, owner = offer[:2]
            ship = shipyard.finish(economy, minute, town, owner, quote)
            owners[owner.uid] += 1
            _depart(economy, minute, ship, lane, pending, offer, yard_minutes=60, pool=pool)


def _dock(economy, ship, minute):
    state = economy.state
    target = state.settlements[ship.destination]
    if ship.goods:
        for item, qty in ship.goods.items():
            target.stocks[item] = target.stocks.get(item, 0) + qty
        economy.freight._move(ship.goods, ship.uid, target.uid, minute)
        state.settlements[ship.port].wealth += ship.escrow - ship.commission
        owner = state.npcs.get(ship.owner_uid)
        if owner and owner.alive:
            owner.wealth += ship.commission
            record_work_trade(state, owner, minute, "sale", ship.commission, ship.goods)
        else:
            state.settlements[ship.home].wealth += ship.commission
        # Only the settled exchange enters the same finite sorting queue
        # as local trade. A hold, a quote and an empty return create no work.
        economy.record_transaction(target.uid, "sea_import", target.uid, ship.port, minute=minute,
                                   copper_value=ship.escrow, requested=ship.goods)
        ship.deliveries += 1
        ship.fees += ship.commission
        economy.history.record("sea_trade", f"A merchant vessel unloaded at {target.name}.",
                               minute, target.region_x, target.region_y, [ship.uid, target.uid], salience=6)
    dock_work.landed(economy, ship, target, minute)
    ship.goods.clear()
    ship.escrow = ship.commission = ship.progress = ship.required = 0
    ship.port = target.uid
    ship.lane = ship.destination = ""
    ship.condition = max(1, ship.condition - 4)
    ship.helm_until = 0


def advance(economy, minute):
    boundary = minute // 60 * 60
    state, planner = economy.state, economy.route_planner
    underway, rows, storms = [], [], {}
    # Settle each ship's final watch before it reaches port. Waiting at an
    # overseas berth still costs provisions even on days without a return lane.
    passages = {}
    for ship in sorted(state.merchant_ships.values(), key=lambda s: s.uid):
        if not ship.destination or ship.checked >= boundary or ship.handling:
            continue
        lane = planner.ocean_lane(ship.port, ship.destination) if planner else None
        if lane and lane.uid == ship.lane and _open(economy, lane):
            passages[ship.uid] = lane
            cell = lane.cells[len(lane.cells)*ship.progress//ship.required]
            storms[ship.uid] = _weather(economy, boundary, cell)
    power = crew_watch.progress(economy, boundary, storms)
    if any(s.destination and s.checked < boundary for s in state.merchant_ships.values()):
        economy.passing_ships.clear()
    reserved = sea_rescue.advance(economy, boundary, passages, storms, power)
    for ship in sorted(state.merchant_ships.values(), key=lambda s: s.uid):
        if not ship.destination or ship.checked >= boundary or ship.uid in reserved:
            continue
        if ship.handling:
            phase = ship.handling
            ship.checked = boundary
            if dock_work.ready(economy, ship, boundary):
                if phase == "unload":
                    _dock(economy, ship, boundary)
                else:
                    ship.departed = boundary
            continue
        lane = passages.get(ship.uid)
        opened = lane is not None
        storm = storms.get(ship.uid,0)
        captain = state.npcs.get(ship.captain)
        owner = state.npcs.get(ship.owner_uid)
        skill = (captain.skills.get("hauling", 0) if captain else
                 owner.skills.get("trading", 0) if owner else 0)
        if ship.enlisted and storm >= 90:
            ship.condition = max(1, ship.condition - (3 + (storm-90)//3))
        helm = ship.helm_until >= boundary
        if ship.condition <= 20 or not (sea_rescue.fit(state, ship) or helm):
            opened = False
        skill = min(10, max(0, (power[ship.uid] if ship.enlisted else skill + len(ship.crew))
                            + (3 if helm else 0)))
        load = sum(bulk(economy.registry, g)*qty for g, qty in ship.goods.items())
        rows.append((boundary-ship.checked, storm, ship.condition, skill, load, HOLD, int(opened)))
        underway.append((ship, lane if opened else None))
    if rows:
        result = economy.regional_calculation(SAIL, rows)
        # Sample only a chart already used for this sailing tick. Presentation
        # must neither chart a lane nor expose cargo through remembered terrain.
        for i, (ship, lane) in enumerate(underway):
            ship.checked = boundary
            ship.progress += result[2*i]
            ship.held = bool(result[2*i+1])
            if ship.progress >= ship.required:
                if dock_work.begin(economy, ship, "unload"):
                    ship.progress = ship.required - 1
                else:
                    _dock(economy, ship, boundary)
            elif lane:
                x, y = lane.cells[len(lane.cells)*ship.progress//ship.required]
                economy.passing_ships.setdefault((x, y, 0), ship.uid)

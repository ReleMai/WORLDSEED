"""One committed relief vessel per casualty, returning along the same chart."""
from . import dock_work, ship_crews, shipyard
from .fleet_state import MAX_SHIPS, MAX_HOME
from .regional_markets import RESCUE


def fit(state, ship):
    return not ship.enlisted or any(state.npcs[uid].alive and state.npcs[uid].hp >= 15
                                    for uid in ship.enlisted.values())


def disabled(state, ship):
    return bool(ship.destination and not ship.handling and not ship.rescue_for
                and (ship.condition <= 20 or not fit(state, ship)))


def distance(ship, required):
    # Both charts run on the same surveyed cells, in opposite order on the
    # return passage. Hold handling delay belongs only to the freight hull.
    progress = ship.progress if ship.home == ship.port else ship.required - ship.progress
    return max(1, min(required - 1, progress * required // ship.required))


def dispatch(economy, minute, *, request="", pool=None):
    """The port may recall an idle ship or order a real new hull from its yard."""
    from .ocean_trade import _open, _weather, hire_crew
    state, planner = economy.state, economy.route_planner
    ships = sorted(state.merchant_ships.values(), key=lambda s: s.uid)
    covered = {v.rescue_for for v in ships if v.rescue_for}
    targets = [s for s in ships if disabled(state, s) and s.uid not in covered
               and (not request or s.uid == request)]
    if not targets:
        return "No unassisted vessel in distress."
    if pool is None:
        pool = ship_crews.HiringPool(economy, {s.home for s in targets})
    sent = set()
    for target in targets:
        home = state.settlements[target.home]
        if home.uid in sent or not home.labor_pool.get("general", 0):
            continue
        other = target.port if target.destination == target.home else target.destination
        lane = planner.ocean_lane(home.uid, other)
        if (not lane or lane.uid != target.lane or not _open(economy, lane)
                or _weather(economy, minute, lane.cells[0]) >= 55):
            continue
        local = [s for s in ships if s.home == home.uid]
        eligible = (s for s in local if not s.destination and s.port == home.uid
                    and s.condition > 50 and not s.wages and pool.capacity(home, s))
        boat = min(eligible, default=None, key=lambda s: (-s.condition,s.uid))
        commissioned = boat is None
        if commissioned:
            if (len(local) >= MAX_HOME or len(state.merchant_ships) >= MAX_SHIPS
                    or not pool.capacity(home)):
                continue
            quote = shipyard.estimate(economy, home)
            if not quote or home.wealth < quote[1]:
                continue
            boat = shipyard.finish(economy, minute, home, home, quote)
        slots = hire_crew(home, min(2, pool.capacity(home, boat)))
        dock_work.muster(economy, boat, slots-1)
        boat.rescue_for = target.uid
        boat.lane, boat.destination = lane.uid, other
        boat.required = max(2, lane.travel_minutes*100)
        boat.departed = boat.checked = minute
        site = dock_work.site_at(economy, home.uid)
        boat.handling = "load" if site else ""
        boat.yard_minutes = 60 if site and commissioned else 0
        pool.assign(boat, home, site, minute)
        target.held = True
        sent.add(home.uid)
        economy.history.record("sea_rescue", f"A relief vessel set out from {home.name}.",
                               minute, home.region_x, home.region_y, [boat.uid,target.uid,home.uid], salience=8)
    return "Relief crew mustered." if sent else "No available ship, crew, clear lane or funded yard."


def _land(economy, boat, victim, minute):
    from .ocean_trade import _dock
    state = economy.state
    home = state.settlements[boat.home]
    if victim.destination == home.uid:
        # A return cargo reached its contracted buyer. Respect local unloading.
        if dock_work.begin(economy, victim, "unload"):
            victim.progress = victim.required-1
        else:
            _dock(economy, victim, minute)
    else:
        # An outbound sale never reached its buyer. Refund the deposit, return
        # the exact goods including grades, and never credit a sales commission.
        buyer = state.settlements[victim.destination]
        buyer.wealth += victim.escrow
        for iid, count in victim.goods.items():
            home.stocks[iid] = home.stocks.get(iid,0) + count
        economy.freight._move(victim.goods, victim.uid, home.uid, minute)
        victim.goods.clear()
        victim.escrow = victim.commission = victim.progress = victim.required = 0
        victim.destination = victim.lane = ""
        dock_work.landed(economy, victim, home, minute)
    dock_work.landed(economy, boat, home, minute)
    boat.rescues += 1
    boat.condition = max(1, boat.condition-6)
    boat.rescue_for = boat.destination = boat.lane = ""
    boat.towing = boat.held = victim.held = False
    boat.progress = boat.required = boat.helm_until = victim.helm_until = 0
    economy.history.record("sea_rescue", f"A disabled ship was towed into {home.name}.",
                           minute, home.region_x, home.region_y, [boat.uid,victim.uid,home.uid], salience=12)


def advance(economy, boundary, passages, storms, power):
    state = economy.state
    reserved, rows, orders = set(), [], []
    for boat in sorted(state.merchant_ships.values(), key=lambda s:s.uid):
        if not boat.rescue_for:
            continue
        victim = state.merchant_ships[boat.rescue_for]
        reserved.add(victim.uid)
        if boat.checked >= boundary:
            continue
        victim.checked = boundary
        victim.held = True
        if boat.handling:
            continue
        lane = passages.get(boat.uid)
        helm = boat.helm_until >= boundary
        opened = lane and (fit(state,boat) or helm)
        rows.append((boundary-boat.checked, storms.get(boat.uid,0), boat.condition,
                     min(10,power[boat.uid]+(3 if helm else 0)), victim.condition,
                     sum(victim.goods.values()), int(bool(opened)), int(boat.towing)))
        orders.append((boat,victim,lane))
    if rows:
        results = economy.regional_calculation(RESCUE, rows)
        for i,(boat,victim,lane) in enumerate(orders):
            work,held = results[2*i:2*i+2]
            boat.checked,boat.held = boundary,bool(held)
            if held:
                continue
            if not boat.towing:
                stop = distance(victim,boat.required)
                boat.progress = min(stop,boat.progress+work)
                boat.towing = boat.progress == stop
            else:
                boat.progress = max(0,boat.progress-work)
                if not boat.progress:
                    _land(economy,boat,victim,boundary)
                    continue
                along = boat.progress*victim.required//boat.required
                victim.progress = min(victim.required-1,along if victim.port == victim.home
                                      else victim.required-along)
            cell = lane.cells[len(lane.cells)*boat.progress//boat.required]
            economy.passing_ships.setdefault((*cell,0),boat.uid)
    return reserved

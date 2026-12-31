"""Public accounts for a visited town. Names of unknown markets stay private."""
from worldseed.systems.civic_leagues import LEAGUES, founding_scale
from worldseed.systems.settlement_planner import settlement_rank_for_population


def _crew_lines(state, ship):
    from worldseed.systems.fleet_state import POSTS
    for role in POSTS:
        sailor = state.npcs.get(ship.enlisted.get(role))
        if not sailor:
            continue
        identified = sailor.uid in state.introduced_npcs and sailor.uid in state.discovered_npcs
        label = f"{role.title()} {sailor.name}" if identified else role.title()
        if not sailor.alive:
            yield f"  {label}  ·  lost"
            continue
        if sailor.hp < 15:
            duty = "unfit for watch"
        elif not ship.destination and ship.port == ship.home:
            duty = "ashore"
        elif not sailor.tasks or sailor.tasks[0].get("kind") != "aboard":
            duty = "boarding"
        else:
            duty = "resting aboard" if sailor.routine_phase == "off_watch" else "on watch"
        needs = [name for name,n in (("hungry",sailor.hunger),("thirsty",sailor.thirst),
                                      ("exhausted",sailor.rest)) if n >= 65]
        status = ", ".join([duty, *needs])
        wages = ship.wages.get(sailor.uid,0)
        yield f"  {label}  ·  {status}  ·  {wages}c due"
        family = state.households.get(sailor.family_uid)
        if identified and family:
            yield f"    Seamanship {sailor.skills.get('seamanship',0)}  ·  Household of {len(family.member_uids)}"


def town_accounts(state, town, version=0):
    if (not getattr(town, "founding_population", 0) or town.uid not in state.visited_settlements
            or town.uid not in state.discovered_settlements):
        return []
    scale = founding_scale(town.is_capital, version) if getattr(town, "charter_faction_id", "") else 1
    rank = "Faction capital" if town.is_capital else settlement_rank_for_population(town.founding_population // scale).title()
    hands = town.labor_pool
    names = ", ".join(town.resource_specializations).capitalize()
    lines = [f"{rank}  ·  {town.population} residents  ·  {town.wealth:,}c",
             f"Housing for {town.housing_capacity}  ·  Watch strength {hands.get('guard',0)}",
             f"Local trades  ·  {names}" if names else ""]
    if town.buildings.get("town_wall"):
        lines.append("Stone ramparts" if town.is_capital or (rank == "Town" and town.founding_prosperity >= 70) else "Timber palisade")
    if town.council:
        lines.extend(("", "City council  ·  seats out of 100"))
        for key, seats in sorted(town.council.items(),key=lambda pair: (-pair[1],pair[0])):
            name, trades = LEAGUES[key]
            lines.append(f"{seats:2}   {name}  ·  {sum(hands.get(t,0) for t in trades)} workers")
        lines.append("Each month the council directs spare hands to the watch, workshops, trade and food supply.")
    known = set(state.discovered_settlements)
    ships = [s for s in state.merchant_ships.values() if s.home == town.uid]
    if ships:
        lines.extend(("", "Merchant fleet"))
        for ship in sorted(ships, key=lambda s: s.uid):
            owner = state.npcs.get(ship.owner_uid)
            title = "Town trust" if owner is None else "Private owner"
            if owner and owner.uid in state.discovered_npcs and owner.uid in state.introduced_npcs:
                title = owner.name
            port = ship.destination or ship.port
            name = state.settlements[port].name if port in known else "another port"
            status = f"Moored at {name}"
            if ship.rescue_for:
                status = ("Mustering relief crew" if ship.handling else
                          "Towing home" if ship.towing else "Bound for distressed vessel")
                if ship.held:
                    status += " · standing by"
            elif ship.handling:
                place = ship.port if ship.handling == "load" else ship.destination
                harbor = state.settlements[place].name if place in known else "another port"
                action = "Loading" if ship.handling == "load" else "Unloading"
                status = f"{action} at {harbor}"
                if ship.yard_minutes:
                    status = f"Fitting out at {harbor} ({ship.yard_minutes} min left)"
            elif ship.destination:
                action = "Holding for passage" if ship.held else "Under way"
                status = f"{action} to {name} ({ship.progress*100//ship.required}%)"
            elif ship.port == ship.home and ship.condition <= 50:
                status = "Needs a refit"
            if ship.rescues:
                status += f" · rescues {ship.rescues}"
            from worldseed.systems.sea_rescue import disabled
            if disabled(state, ship):
                status = "Distress · " + status
            lines.append(f"{title}  ·  hull {ship.condition}%  ·  {status}")
            if ship.enlisted:
                lines.extend(_crew_lines(state, ship))
            elif ship.captain:
                sailor = state.npcs.get(ship.captain)
                if sailor and sailor.uid in state.introduced_npcs and sailor.uid in state.discovered_npcs:
                    lines.append(f"  Captain {sailor.name}")
                else:
                    lines.append("  Local captain aboard")
            elif ship.pilot:
                lines.append(f"  Fleet pilot {ship.pilot}")
            from worldseed.systems.fleet_state import DECK_ROLES, manifest
            for role in DECK_ROLES:
                if not ship.enlisted and role in ship.crew:
                    lines.append(f"  {role.title()} {ship.crew[role]}")
            if cargo := manifest(state, ship):
                item, count = next(iter(cargo.items()))
                label = item.split(':')[-1].replace('_', ' ')
                where = f"({ship.handled} handled)" if ship.handling else "aboard"
                lines.append(f"  {count} {label} {where}  ·  {ship.escrow}c in escrow")
            elif ship.destination:
                lines.append("  Returning empty")
            lines.append(f"  {ship.deliveries} deliveries  ·  {ship.fees}c freight earned")
    roads = [r for r in state.trade_routes.values()
             if r.origin == town.uid and r.destination in known and r.uid in state.discovered_routes]
    if roads:
        lines.extend(("", "Trading roads"))
        for route in sorted(roads, key=lambda r: r.uid):
            dest = state.settlements.get(route.destination)
            if dest:
                road = state.route_infrastructure.get(route.physical_route_id)
                status = "Closed" if route.capacity <= 0 or (road and road.blocked) else f"{route.travel_minutes//60}h by wagon"
                lines.append(f"{dest.name}  ·  {status}")
    pending = [o for o in state.freight_orders.values()
               if o.town_uid == town.uid and o.requester_uid == "player"]
    if pending:
        lines.append(f"Your freight · {len(pending)} orders · {sum(o.status=='ready' for o in pending)} ready")
    lines.extend(("", "Ask a wagon leader to source goods. Collect orders at Market → Freight."))
    return lines


def trade_outlook(economy, town):
    from worldseed.systems.industry import industry_lines
    from worldseed.systems.guilds import guild_lines
    portions = sum(town.stocks.get(good, 0) for good in economy.foods)
    daily = economy._food_need_for_population(town.population)
    short = max(0, daily*2 - portions)
    lines = [f"Market food   {portions} portions · {daily} per day · {short} short of two days",
             f"Food stress   {town.food_stress}/100 · {town.unemployment} seeking work"]
    return lines + guild_lines(economy.state, town) + industry_lines(economy, town)

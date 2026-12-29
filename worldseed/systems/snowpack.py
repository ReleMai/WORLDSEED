"""Recent snow is an integral of the saved world's weather, in centimetres."""
from .weather_exposure import precipitation_blocked


def depth(weather, minute, x, y):
    """Integrate partial fronts too. A rolling 36 h window bounds every query."""
    if not hasattr(weather, 'at') or minute <= 0:
        return 0
    start = max(0, minute - 2160)
    amount = 0
    # Visit recent fronts first. Once thaw/cold has erased any earlier
    # contribution we need no more samples. One unit is 1/120 cm.
    melt = 0
    while minute > start:
        t = max(start, ((minute - 1) // 120) * 120)
        w = weather.at(t, x, y)
        if 'temp_c' not in w:
            break
        snow = w.get('snow', 0)
        if snow:
            fresh = (minute - t) * snow
            amount += max(0, fresh - melt)
            melt = max(0, melt - fresh)
        else:
            melt += (minute - t) * (1 + max(0, w['temp_c']) + w.get('rain', 0))
        if amount >= 7200 or melt >= (t-start)*10:
            break
        minute = t
    return min(60, int(amount // 120))


def underfoot(sim, pos, minute):
    if precipitation_blocked(sim.state, (pos.x,pos.y,pos.z)):
        return 0
    return depth(getattr(getattr(sim,'environment',None),'weather',None), minute, pos.x, pos.y)


def effort(sim, pos):
    if not hasattr(sim, "environment"):
        return 0
    cm = underfoot(sim, pos, sim.clock.minute)
    if cm < 5:
        return 0
    protection = 0
    for slot, iid in sim.state.player_equipment.items():
        item = sim.registry.items.get(iid)
        if item:
            protection += item.insulation
            if slot in ('legs', 'feet', 'left_foot', 'right_foot') or 'boot' in iid:
                protection += 6
    return min(55, max(0, cm * 2 - protection * 2))


def snowbound(weather, row, route, minute):
    """Use the same directed leg as the freight projection, even off camera."""
    if not weather or not route.waypoints:
        return False
    from .caravan_routes import STOP_MINUTES, travel_elapsed
    duration = max(1, row.arrive_minute-row.depart_minute-row.held_minutes-2*STOP_MINUTES)
    elapsed = max(0, travel_elapsed(row,minute)-STOP_MINUTES)
    leg = min(len(route.waypoints)-1, elapsed*len(route.waypoints)//duration)
    try:
        rx, ry = map(int, route.waypoints[leg].split(','))
    except (AttributeError, ValueError):
        return False  # Legacy routes without a regional projection.
    x, y = rx*512+256, ry*512+256
    w = weather.at(minute, x, y)
    return (w.get('snow',0) >= 5 and (w.get('kind') == 'storm' or w.get('wind_speed',0) >= 65)
            and depth(weather,minute,x,y) >= 8)

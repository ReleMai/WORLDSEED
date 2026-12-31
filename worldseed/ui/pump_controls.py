"""Read-only Action Hub controls for the shaft underfoot."""
from worldseed.sim.commands import MinePumpCommand
from worldseed.systems.mine_crews import leased
from worldseed.systems.mine_pumps import HOPPER, SIDES, outlet_space
from worldseed.systems.state import pos_key

from .session import RouteState
from .widgets import select_menu


def _status(state, pump):
    if not pump.enabled:
        return "Off"
    if not pump.condition:
        return "Needs repair"
    if not pump.fuel:
        return "Needs fuel"
    dx, dy = SIDES[pump.direction]
    space = outlet_space(state, pos_key(pump.x + dx, pump.y + dy, 0), pump.channel)
    if space < 0:
        return "Check outlet"
    if not space:
        return "Outlet full"
    if pump.fuel < 6 and not pump.last_lift:
        return "Low fuel"
    return "On" if pump.last_lift else "Standby"


def choose_pump(ctx, term, nav):
    sim = ctx.sim
    p = sim.player_pos
    depth = nav.depth
    page = nav.push(RouteState("mine-pump", "Coal pump"))
    try:
        while True:
            if p.z or sim.interiors.player_presence():
                select_menu(term, page.title, [("back", "Back")], state=page,
                            subtitle="Stand on a surface shaft to use a pump.")
                return
            pump = sim.state.mine_pumps.get(pos_key(p.x, p.y, 0))
            names = ("North", "East", "South", "West")
            rows = []
            commands = {}
            if pump:
                outlet = names[pump.direction] + (" ditch" if pump.channel else " ground")
                page.title = f"Coal pump · {outlet} · {_status(sim.state, pump)}"
                subtitle = f"Last lift {pump.last_lift} · Total {pump.lifted} water"
                rows.extend([
                    ("switch", "Stop pump" if pump.enabled else "Start pump"),
                    ("refuel", f"Feed 1 coal · Steam {pump.fuel}/{HOPPER}"),
                    ("service", f"Repair · 1 iron bloom + 1 cordage · {pump.condition}%"),
                ])
            else:
                subtitle = "4 wood + 2 iron blooms + 2 cordage + 1 coal"
            if pump:
                busy = leased(sim.state, pump, sim.state.clock_minute)
                status = "Crew en route" if busy else "Local crew" if pump.automatic else "Manual care"
                rows.append(("crew", f"{status} · {pump.visits} visits · "
                            + ("Switch to manual" if pump.automatic else "Allow local miners")))
            operation = "redirect" if pump else "install"
            for i, (dx, dy) in enumerate(SIDES):
                channel = pos_key(p.x + dx, p.y + dy, 0) in sim.state.channels
                if pump and i == pump.direction and channel == pump.channel:
                    continue
                key = f"{operation}-{i}"
                target = "ditch" if channel else "ground"
                rows.append((key, f"{operation.title()} · {names[i]} to {target}"))
                commands[key] = MinePumpCommand(ctx.player_id, p.x, p.y, operation, i, channel)
            if pump:
                rows.append(("remove", "Dismantle pump…"))
            choice = select_menu(term, page.title, rows, subtitle=subtitle, state=page)
            if not choice:
                return
            if choice == "remove":
                confirm = nav.push(RouteState("remove-pump", "Dismantle pump?"))
                result = select_menu(term, confirm.title, [("keep", "Keep pump"), ("yes", "Dismantle")],
                                     subtitle="Recover 2 wood and 1 iron bloom. Fuel is lost.", state=confirm)
                nav.back()
                if result != "yes":
                    continue
            if choice in commands:
                return commands[choice]
            return MinePumpCommand(ctx.player_id, p.x, p.y, choice)
    finally:
        while nav.depth > depth:
            nav.back()

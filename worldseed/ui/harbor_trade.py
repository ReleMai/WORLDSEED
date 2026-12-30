"""A skiff uses the same retained two-sided counter as a stall."""
from worldseed.sim.commands import HarborTradeCommand
from worldseed.systems.harbor import berth, offers
from worldseed.systems.regional_markets import FREIGHT, calculate
from .counter_trade import browse_counter, choose_quantity
from .session import NavigationStack, RouteState


def open_harbor(ctx, term, back):
    sim = ctx.sim
    nav = NavigationStack(RouteState("buy", "Harbor freight"))
    while True:
        dock, error = berth(sim)
        if not dock:
            return error
        town = dock.town
        title = f"{town.name} · Skiff freight"
        sides = offers(sim, dock)
        if not any(sides.values()):
            return "No affordable cargo. Carry local shortages or bring copper to buy surplus."
        route = nav.current
        if route.route_id == "quantity":
            cmd = route.payload["draft"]
            offer = sides[cmd.buy].get(cmd.item_id)
            if not offer or town.uid != cmd.town_id or cmd.unit_price != offer[2]:
                return "The freight quote changed. Check the harbor again."
            mode = "buy" if cmd.buy else "sell"
            def total(n):
                return cmd.unit_price*n
            row = dock.load(sim.registry, cmd.item_id, offer[1])
            _, minutes = calculate(FREIGHT, [row])
            note = f"Up to {offer[1]} units · {minutes} min for a full load"
            count = choose_quantity(ctx, term, route, mode, title, note, cmd.item_id, offer[1], total)
            if count == "UI_REFRESH":
                continue
            nav.pop()
            if count is not None:
                sim.execute(HarborTradeCommand(ctx.player_id, town.uid, cmd.item_id,
                                               count, cmd.buy, cmd.unit_price))
                return sim.log[-1].message if sim.log else ""
            continue
        mode = route.route_id
        buying = mode == "buy"
        note = f"Current {dock.current} · Hull {dock.condition}% · Quantities include budget and safe load"
        choice = browse_counter(ctx, term, route, mode, title, note, sides[buying], sides[not buying])
        if choice is None:
            return back
        if choice in ("buy", "sell"):
            nav.replace(RouteState(choice, title, selected=route.payload.get("peer_index", 0)))
        elif choice != "UI_REFRESH":
            draft = HarborTradeCommand(ctx.player_id, town.uid, choice, 1, buying, sides[buying][choice][2])
            nav.push(RouteState("quantity", "Choose load", payload={"draft": draft}))

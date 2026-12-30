"""Browse a discovered market's freight ledger. Only confirmation returns a command."""
from worldseed.sim.commands import FreightOrderCommand
from worldseed.systems.caravan_customer import catalogue, charge, endpoints
from worldseed.systems.caravan_order_state import LIFETIME
from worldseed.systems.caravan_orders import ceiling
from .session import RouteState
from .widgets import select_menu


def _ledger(sim, town):
    for note in sim.state.freight_orders.values():
        if note.requester_uid != "player" or note.town_uid != town.uid:
            continue
        item = sim.registry.items.get(note.item_id)
        if not item:
            continue
        if note.status == "ready":
            remaining = max(0,note.received+LIFETIME-sim.clock.minute)
            status = f"Collect for {charge(note.paid)}c · {remaining//60} hours left"
        elif note.status == "open":
            status = "Seeking supplier · cancel"
        else:
            status = "On the road"
        yield note.uid, f"{item.name} × {note.quantity} · {status}"


def choose(ctx, term, nav, *, town=None, train_uid=""):
    sim = ctx.sim
    registry = sim.registry
    depth = nav.depth
    graphical = any(callable(getattr(term, name, None)) for name in ("present_menu","present_feature_menu"))
    if train_uid:
        nav.push(RouteState("delivery", "Choose a delivery market"))
    else:
        nav.push(RouteState("ledger", town.name+" · Freight", payload={"sid":town.uid}))
    try:
        while nav.depth > depth:
            route = nav.current
            step, data = route.route_id, route.payload
            sid = data.get("sid")
            destination = sim.state.settlements.get(sid)
            if step == "delivery":
                rows = [(uid,sim.state.settlements[uid].name) for uid in endpoints(sim,train_uid)]
                note = "Pick up at this market." if rows else "Ask the leader for directions first."
            elif step == "ledger":
                rows = [("new","Request goods on the next run"), *_ledger(sim, destination)]
                note = "Pay on collection. Requests and pickup holds each last 14 days."
            elif step == "catalogue":
                rows = [(iid, f"{registry.items[iid].name} · up to {charge(ceiling(registry,iid))}c each")
                        for iid in catalogue(sim, destination, train_uid)]
                note = "Suppliers can fill part of a request. Prices include the guild fee."
            elif step == "amount":
                item = data["item"]
                unit = charge(ceiling(registry,item))
                rows = [(str(n),f"{n} × {registry.items[item].name} · at most {n*unit}c")
                        for n in (1,3,6,12,24)]
                note = "Request only the amount you can afford on delivery."
            else:
                cmd = data["command"]
                label = registry.items[cmd.item_id].name
                action = {"post":"Request", "cancel":"Cancel request for", "collect":"Collect"}[cmd.action]
                rows = [("confirm", f"{action} {cmd.quantity} × {label}"), ("back","Back")]
                note = (f"{destination.name} · Pay at most {cmd.price*cmd.quantity}c on pickup."
                        if cmd.action == "post" else "No fee for cancellation." if cmd.action == "cancel"
                        else f"Pay {cmd.price}c now, including the guild fee.")
            answer = select_menu(term,route.title,rows or [("back","Back")],subtitle=note,state=route,
                                 presentation="order_review" if step == "review" and not graphical else "")
            if not answer or answer == "back" or answer not in dict(rows):
                nav.pop()
            elif step == "delivery":
                nav.push(RouteState("catalogue","Request a delivery", payload={"sid":answer}))
            elif step == "ledger" and answer == "new":
                nav.push(RouteState("catalogue","Order from a caravan", payload=data.copy()))
            elif step == "catalogue":
                nav.push(RouteState("amount","Choose amount",payload={**data,"item":answer}))
            elif step == "review":
                return cmd
            else:
                if step == "amount":
                    cmd = FreightOrderCommand(ctx.player_id,sid,"post",item,int(answer),unit,train_uid=train_uid)
                else:
                    row = sim.state.freight_orders.get(answer)
                    if not row or row.status not in ("open","ready"):
                        continue
                    ready = row.status == "ready"
                    cmd = FreightOrderCommand(ctx.player_id,sid,"collect" if ready else "cancel",
                                              row.item_id,row.quantity,charge(row.paid) if ready else 0,row.uid)
                nav.push(RouteState("review","Confirm freight order",payload={"command":cmd,"sid":sid}))
    finally:
        while nav.depth > depth:
            nav.pop()

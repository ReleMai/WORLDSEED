"""A quay and its deck share the same retained, observational action menu."""
from worldseed.sim.commands import ShipCommand
from worldseed.systems import ship_deck as deck, sea_rescue, dock_work
from worldseed.systems.fleet_state import manifest
from .session import RouteState


def title(ship):
    return ("Relief ship" if ship.rescue_for else "Merchant ship") + " " + ship.uid.split(":")[-1][-6:]


def actions(sim, target=None):
    result = []
    for ship in deck.nearby(sim):
        if target is not None:
            site = dock_work.site_at(sim.economy,deck.berth(ship))
            if not site or site.pier != target:
                continue
        suffix = " · deck duties" if sim.interiors.player_presence() else " · gangway"
        result.append(("vessel:" + ship.uid,title(ship)+suffix))
    return result


def status(sim, ship):
    tow = next((s for s in sim.state.merchant_ships.values() if s.rescue_for == ship.uid),None)
    if ship.handling:
        phase = "Loading" if ship.handling == "load" else "Unloading"
    elif not ship.destination:
        phase = "Berthed"
    elif tow:
        phase = "Under tow" if tow.towing else "Relief on the way"
    elif sea_rescue.disabled(sim.state,ship):
        phase = "In distress"
    else:
        course = "Towing home" if ship.towing else "Searching" if ship.rescue_for else "Underway"
        progress = (ship.required-ship.progress if ship.towing else ship.progress)
        total = max(1,ship.required)
        phase = f"{course} · {100*progress//total}% of lane"
        if ship.held:
            phase += " · held"
    return f"{phase} · Hull {ship.condition}%"


def rows(sim,ship):
    if not sim.interiors.player_presence():
        return [("board","Board at the gangway")]
    choices = []
    if deck.berth(ship):
        choices.append(("leave","Disembark at the stern"))
    elif sea_rescue.disabled(sim.state,ship) and not any(
            s.rescue_for == ship.uid for s in sim.state.merchant_ships.values()):
        choices.append(("signal","Signal home for a rescue ship"))
    choices.append(("watch","Wait until the next watch"))
    if not deck.berth(ship):
        choices.append(("helm","Take the helm · wheel at the bow"))
    if ship.condition < 80:
        choices.append(("patch","Patch hull · left hatch, 2 wood + 1 cordage"))
    if any(sim.state.npcs[n].hp < 50 for n in ship.enlisted.values()):
        choices.append(("treat","Tend wounded · crew bunks, 1 herbal tonic"))
    choices.append(("log","Read the crew and freight log"))
    return choices


def log(sim, ship):
    lines = [status(sim,ship), "", "WATCH"]
    for role,uid in ship.enlisted.items():
        sailor = sim.state.npcs[uid]
        known = uid in sim.state.introduced_npcs and uid in sim.state.discovered_npcs
        name = sailor.name if known else "Sailor"
        phase = (sailor.routine_phase or "ashore").replace("_"," ") if sailor.alive else "lost"
        lines.append(f"{role.title()} · {name} · {phase} · {sailor.hp} HP")
    if not ship.enlisted:
        lines.append("No signed crew")
    lines.extend(("", "FREIGHT"))
    cargo = manifest(sim.state,ship)
    for item,count in sorted(cargo.items()):
        lines.append(f"{count} × {sim.registry.items[item].name}")
    if not cargo:
        lines.append("Empty hold")
    lines += ["",f"Deliveries {ship.deliveries} · Rescues {ship.rescues}",
              "Head forward to help steer. Pass the mast on either side.",
              "A hard storm can halt travel. Wait for clear weather or signal home if disabled.",
              "The stern gangway opens only in port."]
    return "\n".join(lines)


def visit(ctx,term,nav,uid):
    from worldseed.app import _stack_menu, _stack_view
    sim = ctx.sim
    ship = sim.state.merchant_ships.get(uid)
    if not ship or not any(v.uid == uid for v in deck.nearby(sim)):
        return "That ship has left."
    depth = nav.depth
    nav.push(RouteState("vessel",title(ship)))
    try:
        while True:
            options = rows(sim,ship)
            choice = _stack_menu(term,nav,options,subtitle=status(sim,ship))
            if choice not in dict(options):
                return ""
            if choice == "log":
                nav.push(RouteState("deck-log","Ship log"))
                _stack_view(term,nav,log(sim,ship))
                continue
            # A foreign shore may need its first real region activation.
            loading = getattr(term, "present_loading", None)
            if (choice == "leave" and callable(loading) and deck.berth(ship)
                    and not dock_work.site_at(sim.economy,deck.berth(ship))):
                loading("Making landfall",0.1,"Preparing the port","ARRIVAL")
                try:
                    return sim.execute(ShipCommand(sim.player_id,uid,choice)).chat_reply
                finally:
                    loading("Making landfall",1.0,"","ARRIVAL")
            return sim.execute(ShipCommand(sim.player_id,uid,choice)).chat_reply
    finally:
        while nav.depth > depth:
            nav.back()

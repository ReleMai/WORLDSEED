"""The same physical-load actions serve the Action Hub and both hotbar hands."""
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.sim.commands import CargoCommand, ClearReadyWeaponCommand, UnequipCommand
from worldseed.systems import hauling
from worldseed.systems.cargo_rules import limit, measure
from worldseed.systems.cargo_state import ground, held, loads, pulling, slots, SIZES, WAGON_SLOTS
from worldseed.systems.gear_slots import in_hand
from worldseed.systems.caravan_trade import visible_caravans
from worldseed.systems.state import pos_key
from worldseed.systems.water_pails import EMPTY, FULL
from .session import NavigationStack, RouteState
from .widgets import select_menu

DIRECTIONS = (("Here",0,0), ("North",0,-1), ("East",1,0), ("South",0,1), ("West",-1,0))


def _contents(sim, load):
    grams, _ = measure(sim.registry, load)
    from worldseed.systems.meal_quality import suffix
    text = ", ".join(f"{n} {sim.registry.items[i].name}{suffix(sim.state, load.uid, i)}" for i,n in load.items.items()
                     if i in sim.registry.items) or "empty"
    return f"{load.kind.title()} · {grams/1000:g} kg · {text}"


def _transfer(ctx, term, nav, load, op):
    from .counter_trade import choose_quantity
    sim, reg = ctx.sim, ctx.sim.registry
    inv = sim.entities.get(ctx.player_id, Inventory)
    items = inv.items if op == "pack" else load.items
    page = nav.push(RouteState("cargo-items", f"{op.title()} · {load.kind}"))
    try:
        while True:
            rows = [(i, f"{reg.items[i].name} × {n}") for i,n in sorted(items.items())
                    if i in reg.items and i != "core:book" and n > 0]
            iid = select_menu(term, page.title, rows or [("back","Back")], state=page,
                              subtitle=_contents(sim,load))
            if not iid or iid == "back":
                return
            pane = nav.push(RouteState("cargo-quantity", reg.items[iid].name))
            try:
                while True:
                    cap = items.get(iid, 0)
                    note = _contents(sim,load)
                    if op == "pack":
                        # Inspection uses the Python quote without running any service.
                        from worldseed.systems.cargo_rules import freight
                        tare, weight, volume = SIZES[load.kind]
                        mass, space = measure(reg, load)
                        item = reg.items[iid]
                        def fit(strength):
                            return freight([(strength, mass, max(0,weight+tare-mass), max(0,volume-space),
                                             item.mass_g, item.volume_ml, cap)])[0]
                        lift = fit(sim.player_attribute("strength"))
                        cap = lift if load.holder == "player" else fit(20)
                        note = f"Fits {cap} · Add up to {lift} and still lift it"
                    amount = choose_quantity(ctx,term,pane,op,load.kind.title(),note,iid,cap,
                                             lambda n: f"{reg.items[iid].mass_g*n/1000:g} kg")
                    if amount == "UI_REFRESH":
                        continue
                    if amount:
                        return CargoCommand(ctx.player_id,op,load.uid,item=iid,count=amount)
                    break
            finally:
                nav.back()
    finally:
        nav.back()


def _directions(ctx, term, nav, op, uid=""):
    p = ctx.sim.player_pos
    page = nav.push(RouteState("freight-direction", op.title()+" where?"))
    try:
        v = select_menu(term, page.title, [(str(i),name) for i,(name,_,_) in enumerate(DIRECTIONS)],state=page)
        if v is not None:
            _,dx,dy = DIRECTIONS[int(v)]
            return CargoCommand(ctx.player_id,op,uid,x=p.x+dx,y=p.y+dy)
    finally:
        nav.back()


def placement(ctx, term):
    from .cargo_view import held_kind
    kind, uid = held_kind(ctx.sim.state)
    if uid and hasattr(term,"begin_homestead_placement"):
        term.begin_homestead_placement("core:freight")
        term._homestead_placement.update(cargo_uid=uid,kind=kind)
        return "Click a nearby tile to place. Esc or right-click cancels."


def _rows(ctx):
    sim = ctx.sim
    s, p = sim.state, sim.player_pos
    load = held(s)
    rows = []
    def add(label, value):
        rows.append((label, value))
    def cmd(op, uid="", **kwargs):
        return CargoCommand(ctx.player_id,op,uid,**kwargs)
    if load or s.carried_carcass:
        add("Place held load…", ("drop", load.uid if load else "carcass"))
    if in_hand(s):
        add("Stow "+sim.registry.items[in_hand(s)].name, ClearReadyWeaponCommand(ctx.player_id))
        if s.player_held_tool in (EMPTY, FULL):
            op = "fill" if s.player_held_tool == EMPTY else "pour"
            add(op.title()+" bucket…", (op,""))
    if s.player_equipment.get("offhand"):
        add("Stow shield", UnequipCommand(ctx.player_id,"offhand"))
    if cart := pulling(s):
        add("Park the cart",cmd("park",cart.uid))
    vehicles = []
    for v in s.carts.values():
        if not (hauling.near(p,v) and pos_key(v.x,v.y,v.z) in sim.visible_tiles_set):
            continue
        ox = s.draft_animals.get(v.draft_uid)
        if ox:
            from worldseed.systems.draft_care import report
            add(report(s,sim.registry,v),cmd("inspect_ox",v.uid))
        if v.owner == "player":
            label = f"Cart {v.uid.split(':')[-1]}"
            if not v.puller:
                add("Pull "+label,cmd("pull",v.uid))
                if not v.animal:
                    from worldseed.systems.draft_care import offers
                    for uid, price, text in offers(sim):
                        add(f"Hire for {label} · {text}",cmd("team",v.uid,target=uid,count=price))
                elif ox:
                    add(f"Feed {ox.name} one grain ration",cmd("feed_ox",v.uid))
                    add(f"Water {ox.name} from a bucket or clean water",cmd("water_ox",v.uid))
                    town = s.settlements.get(ox.settlement_id)
                    home = town.name if town and town.uid in s.visited_settlements else "the market"
                    add(f"Return {ox.name} at {home}",cmd("release_ox",v.uid))
            vehicles.append((label,v.uid,slots(v)))
    if not p.z and s.caravans:
        for wagon in visible_caravans(sim):
            if wagon.near and wagon.wagons:
                vehicles.append(("Caravan wagon",wagon.uid,WAGON_SLOTS * wagon.wagons))
    for name,uid,cap in vehicles:
        on_board = loads(s,uid)
        desc = f"{name} · {len(on_board)}/{cap} slots"
        if load:
            add("Load onto "+desc,cmd("load",load.uid,target=uid))
        for c in on_board:
            if c.owner == "player":
                add("Unload "+desc+" · "+_contents(sim,c),cmd("unload",c.uid,target=uid))
    if load or s.carried_carcass or pulling(s):
        return rows
    nearby = []
    for direction,dx,dy in DIRECTIONS:
        q = p.moved(dx,dy)
        if pos_key(q.x,q.y,q.z) not in sim.visible_tiles_set:
            continue
        for c in loads(s,ground(q)):
            if c.owner == "player":
                add(f"Lift · {direction} · "+_contents(sim,c),cmd("lift",c.uid))
                nearby.append(c)
    for c in nearby:
        if c.kind == "boulder":
            add("Chip with a held pick or hammer · "+_contents(sim,c),cmd("chip",c.uid))
            add("Run through ore crusher · "+_contents(sim,c),cmd("crush",c.uid))
        elif c.kind == "bundle":
            add("Untie harvest · "+_contents(sim,c),cmd("thresh",c.uid))
        else:
            add("Pack · "+_contents(sim,c),("pack",c.uid))
            if c.items:
                add("Unpack · "+_contents(sim,c),("unpack",c.uid))
            elif c.holder != "player":
                add("Dismantle empty "+c.kind,cmd("salvage",c.uid))
    for c in s.cargo.values():
        if c.owner=="player" and c.holder.startswith("depot:") and hauling.at_market(sim,c.holder[6:]):
            add("Collect wagon delivery · "+_contents(sim,c),cmd("claim",c.uid))
    for kind, cost in hauling.COST.items():
        parts = ", ".join(f"{n} {sim.registry.items[i].name}" for i,n in cost.items())
        add(f"Build {kind} · {parts}", cmd("build",kind))
    return rows


def open_cargo(ctx,term,nav=None):
    nav = nav or NavigationStack(RouteState("world","World"))
    depth = nav.depth
    page = nav.push(RouteState("cargo","Hands & cargo"))
    try:
        while True:
            rows = _rows(ctx)
            strength = ctx.sim.player_attribute("strength")
            choice = select_menu(term,page.title,[(str(i),text) for i,(text,_) in enumerate(rows)],
                                 state=page,subtitle=f"Lift {limit(strength)//1000} kg · Park to load · Right-click a hand to place")
            if choice is None:
                return
            action = rows[int(choice)][1]
            if isinstance(action,tuple):
                op,uid = action
                if op in ("pack","unpack"):
                    load = ctx.sim.state.cargo.get(uid)
                    if not load:
                        continue
                    action = _transfer(ctx,term,nav,load,op)
                else:
                    if op == "drop" and (message := placement(ctx,term)):
                        return message
                    action = _directions(ctx,term,nav,op,uid)
                if action is None:
                    continue
            return execute(ctx,term,action)
    finally:
        while nav.depth>depth:
            nav.back()


def execute(ctx,term,command):
    from .cargo_view import held_kind
    sim = ctx.sim
    before,uid = held_kind(sim.state)
    sim.execute(command)
    if (isinstance(command,CargoCommand) and command.op == "drop" and uid and not held_kind(sim.state)[1]
            and hasattr(term,"pg")):
        term._cargo_landing = (term.pg.time.get_ticks(),before,command.x,command.y,sim.player_pos.z)
        term._homestead_placement = None
    return sim.log[-1].message if sim.log else ""

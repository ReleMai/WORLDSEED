"""Commands for local custody changes. Every transfer has a single physical owner."""
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from .artifacts import available_inventory_quantity, transfer_inventory_metadata
from .cargo_state import (Cart, Cargo, MAX_CARTS, MAX_CARGO, SIZES, WAGON_SLOTS,
                          ground, held, loads, pulling, slots)
from .cargo_rules import measure
from .gear_slots import in_hand
from .regional_markets import HANDLING
from .state import pos_key
from . import draft_teams, stolen_goods

COST = {"crate": {"core:wood": 2, "core:plant_cordage": 1},
        "barrel": {"core:wood": 3, "core:iron_bloom": 1},
        "cart": {"core:wood": 6, "core:iron_bloom": 1, "core:plant_cordage": 2}}
PICKUPS = frozenset(("bundle", "boulder"))


def near(p, q):
    return p.z == q.z and abs(p.x-q.x)+abs(p.y-q.y) <= 1


def hands_busy(state):
    return bool(in_hand(state) or state.player_equipment.get("offhand")
                or state.carried_carcass or held(state) or pulling(state))


def free_place(sim, p):
    """Prepared-only geometry for hover. Confirming also checks access and occupancy."""
    if not near(sim.player_pos, p) or sim.interiors.player_presence():
        return False
    tile = sim.world.prepared_tile_at(p)
    key = pos_key(p.x, p.y, p.z)
    return bool(tile and tile.terrain.passable and key in sim.visible_tiles_set
                and "water" not in tile.terrain.tags and not loads(sim.state, ground(p))
                and key not in sim.state.structures and key not in sim.state.containers)


def can_place(sim, p):
    from .land_titles import player_work_allowed
    if not free_place(sim, p):
        return False
    return (sim.building.passable(p) and sim.settlement_physicalization.passable(p)
            and (not sim.resources.blocks_movement(p) or sim.settlement_physicalization.clears_natural_feature(p))
            and not sim.property_security.blocks_player(p)
            and (p.z != 0 or player_work_allowed(sim, p)))


def quote(sim, load, good="", count=0, *, lifting=True):
    mass, size = measure(sim.registry, load)
    tare, payload, volume = SIZES[load.kind]
    item = sim.registry.items.get(good)
    strength = sim.player_attribute("strength") if lifting else 20
    row = (strength, mass, max(0, payload+tare-mass), max(0, volume-size),
           item.mass_g if item else 1, item.volume_ml if item else 1, min(1000000, count))
    return sim.economy.regional_calculation(HANDLING, [row])


def speed(state, registry):
    """Fraction of walking speed. Never call a worker or mutate state on a frame."""
    from .cargo_rules import freight
    from .metabolism import attribute_penalty
    load = held(state)
    if load:
        mass = measure(registry, load)[0]
        strength = state.player_attributes.get("strength", 5) - attribute_penalty(state, "strength")
        return max(20, freight([(strength, mass, 0, 0, 1, 1, 0)])[1])/100
    if state.carried_carcass:
        return .4
    if cart := pulling(state):
        weight = draft_teams.mass(state, registry, cart) if cart.draft_uid else 0
        return draft_teams.pace(state, cart, weight)/100
    return 1.


def _owned(sim, uid):
    c = sim.state.cargo.get(uid)
    if c and c.owner == "player" and c.holder == "player":
        return c
    if c and c.owner == "player" and c.holder.startswith("ground:"):
        p = WorldPos(*map(int, c.holder[7:].split(",")))
        if near(p, sim.player_pos) and pos_key(p.x,p.y,p.z) in sim.visible_tiles_set:
            return c


def _construct(sim, inv, kind):
    s, p = sim.state, sim.player_pos
    if kind not in COST or not can_place(sim, p):
        return 0, "Stand on clear ground with room for a load."
    if kind == "cart":
        if p.z or len(s.carts) >= MAX_CARTS or any((v.x,v.y,v.z) == (p.x,p.y,p.z) for v in s.carts.values()):
            return 0, "There is no room for another cart here."
    elif len(s.cargo) >= MAX_CARGO:
        return 0, "Dismantle an unused container first."
    materials = COST[kind]
    for item, n in materials.items():
        if available_inventory_quantity(s, inv, item) - stolen_goods.count(s, item) < n:
            return 0, f"Need {n} unmarked {sim.registry.items[item].name}."
    for item, n in materials.items():
        inv.remove(item, n)
    sim.metallurgy.consume_inputs(materials)
    if kind == "cart":
        uid = s.uid("cart")
        s.carts[uid] = Cart(uid, p.x, p.y, p.z)
    else:
        uid = s.uid("cargo")
        s.cargo[uid] = Cargo(uid, kind, ground(p))
    return (45 if kind == "cart" else 12), f"Built a {kind} at your feet."


def _pack(sim, inv, c, cmd):
    s, iid, n = sim.state, cmd.item, cmd.count
    item = sim.registry.items.get(iid)
    if not item or type(n) is not int or n < 1 or c.kind in PICKUPS or iid == "core:book":
        return 0, "Choose loose goods and a positive quantity."
    amt = {iid:n}
    if cmd.op == "pack":
        available = available_inventory_quantity(s, inv, iid) - stolen_goods.count(s, iid)
        if iid == in_hand(s):
            available = min(available, inv.count(iid)-1)
        if n > available:
            return 0, "Set the item down or choose fewer unmarked goods."
        fit, _ = quote(sim, c, iid, n, lifting=c.holder == "player")
        if n > fit:
            return 0, f"Only {fit} more will fit within this weight and volume limit."
        inv.remove(iid, n)
        c.items[iid] = c.items.get(iid, 0)+n
        a, b = "player", c.uid
    else:
        if c.items.get(iid, 0) < n:
            return 0, "That quantity is no longer inside."
        from .pack_load import refusal
        if c.holder != "player" and (reason := refusal(sim, amt)):
            return 0, reason
        inv.add(iid, n)
        c.items[iid] -= n
        if not c.items[iid]:
            del c.items[iid]
        a, b = c.uid, "player"
    transfer_inventory_metadata(s, sim.registry, amt, a, b, sim.clock.minute, "Freight transfer")
    return 1, f"{cmd.op.title()}ed {n} {item.name}."


def _vehicle(sim, uid):
    cart = sim.state.carts.get(uid)
    if cart:
        if (cart.owner == "player" and near(sim.player_pos, cart)
                and pos_key(cart.x,cart.y,cart.z) in sim.visible_tiles_set):
            return slots(cart)
        return 0
    from .caravan_trade import visible_caravans
    wagon = next((v for v in visible_caravans(sim) if v.uid == uid and v.near and v.wagons), None)
    if wagon:
        return WAGON_SLOTS * wagon.wagons
    return 0


def _cart(sim, cart, op, target="", quote=0):
    s = sim.state
    if op in ("team", "feed_ox", "water_ox", "release_ox"):
        from .draft_care import handle
        return handle(sim, cart, op, target, quote)
    if op == "park" and cart.puller == "player":
        draft_teams.park(s, cart)
        return 1, "You park the cart."
    if op == "pull" and not cart.puller and not hands_busy(s):
        if cart.draft_uid and not draft_teams.pace(s, cart, draft_teams.mass(s, sim.registry, cart)):
            return 0, "Rest or tend the animal, or unload some freight."
        cart.puller = "player"
        return 1, "The cart will follow. Park it to free both hands."
    return 0, "Free both hands before taking the shafts."


def _finish(sim, inv, c, op):
    state = sim.state
    if c.holder == "player":
        return 0, "Put the load down before opening it."
    if c.kind == "bundle" and op == "thresh":
        minutes = 5
    elif c.kind == "boulder" and op in ("chip", "crush"):
        if op == "crush":
            if "core:ore_crusher" not in sim._player_station_ids():
                return 0, "Set the boulder beside an ore crusher."
            minutes = 5
        else:
            from .gear_slots import held_quality
            if max(held_quality(state, inv, sim.registry, k) for k in ("mine", "crush")) <= 0:
                return 0, "Hold a pick or crushing hammer to chip ore."
            minutes = 9 if in_hand(state) == "core:sledgehammer" else 18
        from .ore_quality import open_boulder
        count, result = open_boulder(sim, inv, c, op)
        return (minutes, f"Recovered {count} pieces of {result}.") if count else (0, result)
    else:
        return 0, "That processing step does not suit the load."
    from .pack_load import refusal
    if reason := refusal(sim, c.items):
        return 0, reason
    for iid, n in c.items.items():
        inv.add(iid, n)
    from . import stolen_goods
    stolen_goods.relocate(state, c.items, c.uid, "player")
    del state.cargo[c.uid]
    return minutes, f"Recovered {sum(c.items.values())} units from the {c.kind}."


def operate(sim, cmd):
    s, p = sim.state, sim.player_pos
    if cmd.actor != sim.player_id or sim.interiors.player_presence():
        return 0, "Handle freight outdoors or in a mine."
    inv = sim.entities.get(cmd.actor, Inventory)
    if cmd.op == "build":
        return _construct(sim, inv, cmd.uid)
    if cmd.op == "inspect_ox":
        from .draft_care import report
        cart = s.carts.get(cmd.uid)
        if (cart and cart.draft_uid and near(p, cart)
                and pos_key(cart.x, cart.y, cart.z) in sim.visible_tiles_set):
            return 0, report(s, sim.registry, cart)
        return 0, "Move next to a visible team."
    if cmd.op in ("pull","park","team","feed_ox","water_ox","release_ox"):
        if cmd.uid in s.carts and _vehicle(sim, cmd.uid):
            return _cart(sim, s.carts[cmd.uid], cmd.op, cmd.target, cmd.count)
        return 0, "Move next to your cart."
    if cmd.op in ("fill", "pour"):
        from .water_pails import transfer
        return transfer(sim, inv, cmd)
    if cmd.op == "drop" and cmd.uid == "carcass" and s.carried_carcass:
        return lower_body(sim, cmd)
    c = s.cargo.get(cmd.uid)
    if not c or c.owner != "player":
        return 0, "No personal load here."
    if cmd.op in ("load", "unload"):
        cap = _vehicle(sim, cmd.target)
        if not cap:
            return 0, "Stand next to your cart or a visible wagon."
        if cmd.op == "load":
            if c.holder != "player" or len(loads(s,cmd.target)) >= cap:
                return 0, "Hold the freight and check for a free vehicle slot."
            cart = s.carts.get(cmd.target)
            if cart and cart.draft_uid:
                weight = draft_teams.mass(s, sim.registry, cart) + measure(sim.registry, c)[0]
                if not draft_teams.pace(s, cart, weight):
                    return 0, "That load exceeds the animal's present pulling capacity."
            c.holder = cmd.target
            return 2, f"Loaded the {c.kind}. Both hands are free."
        if c.holder != cmd.target:
            return 0, "That vehicle no longer carries the load."
    elif cmd.op == "claim":
        if not c.holder.startswith("depot:") or not at_market(sim, c.holder[6:]):
            return 0, "Collect this freight at the destination market."
    elif not _owned(sim, c.uid):
        return 0, "Stand beside your freight."
    if cmd.op in ("lift", "unload", "claim"):
        if hands_busy(s):
            return 0, "Free both hands to lift cargo."
        if not quote(sim, c)[1]:
            return 0, "Too heavy for your strength. Unpack some of the load first."
        from .pack_load import player_load
        if reason := player_load(s,sim.registry,inv).refusal(measure(sim.registry,c)[0]):
            return 0, reason
        c.holder = "player"
        return 2, f"You lift the {c.kind} with both hands."
    if cmd.op in ("pack","unpack"):
        return _pack(sim, inv, c, cmd)
    if cmd.op == "drop" and c.holder == "player":
        q = WorldPos(cmd.x, cmd.y, p.z)
        if not can_place(sim, q):
            return 0, "Choose a clear nearby tile you can use."
        c.holder = ground(q)
        return 1, f"You lower the {c.kind}."
    if cmd.op == "salvage" and c.kind in COST and not c.items and c.holder != "player":
        from .pack_load import refusal
        if reason := refusal(sim, {"core:wood":1}):
            return 0, reason
        del s.cargo[c.uid]
        inv.add("core:wood", 1)
        return 4, "Recovered one timber."
    return _finish(sim, inv, c, cmd.op)


def at_market(sim, uid):
    town = sim.state.settlements.get(uid)
    if not town or sim.player_pos.z or uid not in sim.state.visited_settlements:
        return False
    if abs(town.x-sim.player_pos.x) + abs(town.y-sim.player_pos.y) > 256:
        return False
    return near(sim.player_pos, sim.npc_commerce.market_position(town))


def release_freight(state):
    for c in state.cargo.values():
        train = state.caravans.get(c.holder)
        if train and train.status != "traveling":
            c.holder = "depot:" + (train.origin if train.status == "lost" else train.destination)


def lower_body(sim, cmd):
    p = WorldPos(cmd.x, cmd.y, sim.player_pos.z)
    structure = sim.state.structures.get(pos_key(p.x, p.y, p.z))
    table = structure and structure.structure_id == "core:butcher_table" and structure.condition > 0
    if not (near(sim.player_pos, p) and pos_key(p.x,p.y,p.z) in sim.visible_tiles_set
            and (table or can_place(sim, p))):
        return 0, "Lower the carcass on nearby ground or a butcher table."
    sim.processing.set_down(p)
    return 1, "Carcass set on the butcher table." if table else "Carcass lowered."

def can_drop_yield(sim, iid, quantity, p):
    return (len(sim.state.cargo) < MAX_CARGO and not loads(sim.state, ground(p))
            and iid in sim.registry.items and quantity >= 1)


def bulky_yield(sim, kind, iid, quantity, p, *, grade=None):
    """Reserve an output on the actual harvest cell. A blocked drop stays loose."""
    state = sim.state
    if not can_drop_yield(sim, iid, quantity, p):
        return False
    uid = state.uid("cargo")
    state.cargo[uid] = Cargo(uid, kind, ground(p), {iid:quantity})
    if grade is not None:
        from .meal_quality import mark
        mark(state, uid, iid, quantity, grade)
    sim._message(f"A {kind} lies on the ground. Use Hands & cargo to move or process it.")
    return True


def blocked(state, cmd, registry):
    """Check grip at command commit too, including key bindings outside menus."""
    from worldseed.sim import commands as c
    carried = held(state) or state.carried_carcass
    cart = pulling(state)
    if not (carried or cart):
        return False
    if isinstance(cmd, c.ProcessCarcassCommand):
        return bool(cart or held(state)) or cmd.action == "carry" or cmd.carcass_uid != carried.uid
    if isinstance(cmd, c.PlayerJobCommand):
        return cmd.action == "work"
    if isinstance(cmd, c.EquipCommand):
        return getattr(registry.items.get(cmd.item_id), "equip_slot", "") == "offhand"
    if isinstance(cmd, c.CargoCommand):
        return cmd.op not in ("park","drop","load","inspect_ox")
    if isinstance(cmd, c.EnterInteriorCommand):
        return bool(cart or held(state))
    if isinstance(cmd, c.VerticalMoveCommand):
        return bool(cart)
    return isinstance(cmd, (c.HexTravelCommand, c.ReadyWeaponCommand, c.AttackCommand, c.RangedAttackCommand,
                            c.CraftCommand, c.GatherCommand, c.FishingCommand, c.BuildCommand, c.MinePumpCommand,
                            c.ExcavateShaftCommand, c.BailShaftCommand, c.TillCommand, c.DigChannelCommand,
                            c.HarvestCommand, c.PlantCommand, c.IrrigateCommand, c.DismantleCommand,
                            c.WeedCommand, c.ComponentCraftCommand, c.TacticalCommand))


def abandon(sim, p):
    """Leave physical loads in place before passing control to a successor."""
    state = sim.state
    if cart := pulling(state):
        draft_teams.park(state, cart)
    if load := held(state):
        for dx, dy in ((0,0), (1,0), (0,1), (-1,0), (0,-1)):
            spot = p.moved(dx,dy)
            if not loads(state, ground(spot)) and sim.world.tile_at(spot).terrain.passable:
                load.holder = ground(spot)
                return
        # Surrounded by other cargo. Unpack into the death pile.
        pack = sim.entities.get(sim.player_id, Inventory)
        for item, count in load.items.items():
            pack.add(item,count)
        transfer_inventory_metadata(state, sim.registry, load.items, load.uid, "player", sim.clock.minute,
                                    "Emergency unloading")
        del state.cargo[load.uid]

"""Player-built steam lifts. Water only moves from a connected sump to a fixed outlet."""
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory

from . import stolen_goods
from .artifacts import available_inventory_quantity
from .mine_water import SIDES
from .pump_state import COAL, HOPPER, MAX_PUMPS, MinePump
from .state import FluidCell, pos_key

PARTS = {"core:iron_bloom": 2, "core:wood": 4, "core:plant_cordage": 2, "core:coal": 1}
SERVICE = {"core:iron_bloom": 1, "core:plant_cordage": 1}


def lifts(rows):
    """Water, lift, room, steam, wear remaining, previous shared outlet, elapsed hours."""
    result = []
    for water, depth, room, fuel, life, previous, hours in rows:
        if previous >= 0:
            room = min(room, result[previous][3])
        rate = 120 // depth
        amount = min(water, room, fuel // depth, rate * min(life, hours))
        result.append((amount, amount * depth, (amount + rate - 1) // rate, room - amount))
    return result


def _pay(sim, cost):
    inv = sim.entities.get(sim.player_id, Inventory)
    for item, count in cost.items():
        available = available_inventory_quantity(sim.state, inv, item)
        if available - stolen_goods.count(sim.state, item) < count:
            return f"Need {count} unmarked {sim.registry.items[item].name}."
    for item, count in cost.items():
        inv.remove(item, count)
    sim.metallurgy.consume_inputs(cost)
    return ""


def _occupied(state, key):
    return any(key in table for table in (state.structures, state.containers, state.roofs, state.crops))


def _unsafe_water(state, key):
    cell = state.fluids.get(key)
    return cell is not None and (cell.contamination != 0 or cell.fluid != "water")


def operate(sim, cmd):
    from .land_titles import player_work_allowed
    pos, state = sim.player_pos, sim.state
    if (type(cmd.actor) is not int or cmd.actor != sim.player_id or sim.interiors.player_presence()
            or pos.z or type(cmd.x) is not int or type(cmd.y) is not int or (pos.x, pos.y) != (cmd.x, cmd.y)):
        return 0, "Stand outside at the selected surface shaft."
    key = pos_key(pos.x, pos.y, 0)
    pump = state.mine_pumps.get(key)
    action = cmd.operation
    if action in ("install", "redirect"):
        if (type(cmd.direction) is not int or cmd.direction not in range(4) or type(cmd.channel) is not bool
                or bool(pump) != (action == "redirect")):
            return 0, "Choose the pump and outlet again."
        if not pump and len(state.mine_pumps) >= MAX_PUMPS:
            return 0, "Dismantle an old rig before installing another."
        if any(_occupied(state, pos_key(p.x, p.y, p.z)) or "shaft" not in sim.world.tile_at(p).terrain.tags
               for p in (pos, pos.moved(0, 0, -1))):
            return 0, "Choose an open shaft with a connected underground landing."
        outlet = pos.moved(*SIDES[cmd.direction])
        target = pos_key(outlet.x, outlet.y, 0)
        tile = sim.world.tile_at(outlet).terrain
        piece = sim.settlement_physicalization.cell_at(outlet)
        if (not tile.passable or "shaft" in tile.tags or "water" in tile.tags
                or not sim.building.passable(outlet) or not player_work_allowed(sim, pos)
                or not player_work_allowed(sim, outlet) or _occupied(state, target)
                or _unsafe_water(state, target) or sim.resources.blocks_movement(outlet)
                or (piece and (piece.structure_piece_id or piece.fixture_piece_id or (
                    piece.ground_piece_id and not sim.settlement_physicalization.field_at(outlet))))):
            return 0, "Choose a clear, accessible outlet on land you can work."
        if (target in state.channels) != cmd.channel:
            return 0, "The outlet changed. Open the pump controls again."
        if pump:
            pump.direction, pump.channel = cmd.direction, cmd.channel
            return 10, "The discharge pipe now leads to the selected outlet."
        if error := _pay(sim, PARTS):
            return 0, error
        state.mine_pumps[key] = MinePump(pos.x, pos.y, cmd.direction, cmd.channel)
        return 45, "Steam pump installed. It lifts clean water hourly while fuel and outlet space last."
    if not pump:
        return 0, "There is no pump at this shaft."
    if action == "refuel":
        if HOPPER - pump.fuel < COAL:
            return 0, "The hopper cannot take another coal."
        if error := _pay(sim, {"core:coal": 1}):
            return 0, error
        pump.fuel += COAL
        return 5, f"Loaded one coal. Steam reserve {pump.fuel}/{HOPPER}."
    if action == "service":
        if pump.condition == 100:
            return 0, "The pump is already in full repair."
        if error := _pay(sim, SERVICE):
            return 0, error
        pump.condition = 100
        return 20, "Pump repaired for 100 working cycles."
    if action == "crew":
        pump.automatic = not pump.automatic
        if not pump.automatic:
            pump.crew_uid, pump.crew_until = "", 0
        return 1, ("Local miners may now service this rig." if pump.automatic else
                   "Pump crew dismissed. You maintain this rig.")
    if action == "switch":
        pump.enabled = not pump.enabled
        return 1, "Pump started." if pump.enabled else "Pump stopped."
    if action == "remove":
        del state.mine_pumps[key]
        inv = sim.entities.get(sim.player_id, Inventory)
        inv.add("core:wood", 2)
        inv.add("core:iron_bloom", 1)
        return 20, "Pump dismantled. Salvaged two wood and one iron bloom."
    return 0, "Choose a pump operation."


def outlet_space(state, key, channel):
    """Negative for a changed or obstructed target, zero for a full one."""
    if _occupied(state, key) or _unsafe_water(state, key) or channel != (key in state.channels):
        return -1
    if channel:
        return 100 - state.channels[key].water
    cell = state.fluids.get(key)
    # Preserve a safe margin under the 220-unit wading cutoff.
    return max(0, 180 - (cell.amount if cell else 0))


def _outlet(state, read, pump):
    p = WorldPos(pump.x, pump.y).moved(*SIDES[pump.direction])
    key = pos_key(p.x, p.y, 0)
    space = outlet_space(state, key, pump.channel)
    if space <= 0:
        return None
    terrain = read(p).terrain
    if not terrain.passable or {"water", "shaft"}.intersection(terrain.tags):
        return None
    return p, key, space


def _intake(state, read, mouth, claimed):
    """Follow unbroken ladders, taking the wettest accessible inlet on the first wet level."""
    checked = 0
    for depth in range(1, 7):
        candidates = []
        for dx, dy in ((0, 0), *SIDES):
            key = pos_key(mouth.x + dx, mouth.y + dy, -depth)
            cell = state.fluids.get(key)
            if (cell and cell.fluid == "water" and not cell.contamination and cell.amount > 0
                    and key not in claimed and key not in state.structures):
                candidates.append((cell.amount, key, WorldPos(mouth.x + dx, mouth.y + dy, -depth)))
        # A dry rig must not load terrain just because there is water somewhere in the world.
        if not candidates:
            continue
        for level in range(checked + 1, depth + 1):
            landing = mouth.moved(0, 0, -level)
            if (pos_key(landing.x, landing.y, landing.z) in state.structures
                    or "shaft" not in read(landing).terrain.tags):
                return
        checked = depth
        for amount, key, q in sorted(candidates, reverse=True):
            if read(q).terrain.passable:
                return amount, key, depth


def advance(env, hours=1):
    state, world = env.state, env.world
    if not state.mine_pumps or not world or hours <= 0:
        return
    hours = min(hours, 100)
    for pump in state.mine_pumps.values():
        pump.last_lift = 0
    if not state.fluids:
        return
    surface = world.surface_reader() if hasattr(world, "surface_reader") else world.tile_at
    cave = world.underground_reader() if hasattr(world, "underground_reader") else world.tile_at
    rows, work, outlets, claimed = [], [], {}, set()
    for key, pump in sorted(state.mine_pumps.items()):
        if not pump.enabled or not pump.fuel or not pump.condition or _occupied(state, key):
            continue
        mouth = WorldPos(pump.x, pump.y)
        source = _intake(state, cave, mouth, claimed)
        if not source or source[2] > pump.fuel or "shaft" not in surface(mouth).terrain.tags:
            continue
        target = _outlet(state, surface, pump)
        if not target:
            continue
        pos, dst, room = target
        amount, src, depth = source
        claimed.add(src)
        work.append((pump, src, dst, pos))
        rows.append((amount, depth, room, pump.fuel, pump.condition, outlets.get(dst, -1), hours))
        outlets[dst] = len(rows) - 1
    if not rows:
        return
    for (pump, src, dst, pos), (amount, fuel, wear, _) in zip(work, env._pump_lifts(rows)):
        if not amount:
            continue
        state.fluids[src].amount -= amount
        if not state.fluids[src].amount:
            del state.fluids[src]
        if pump.channel:
            state.channels[dst].water += amount
        else:
            if dst not in state.fluids:
                state.fluids[dst] = FluidCell(pos.x, pos.y, 0, "water", 0)
            state.fluids[dst].amount += amount
        pump.fuel -= fuel
        pump.condition -= wear
        pump.lifted += amount
        pump.last_lift = amount

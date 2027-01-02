"""The player sails their carried freight between reachable settlement piers."""
from collections import deque
from dataclasses import dataclass

from worldseed.entities.components import Inventory
from . import stolen_goods
from .artifacts import available_inventory_quantity, transfer_inventory_metadata
from .industry import material_plan
from .ports import SHIP, SIDES, MODULES
from .regional_markets import FREIGHT, calculate
from .water_freight import bulk

COIN = "core:copper_coin"
PIER = frozenset(sid for _, sid, _ in MODULES.values() if sid != SHIP)


@dataclass(frozen=True)
class Berth:
    town: object
    channel: int
    condition: int
    storm: int
    current: int

    def load(self, registry, item, quantity):
        # Cross-current leaves less room to manoeuvre at the pier.
        space = 48 - self.current * 24 // 100
        return quantity, space, bulk(registry, item), self.channel, self.condition, self.storm, 1


def _landing(sim, pos):
    """Walk from a fixed player pier to a known road over explored, prepared ground."""
    overlay = sim.settlement_physicalization
    queue = deque([(pos, 0)])
    seen = {pos}
    while queue:
        p, distance = queue.popleft()
        if distance == 24:
            continue
        for dx, dy in SIDES:
            q = p.moved(dx, dy)
            if q in seen:
                continue
            if not sim.is_discovered(q):
                continue
            tile = sim.world.prepared_tile_at(q)
            if tile is None:
                continue
            water = "water" in tile.terrain.tags
            if not distance and not water:
                # A shore tile beside the hull may still be reached via the pier.
                continue
            seen.add(q)
            if water:
                part = sim.building.structure_at(q)
                if (part and part.owner == "player" and part.condition > 0
                        and part.structure_id in PIER):
                    queue.append((q, distance+1))
                continue
            if (not tile.terrain.passable or not overlay.passable(q)
                    or not sim.environment.fluid_passable(q) or sim.property_security.blocks_player(q)):
                continue
            if not sim.building.passable(q):
                continue
            feature = sim.resources.prepared_feature_at(q)
            if (feature and feature.stage == "mature"
                    and sim.registry.resources[feature.feature_id].blocks_movement):
                continue
            cell = overlay.cell_at(q)
            if cell and cell.road_ids and cell.settlement_id in sim.state.discovered_settlements:
                town = sim.state.settlements.get(cell.settlement_id)
                if town and town.population > 0:
                    return town
            queue.append((q, distance+1))


def berth(sim):
    p = sim.player_pos
    ship = sim.building.structure_at(p)
    if (p.z or sim.interiors.player_presence() or not ship or ship.owner != "player"
            or ship.structure_id != SHIP or ship.condition <= 0):
        return None, "Stand aboard your skiff beside your pier or cargo crate."
    water = sim.fishing.prepared_region_at(p)
    if not water:
        return None, "The skiff needs navigable water."
    storm = int(sim.environment.weather.at(sim.clock.minute, p.x, p.y).get("storm_intensity", 0))
    if storm >= 55:
        return None, "The harbor is closed until the storm passes."
    town = _landing(sim, p)
    if not town:
        return None, "Moor beside a pier with an explored path to a known town road within 24 steps."
    if town.quarantine_level >= 90:
        return None, "Quarantine has closed this harbor."
    return Berth(town, 3 if water.depth == "shallow" else 5, ship.condition,
                 max(0, storm), min(100, max(0, water.current))), ""


def offers(sim, dock, *, solve=calculate):
    """Protect planned inputs. Display uses the pure reference, execution the active backend."""
    town, economy = dock.town, sim.economy
    inv = sim.entities.get(sim.player_id, Inventory)
    needs, _ = economy.industry.network(economy).plan(economy, town, material_plan)
    orders, rows = [], []
    ores = {iid for items in (inv.items, town.stocks) for iid in items if iid.endswith("_ore")}
    for item in sorted(economy.targets.keys() | needs.keys() | ores):
        if item in (COIN, "core:book") or item not in sim.registry.items:
            continue
        goal = max(needs.get(item, 0), economy.targets.get(item, 30 if item in ores else 0))
        balance = town.stocks.get(item, 0) - goal
        if not balance:
            continue
        buy = balance > 0
        price = economy.trade_price(town.uid, item, buy)
        if buy:
            if item in economy.foods and town.food_stress >= 40:
                continue
            count = min(balance, inv.count(COIN)//price)
        else:
            carried = available_inventory_quantity(sim.state, inv, item)
            if item == sim.state.player_readied_weapon:
                carried = min(carried, inv.count(item)-1)
            count = min(-balance, carried, town.wealth//price)
        if count > 0:
            orders.append((buy, item, price))
            rows.append(dock.load(sim.registry, item, count))
    loads = solve(FREIGHT, rows)
    sides = {True: {}, False: {}}
    for i, (buy, item, price) in enumerate(orders):
        limit = loads[2*i]
        if limit:
            sides[buy][item] = (sim.registry.items[item].name, limit, price)
    return sides


def trade(sim, cmd):
    if (type(cmd.quantity) is not int or cmd.quantity < 1 or type(cmd.unit_price) is not int
            or type(cmd.buy) is not bool or not isinstance(cmd.item_id, str)):
        return 0, "Choose a whole load and current price."
    dock, error = berth(sim)
    if not dock or dock.town.uid != cmd.town_id:
        return 0, error or "You are no longer at that harbor."
    town, item, qty = dock.town, cmd.item_id, cmd.quantity
    solve = sim.economy.regional_calculation
    offer = offers(sim, dock, solve=solve)[cmd.buy].get(item)
    if not offer or offer[1] < qty or offer[2] != cmd.unit_price:
        return 0, "The freight quote changed. Check stock, available copper and safe load."
    units, minutes = solve(FREIGHT, [dock.load(sim.registry, item, qty)])
    if units != qty:
        return 0, "This cargo exceeds the safe load."
    inv = sim.entities.get(sim.player_id, Inventory)
    total = qty * cmd.unit_price
    from .pack_load import trade_refusal
    if reason := trade_refusal(sim, item, qty, total, cmd.buy):
        return 0, reason
    if cmd.buy:
        inv.remove(COIN, total)
        inv.add(item, qty)
        source, target = town.uid, "player"
    else:
        if stolen_goods.refused(sim, inv, item, qty, town.uid, market=True):
            return 0, "The harbor recognizes stolen goods."
        inv.remove(item, qty)
        stolen_goods.sold(sim, item, qty, town.uid, market=True)
        inv.add(COIN, total)
        source, target = "player", town.uid
    town.stocks[item] = town.stocks.get(item, 0) + (-qty if cmd.buy else qty)
    town.wealth += total if cmd.buy else -total
    transfer_inventory_metadata(sim.state, sim.registry, {item: qty}, source, target,
                                sim.clock.minute, "Harbor freight")
    sim.economy.record_transaction(town.uid, "harbor_purchase" if cmd.buy else "harbor_sale",
        "player", town.uid, copper_value=total, minute=sim.clock.minute,
        offered={} if cmd.buy else {item: qty}, requested={item: qty} if cmd.buy else {})
    verb = "Loaded" if cmd.buy else "Unloaded"
    return minutes, f"{verb} {qty} {offer[0]} for {total} copper at {town.name} in {minutes} minutes."

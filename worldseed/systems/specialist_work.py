"""Specialist appointments perform local orders within the same hourly payroll."""
from dataclasses import dataclass

from worldseed.entities.components import Inventory
from . import contract_batches, cultivation, industry, land_titles, mine_crews, mine_pumps, shipyard, stolen_goods
from .artifacts import available_inventory_quantity
from .market_work import LOAD_PER_HOUR
from .state import pos_key

ROLES = {"shipyard": "shipwright", "mine_site": "pump engineer",
         "market": "freight handler", "barn": "field hand"}
CRAFT = {"mill", "workshop", "smithy", "bakery", "inn", "butcher", "weavery",
         "tannery", "brewery", "pottery", "mason_yard", "logging_camp"}
HINT = {
    "shipwright": "Repair a moored hull at 92% or below. Yard supplies and owner funds required.",
    "pump engineer": "Stand on a worn or low mine pump within 96 tiles. Bring coal, iron bloom and cordage.",
    "freight handler": "Sort four units of outstanding freight at the market.",
    "field hand": "Stand on a weedy or vermin-infested crop in this town's common fields.",
    "artisan": "One spare batch per day, assigned at midnight. Needs an open station and supplied store.",
}


def role(site):
    if site.function in CRAFT:
        return "artisan"
    return ROLES.get(site.function, "")


def _field(sim, town):
    p, physical = sim.player_pos, sim.settlement_physicalization
    field = physical.field_at(p)
    if (field and getattr(physical.cell_at(p), "settlement_id", "") == town.uid
            and land_titles._owner(town, field) == town.uid):
        return sim.state.crops.get(pos_key(p.x, p.y, p.z))


def _pump(sim, uid):
    p = sim.player_pos
    site = sim.settlement_physicalization.structure_by_id(uid)
    if (site and site.entrance and not p.z
            and abs(p.x-site.entrance[0])+abs(p.y-site.entrance[1]) <= mine_crews.REACH):
        return sim.state.mine_pumps.get(pos_key(p.x, p.y, 0))


def field_duty(sim, uid, job):
    if job.get("site") != uid or sim.interiors.player_presence():
        return False
    if job.get("specialty") == "field hand":
        return bool(_field(sim, sim.state.settlements[job["town"]]))
    if job.get("specialty") == "pump engineer":
        return bool(_pump(sim, uid))
    return False


@dataclass(frozen=True)
class Order:
    label: str
    identity: tuple
    payload: object = None
    reimbursement: int = 0


def _hull(sim, town, solve):
    quote = shipyard.estimate(sim.economy, town, repair=True)
    if not quote:
        return
    ships, rows = [], []
    for ship in sorted(sim.state.merchant_ships.values(), key=lambda s: s.uid):
        if ship.port != town.uid or ship.destination or ship.handling:
            continue
        owner = sim.state.npcs.get(ship.owner_uid) or sim.state.settlements.get(ship.owner_uid)
        if not owner or owner.wealth < quote[1] or not getattr(owner, "alive", True):
            continue
        ships.append((ship, owner))
        rows.extend((1, ship.condition, 0, 0, 0, 0, 1, 1))
    if not rows:
        return
    scores = solve(len(ships), rows)
    index = max(range(len(ships)), key=lambda i: scores[3*i+1])
    if scores[3*index] == 4:
        ship, owner = ships[index]
        return Order(f"Refit moored hull at {ship.condition}%", (ship.uid, ship.owner_uid), (ship, owner, quote))


def _rig(sim, town, site, solve):
    pump = _pump(sim, site.uid)
    if not pump or not pump.enabled or mine_crews.leased(sim.state, pump, sim.clock.minute):
        return
    inv = sim.entities.get(sim.player_id, Inventory)
    stocks = {iid: available_inventory_quantity(sim.state, inv, iid) - stolen_goods.count(sim.state, iid)
              for iid in (mine_crews.FUEL, mine_crews.IRON, mine_crews.CORD)}
    job, _, _ = solve(1, mine_crews.work_row(pump, 0, stocks))
    if job:
        materials = mine_crews.costs(job)
        repayment = sum(sim.economy.trade_price(town.uid, item, False)*qty for item, qty in materials.items())
        label = ("", "Load one coal", "Replace worn pump parts", "Repair and refuel")[job]
        return Order(f"{label} + {repayment}c materials", (pump.x, pump.y, job, repayment), (pump, job), repayment)


def quote(sim, board, town, *, preview):
    job = sim.state.player_employment
    if job["specialty"] != role(board.site):
        return
    solve = industry.maintenance if preview else sim.economy.industry.maintenance
    if job["specialty"] == "shipwright":
        return _hull(sim, town, solve)
    if job["specialty"] == "pump engineer":
        return _rig(sim, town, board.site, solve)
    if job["specialty"] == "field hand":
        crop = _field(sim, town)
        if not crop or not (crop.weeds or crop.vermin):
            return
        target = f"field:{crop.x}:{crop.y}:0"
        if any(r.target_uid == target and r.status in {"reserved", "active"}
               and r.expires_minute > sim.clock.minute for r in sim.state.activity_reservations.values()):
            return
        task = "trap" if crop.vermin else "weed"
        return Order("Trap vermin" if crop.vermin else "Pull weeds", (target, crop.planted_minute, task), (crop, task))
    if job["specialty"] == "freight handler" and town.market_load >= 2 * LOAD_PER_HOUR:
        return Order(f"Sort {2 * LOAD_PER_HOUR} freight units", (town.uid,))
    if job["specialty"] == "artisan" and board.foreman:
        batch = contract_batches.available(sim, town, board.site, sim.clock.minute)
        if batch:
            return Order(batch[0].name, (batch[0].id, batch[1].uid), batch)


def finish(sim, board, town, order):
    role_name = sim.state.player_employment["specialty"]
    if role_name == "shipwright":
        ship, owner, quote = order.payload
        shipyard.finish(sim.economy, sim.clock.minute, town, owner, quote, ship)
    elif role_name == "pump engineer":
        pump, job = order.payload
        materials = mine_crews.costs(job)
        if (not mine_crews.functional(sim.world, sim.state, pump)
                or mine_pumps._pay(sim, materials)):
            return False
        mine_crews.service(pump, job)
        town.wealth -= order.reimbursement
        sim.entities.get(sim.player_id, Inventory).add("core:copper_coin", order.reimbursement)
        sim.economy.record_transaction(town.uid, "pump_parts", town.uid, "player",
                                       copper_value=order.reimbursement, minute=sim.clock.minute,
                                       requested=materials)
    elif role_name == "field hand":
        return cultivation.clear_bed(*order.payload)
    elif role_name == "freight handler":
        town.market_load -= 2 * LOAD_PER_HOUR
    elif role_name == "artisan":
        return contract_batches.finish(sim, town, board, order.payload)
    else:
        return False
    return True

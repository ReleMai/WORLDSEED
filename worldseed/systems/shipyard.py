"""Cost and title for merchant hulls. All materials are already at the yard."""
from collections import Counter

from .crafting_ingredients import resolve_recipe_inputs
from .fleet_state import MerchantShip
from .household_economy import record_work_trade
from .ports import SHIP

CORD = "core:plant_cordage"


def estimate(economy, town, repair=False):
    goods = Counter({"core:wood": 2, CORD: 1} if repair else economy.registry.structures[SHIP].cost)
    missing = max(0, goods[CORD] - town.stocks.get(CORD, 0))
    if missing:
        # A shipwright can twist the missing rope from local fibre or bark.
        inputs = resolve_recipe_inputs(economy.registry.recipes[CORD], town.stocks, economy.registry, missing)
        if not inputs:
            return None
        goods[CORD] -= missing
        goods.update(inputs)
    if any(town.stocks.get(g, 0) < q for g, q in goods.items()):
        return None
    cost = (4 if repair else 12) + sum(q*economy._import_price(town, g) for g, q in goods.items())
    return +goods, cost


def investor(merchants, lane, price, holdings):
    # A merchant can finance work across a navigable strait without personally
    # joining the crew. Additional titles compete with first-time owners.
    candidates = (n for port in (lane.origin, lane.destination) for n in merchants.get(port, ())
                  if n.alive and n.hp > 0 and n.age >= 18 and not n.migration_uid and n.wealth >= price + 5)
    return min(candidates, default=None, key=lambda n: (
        holdings[n.uid], -n.skills.get("trading", 0), -n.wealth, n.uid))


def finish(economy, minute, town, buyer, quote, ship=None):
    goods, cost = quote
    for item, qty in goods.items():
        town.stocks[item] -= qty
    buyer.wealth -= cost
    town.wealth += cost
    state = economy.state
    from .meal_quality import move
    move(state, goods, town.uid)
    if buyer is not town:
        record_work_trade(state, buyer, minute, "ship_repair" if ship else "shipbuilding", cost, goods)
    if ship:
        ship.condition = 100
    else:
        uid = state.uid("ship")
        ship = MerchantShip(uid, buyer.uid, town.uid, town.uid)
        state.merchant_ships[uid] = ship
        economy.history.record("shipbuilding", f"A merchant vessel entered service at {town.name}.",
                               minute, town.region_x, town.region_y, [uid, town.uid, buyer.uid], salience=12)
    return ship

"""A berth binds an existing NPC's purse, stomach and family to a ship."""
from collections import Counter

from . import household_meals, npc_metabolism
from .household_economy import HouseholdEconomySystem, record_work_trade
from .physical_goods import SettlementPhysicalGoodsSystem
from .regional_markets import SEAWATCH
from .fleet_state import POSTS

WATER = "core:clean_water"
STAPLES = ("core:bread", "core:smoked_fish", "core:dried_meat", "core:cooked_meat",
           "core:beans", "core:turnip", "core:berries")


def sailing(npc):
    return bool(npc.tasks and npc.tasks[0].get("kind") == "aboard")


def unbilled(state, minute):
    """Aggregate household members afloat eat from their own packs as well."""
    count = Counter()
    for ship in state.merchant_ships.values():
        for uid in ship.enlisted.values():
            npc = state.npcs.get(uid)
            if npc and npc.alive and sailing(npc):
                family = state.households.get(npc.family_uid)
                if not family or family.last_consumed_minute != minute:
                    count[npc.settlement_id] += 1
    return count


def provision(economy, town, npc, minute):
    """Load at the quay. A poor harbor may send sailors out short of supplies."""
    goods = SettlementPhysicalGoodsSystem(economy.state, economy.registry)
    provisions = {}
    need = max(0, 4 - sum(npc.inventory.get(g, 0) for g in STAPLES))
    for item in (WATER, *STAPLES):
        want = max(0, 4 - npc.inventory.get(WATER, 0)) if item == WATER else need
        amount = min(want, max(0, town.stocks.get(item, 0)))
        if amount and (moved := goods.add_to_actor(npc, item, amount)):
            town.stocks[item] -= moved
            provisions[item] = moved
            if item != WATER:
                need -= moved
    if provisions:
        economy.freight._move(provisions, town.uid, npc.uid, minute)


def settle(state, ship, minute):
    """Pay actual earnings from the titleholder's purse. Unpaid balances persist."""
    payer = state.npcs.get(ship.owner_uid)
    if not payer or not payer.alive:
        payer = state.settlements[ship.home]
    for uid in sorted(ship.wages):
        npc = state.npcs.get(uid)
        if not npc or not npc.alive:
            household = state.households.get(npc.family_uid) if npc else None
            npc = next((state.npcs[u] for u in household.member_uids
                        if u in state.npcs and state.npcs[u].alive), None) if household else None
            if not npc:
                # No surviving claimant. No money has left the purse.
                del ship.wages[uid]
                continue
        if payer.uid == npc.uid:
            # A sailor who inherits the title owns their former claim as well.
            del ship.wages[uid]
            continue
        amount = min(ship.wages[uid], max(0, payer.wealth))
        if amount:
            payer.wealth -= amount
            npc.wealth += amount
            record_work_trade(state, npc, minute, "sea_wage", amount, {})
            if ship.owner_uid == payer.uid and payer.uid in state.npcs:
                record_work_trade(state, payer, minute, "crew_payroll", amount, {})
            ship.wages[uid] -= amount
        if not ship.wages[uid]:
            del ship.wages[uid]


def _rank(npc):
    return min(10, max(0, npc.skills.get("seamanship", npc.skills.get("hauling", 0)//2)))


def progress(economy, boundary, storms):
    """Batch one row per living sailor at the hourly transport boundary."""
    state = economy.state
    rows, hands = [], []
    crews = Counter()
    for ship in sorted(state.merchant_ships.values(), key=lambda v:v.uid):
        if not ship.enlisted or boundary <= ship.watch_minute:
            continue
        if not ship.destination and ship.port == ship.home:
            continue
        ship.watch_minute = boundary
        for i, role in enumerate(POSTS):
            npc = state.npcs.get(ship.enlisted.get(role))
            if not npc or not npc.alive or not sailing(npc):
                continue
            npc_metabolism.advance_hour(npc, boundary)
            food = any(q > 0 and key in economy.foods for key,q in npc.inventory.items())
            rows.append((i, (boundary//60)%24, max(0,min(100,npc.hp)), npc.hunger, npc.thirst,
                         npc.rest, _rank(npc), storms.get(ship.uid, 0), int(food),
                         int(npc.inventory.get(WATER, 0)>0)))
            hands.append((ship,npc))
    if not rows:
        return crews
    result = economy.regional_calculation(SEAWATCH, rows)
    homes = getattr(getattr(economy, "harbor_ai", None), "households", None)
    for i,(ship,npc) in enumerate(hands):
        duty, npc.rest, meal, drink, power, wage = result[6*i:6*i+6]
        npc.routine_phase = "on_watch" if duty else "off_watch"
        npc.goal = "work" if duty else "rest"
        if meal:
            if not homes:
                homes = HouseholdEconomySystem(state, economy.seed, economy.registry, economy)
            household_meals.serve_carried(homes, npc, boundary)
        if drink:
            npc.inventory[WATER] -= 1
            if not npc.inventory[WATER]:
                del npc.inventory[WATER]
            npc_metabolism.drink(npc, 35)
        if duty:
            body = npc_metabolism.body_for(npc)
            body["effort"] = min(3000, body["effort"] + 30)
            xp = npc.skill_xp.get("seamanship",0)+1
            if xp >= 12:
                npc.skills["seamanship"] = min(10, _rank(npc)+1)
                xp = 0
            npc.skill_xp["seamanship"] = xp
        if wage:
            ship.wages[npc.uid] = min(1000000, ship.wages.get(npc.uid,0)+wage)
        crews[ship.uid] += power
    return crews

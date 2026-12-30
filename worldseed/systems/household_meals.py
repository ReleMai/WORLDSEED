"""Physical meals for local residents, using the same pantry and market as production."""
from __future__ import annotations

from worldseed.systems import household_budget, meal_quality, npc_metabolism


def free_food(system, npc):
    """Do not eat cargo another household has already paid to have delivered."""
    for iid,qty in sorted(npc.inventory.items()):
        if qty<=0 or iid not in system.foods:
            continue
        reserved=sum(d.quantity for d in system.state.household_deliveries.values()
                     if d.carrier_uid==npc.uid and d.item_id==iid and d.status=="carried" and d.physical_cargo)
        if qty>reserved:
            yield iid, qty - reserved


def carried_food(system, npc):
    return next((iid for iid, _ in free_food(system, npc)), None)


def pantry_steps(system, npc, town, *, inside=False):
    """Only one reachable fixture can supply this walk to the table."""
    h = system.state.households[npc.family_uid]
    candidates = []
    access = system.storage_access
    for c in access.own_storages(npc, town):
        if c.property_id != npc.home_id or (inside and not c.interior_space_id):
            continue
        available = {iid: min(qty, access.goods.carry_fit(npc, iid))
                     for iid, qty in c.items.items() if qty > 0 and iid in system.foods}
        meal = npc_metabolism.select_meal(system.registry, npc, available)
        if meal:
            value = sum(npc_metabolism.food_value(system.registry.items[iid], npc.metabolism) * q
                        for iid, q in meal.items())
            recent = min(h.diet_mix.get(system._food_group(iid), 0) for iid in meal)
            candidates.append((-value, recent, c.uid, meal, c))
    for _, _, _, meal, c in sorted(candidates):
        steps = access.transfer_tasks(npc, c, "household_take_food", meal)
        if steps:
            return steps[1:] if inside else steps
    return []


def take_food(system, npc, town, task, minute):
    if not system.manages_meals(npc) or carried_food(system, npc):
        return False
    access = system.storage_access
    c = next((c for c in access.own_storages(npc, town)
              if c.uid == task.get("container_uid") and c.property_id == npc.home_id), None)
    if c is None or not access.in_reach(npc, c):
        return False
    available = {i: min(q, c.items.get(i, 0)) for i, q in task.get("items", {}).items()
                 if i in system.foods and q > 0}
    meal = npc_metabolism.select_meal(system.registry, npc, available)
    return bool(meal and access.goods.withdraw(npc, c, minute, items=meal, source_kind="household_meal"))


def _serve(system, npc, minute, meal, source, holder=None):
    h = system.state.households[npc.family_uid]
    macros = npc_metabolism.eat(npc, system.registry, meal, minute)
    owner = holder or npc.uid
    if owner in system.state.meal_grades:
        rated = [(quality, count) for item, qty in meal.items()
                 for quality, count in meal_quality.portions(system.state, owner, item, qty)]
    else:
        rated = ()
    if rated:
        # One serving, even if several small items were combined at the table.
        total = sum(meal.values())
        grade = 50 + sum((q-50)*count for q, count in rated) // total
        npc.hunger = max(0, min(100, npc.hunger - meal_quality.bonus(grade)))
        macros["meal_grade"] = grade
        meal_quality.move(system.state, meal, owner)
    system._ledger(h, minute, "meal", item=next(iter(meal)), items=meal,
                   member=npc.uid, source=source, **macros)


def serve_carried(system, npc, minute):
    meal = npc_metabolism.select_meal(system.registry, npc, dict(free_food(system, npc)))
    if not meal:
        return False
    for iid, qty in meal.items():
        npc.inventory[iid] -= qty
        if not npc.inventory[iid]:
            del npc.inventory[iid]
    _serve(system, npc, minute, meal, "pack")
    return True


def market_food(system,town):
    offers=((system.economy.trade_price(town.uid,iid,buy=True),iid)
            for iid in system.foods if town.stocks.get(iid,0)>0)
    return min(offers,default=(0,None))


def buy_meal(system,npc,town,minute):
    market=system.commerce.market_position(town)
    h=system.state.households[npc.family_uid]
    from worldseed.systems.npc_commerce import at_market
    if not at_market(system.state, getattr(system.commerce, "physicalization", None), npc, town, market):
        return False
    from .merchant_counters import quotes, settle
    counters = quotes(system.commerce, npc, town, system.foods)
    offers = household_budget.food_offers(system, town)
    if counters:
        offers = sorted([row for row in offers if row[1] not in counters] +
                        [(q[0][0], iid, -q[0][1]) for iid, q in counters.items()])
    if not offers:
        return False
    cash = system.household_wealth(h)
    # Leave a minimum fallback purchase for other hungry family members.
    others = sum(n.uid != npc.uid and n.hunger >= 60 for n in system._members(h))
    allowance = max(offers[0][0], cash - others * offers[0][0])
    prices = {iid: price for price, iid, _ in offers}
    meal = npc_metabolism.select_meal(system.registry, npc,
                                      {iid: qty for _, iid, qty in offers}, prices, min(cash, allowance))
    cost = sum(prices[iid] * qty for iid, qty in meal.items())
    if not meal or not system._debit(h, cost):
        return False
    if counters:
        payments = settle(system.commerce, town, npc, meal, counters, minute, serving=True)
    else:
        for iid, qty in meal.items():
            town.stocks[iid] -= qty
        town.wealth += cost
        payments = {town.uid: (dict(meal), cost)}
    h.total_spent += cost
    for seller, (order, amount) in payments.items():
        system.economy.record_transaction(town.uid, "npc_purchase", npc.uid, seller,
                                          copper_value=amount, minute=minute, requested=order)
    _serve(system, npc, minute, meal, "market", "serving:"+npc.uid if counters else town.uid)
    return True


def plan_distress_sale(system, npc, town, minute):
    """A hungry resident can raise cash by physically selling a spare possession."""
    h = system.state.households[npc.family_uid]
    if npc.age < 16 or town.wealth <= 0 or npc.tasks or not system.registry:
        return False
    if any(r.get("kind") == "distress_trip" and r["minute"] // 1440 == minute // 1440
           for r in h.ledger):
        return False
    price, _ = market_food(system, town)
    shortfall = price - system.household_wealth(h)
    if shortfall <= 0:
        return False
    # Never sell household essentials, tools, equipment, process inputs or seed
    # to relieve a temporary shortage. Preserve one of each household possession.
    protected = set(system.foods) | {"core:wood", "core:soap", "core:clean_water", "core:herbal_tonic"}
    protected.update(c.seed_item for c in system.registry.crops.values())
    for member in system._members(h):
        process = system.registry.settlement_processes.get(member.assigned_process_id)
        if process:
            protected.update(process.inputs)
    options = []
    for c in system.storage_access.own_storages(npc, town):
        if c.property_id != npc.home_id:
            continue
        for iid, qty in c.items.items():
            item = system.registry.items.get(iid)
            if (qty < 2 or iid in protected or not item or item.equip_slot or item.tool_qualities
                    or item.tool_power or item.weapon_damage):
                continue
            bid = system.economy.trade_price(town.uid, iid, buy=False)
            # Favor the smallest sale that covers one meal.
            options.append((max(0, shortfall - bid), bid, iid, c.uid, c))
    for _, _, iid, _, c in sorted(options):
        steps = system.commerce.plan_surplus(npc, town, [iid], minute, c, workshop=False)
        if not steps:
            continue
        for step in steps:
            if step.get("action") == "commerce_pickup":
                step["distress_sale"] = True
            if "items" in step:
                step["items"] = {iid: 1}
        npc.tasks = steps
        system._ledger(h, minute, "distress_trip", member=npc.uid, item=iid)
        return True
    return False

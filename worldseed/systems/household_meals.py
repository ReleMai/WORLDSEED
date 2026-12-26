"""Physical meals for local residents, using the same pantry and market as production."""
from __future__ import annotations

from worldseed.systems import household_budget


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


def pantry_steps(system,npc,town,*,inside=False):
    """Collect one item at the actual fixture. The actor still has to reach a seat."""
    h=system.state.households[npc.family_uid]
    candidates=[]
    access=system.storage_access
    for c in access.own_storages(npc,town):
        if c.property_id!=npc.home_id or (inside and not c.interior_space_id):
            continue
        for iid,qty in c.items.items():
            if qty>0 and iid in system.foods and access.goods.carry_fit(npc,iid)>0:
                candidates.append((h.diet_mix.get(system._food_group(iid),0),-qty,iid,c.uid,c))
    for _,_,iid,_,c in sorted(candidates):
        steps=access.transfer_tasks(npc,c,"household_take_food",{iid:1})
        if steps:
            return steps[1:] if inside else steps
    return []


def take_food(system,npc,town,task,minute):
    if not system.manages_meals(npc) or carried_food(system,npc):
        return False
    access=system.storage_access
    c=next((c for c in access.own_storages(npc,town)
            if c.uid==task.get("container_uid") and c.property_id==npc.home_id),None)
    iid=next(iter(task.get("items",{})),None)
    if c is None or iid not in system.foods or not access.in_reach(npc,c):
        return False
    return bool(access.goods.withdraw(npc,c,minute,items={iid:1},source_kind="household_meal"))


def _serve(system,npc,minute,iid,source):
    h=system.state.households[npc.family_uid]
    npc.hunger=max(0,npc.hunger-45)
    item = system.registry.items.get(iid) if system.registry else None
    macros = {key: getattr(item, key, 0) for key in ("calories", "protein", "carbs", "fat")}
    system._ledger(h,minute,"meal",item=iid,member=npc.uid,source=source,**macros)


def serve_carried(system,npc,minute):
    iid=carried_food(system,npc)
    if not iid:
        return False
    npc.inventory[iid]-=1
    if not npc.inventory[iid]:
        del npc.inventory[iid]
    _serve(system,npc,minute,iid,"pack")
    return True


def market_food(system,town):
    offers=((system.economy.trade_price(town.uid,iid,buy=True),iid)
            for iid in system.foods if town.stocks.get(iid,0)>0)
    return min(offers,default=(0,None))


def buy_meal(system,npc,town,minute):
    market=system.commerce.market_position(town)
    h=system.state.households[npc.family_uid]
    if (npc.uid in system.state.interior_actors or npc.z!=market.z
            or abs(npc.x-market.x)+abs(npc.y-market.y)>1):
        return False
    offers = household_budget.food_offers(system, town)
    if not offers:
        return False
    budget = household_budget.latest_budget(h)
    cash = system.household_wealth(h)
    secure = (budget and budget["status"] == "secure" and
              cash >= offers[0][0] * (2 * len(h.member_uids) + 2))
    iid = household_budget.food_choices(system, h, offers, comfortable=secure)[0]
    price = system.economy.trade_price(town.uid, iid, buy=True)
    if not system._debit(h,price):
        return False
    town.stocks[iid]-=1
    town.wealth+=price
    h.total_spent+=price
    system.economy.record_transaction(town.uid,"npc_purchase",npc.uid,town.uid,
                                      copper_value=price,minute=minute,requested={iid:1})
    _serve(system,npc,minute,iid,"market")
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

from __future__ import annotations

from collections import Counter
from worldseed.core.coords import WorldPos
from worldseed.systems import careers, household_budget, household_meals, meal_quality, npc_metabolism
from worldseed.systems.state import HouseholdDeliveryState, HouseholdState
from worldseed.systems.npc_schedule import schedule_at

FOODS=("core:bread","core:cooked_meat","core:smoked_fish","core:wheat","core:turnip","core:meat","core:dried_meat","core:beans","core:berries")
DAILY_WAGE={"farmer":6,"herder":6,"miner":9,"carpenter":8,"hunter":7,"smith":10,"merchant":8,"guard":7,"healer":9,"scholar":8,"priest":6}


def food_items(registry=None) -> tuple[str, ...]:
    """Include authored nutritious foods in the existing household food basket."""
    if registry is None:
        return FOODS
    extra=sorted(iid for iid,item in registry.items.items()
                 if iid not in FOODS and item.nutrition>0 and "food" in item.tags)
    return FOODS+tuple(extra)


def debit_purses(members, amount, preferred_uid=""):
    """Check all real purses before taking the first coin."""
    amount = max(0, int(amount))
    if sum(max(0,n.wealth) for n in members) < amount:
        return False
    for n in sorted(members,key=lambda n:(n.uid != preferred_uid,n.age<16,-n.wealth,n.uid)):
        take=min(amount,max(0,n.wealth))
        n.wealth-=take
        amount-=take
        if not amount:break
    return True


def record_work_trade(state, npc, minute, kind, amount, items):
    """Report settled trade in the family budget without paying a second time."""
    h=state.households.get(npc.family_uid)
    if h is None or npc.uid not in h.member_uids or amount<=0:
        return
    if kind in {"sale", "sea_wage", "rent_received", "guard_pay", "workshop_wage", "market_wage",
                "kin_support", "field_sale", "building_sale", "tavern_income", "dice_winnings"}:
        h.total_income+=amount
    else:
        h.total_spent+=amount
    h.ledger.append(dict(minute=minute,kind=kind,amount=amount,member=npc.uid,items=dict(items)))
    del h.ledger[:-80]


def address_targets(members, reserve_days, *, active):
    """Households can share money across homes. A pantry serves its own address."""
    count=len(members)
    per_day=count if active else max(1,(count+2)//3)
    targets={"food":per_day*reserve_days, "core:wood":max(1,(count+3)//4)*((reserve_days+1)//2),
             "core:soap":max(1,(count+3)//4),
             "core:herbal_tonic":int(any(n.hp<70 or n.infections for n in members))}
    if active:
        targets["core:clean_water"]=min(3,count)
    return targets

class HouseholdEconomySystem:
    """Material household economy over physical homes, cash, markets and hauling.

    Named residents are exact actors. Goods bought by their household leave the
    settlement market immediately, exist as persistent cargo while hauled, and
    only become household stock when delivered into real home storage.
    """
    def __init__(self,state,seed:bytes,registry=None,economy=None):
        self.state=state;self.seed=seed;self.registry=registry;self.economy=economy;self.physicalization=None
        self.storage_access=None;self.commerce=None;self.active_carrier=None
        self.foods=food_items(registry)
        self._food_ids=frozenset(self.foods)
        self._daily_stores=None

    def attach_physicalization(self,physicalization)->None:self.physicalization=physicalization

    def sync(self,settlement_id:str|None=None):
        groups={}
        for npc in self.state.npcs.values():
            if not npc.alive or npc.migration_uid or not npc.family_uid or (settlement_id and npc.settlement_id!=settlement_id):continue
            groups.setdefault(npc.family_uid,[]).append(npc)
        home_storage = {}
        for store in self.state.containers.values():
            if store.kind == "property":
                home_storage.setdefault(store.property_id, []).append(store.uid)
        for uid,members in groups.items():
            members.sort(key=lambda n:n.uid);town=members[0].settlement_id
            h=self.state.households.get(uid)
            if h is None:h=HouseholdState(uid,town);self.state.households[uid]=h
            h.settlement_id=town;h.member_uids=[n.uid for n in members]
            homes={n.home_id for n in members if n.home_id}
            h.home_id=min(homes,default="")
            h.storage_uids=sorted(key for home in homes for key in home_storage.get(home, ()))
            h.logistics_mode="exact" if h.storage_uids else "aggregate"
        return tuple(self.state.households[k] for k in sorted(groups))

    def _members(self,h):return [self.state.npcs[u] for u in h.member_uids if u in self.state.npcs and self.state.npcs[u].alive]
    def _containers(self,h):
        if not h.storage_uids:
            return []
        by_uid = self._daily_stores
        if by_uid is None:
            by_uid = {c.uid:c for c in self.state.containers.values()}
        return [by_uid[u] for u in h.storage_uids if u in by_uid]
    def household_wealth(self,h)->int:return sum(max(0,int(n.wealth)) for n in self._members(h))

    def _ledger(self,h,minute:int,kind:str,**data)->None:
        h.ledger.append({"minute":int(minute),"kind":str(kind),**data});h.ledger=h.ledger[-80:]

    def _debit(self,h,amount:int)->bool:
        return debit_purses(self._members(h),amount)

    def _credit(self,h,amount:int,preferred_uid:str="")->None:
        amount=max(0,int(amount));members=self._members(h)
        if not members or amount<=0:return
        target=next((n for n in members if n.uid==preferred_uid),None) or sorted(members,key=lambda n:(n.age<16,n.uid))[0]
        target.wealth+=amount

    def _inbound(self,h,destinations=None)->dict[str,int]:
        out={}
        for d in self.state.household_deliveries.values():
            if destinations is not None and d.destination_uid not in destinations:continue
            if d.household_uid==h.uid and d.status in {"assigned","carried"}:out[d.item_id]=out.get(d.item_id,0)+d.quantity
        return out

    def _container_load(self,c)->tuple[int,int]:
        mass=volume=0
        if self.registry is None:return 0,0
        for iid,qty in c.items.items():
            item=self.registry.items.get(iid)
            if item:mass+=item.mass_g*qty;volume+=item.volume_ml*qty
        return mass,volume

    def _fit(self,c,item_id:str)->int:
        if self.registry is None or item_id not in self.registry.items:return 999999
        item=self.registry.items[item_id];mass,volume=self._container_load(c)
        mfit=999999 if item.mass_g<=0 else max(0,(c.capacity_mass_g-mass)//item.mass_g)
        vfit=999999 if item.volume_ml<=0 else max(0,(c.capacity_volume_ml-volume)//item.volume_ml)
        return max(0,min(mfit,vfit))

    def active_resident(self,npc):
        return (self.storage_access is not None and self.commerce is not None
                and self.active_carrier is not None and self.active_carrier(npc))

    def manages_meals(self,npc):
        return (self.active_resident(npc) and self.storage_access.interiors is not None
                and npc.family_uid in self.state.households and npc.home_id)

    def _residents(self,h):
        from .crew_watch import sailing
        return [n for n in self._members(h) if not sailing(n)]

    def _addresses(self,h):
        homes={}
        for n in self._residents(h):
            if n.home_id:homes.setdefault(n.home_id,[]).append(n)
        stores=self._containers(h)
        for uid,members in sorted(homes.items()):
            containers=[c for c in stores if c.property_id==uid]
            if containers:
                yield members,containers

    def _food_group(self,item_id:str)->str:
        item=self.registry.items.get(item_id) if self.registry is not None else None
        groups=tuple(getattr(item,"food_groups",()) or ()) if item is not None else ()
        if groups:return str(groups[0])
        if item_id in {"core:meat","core:dried_meat","core:beans"}:return "protein"
        if item_id=="core:wheat":return "grain"
        return "produce"

    def _consume_food(self,h,minute:int)->None:
        members=self._residents(h)
        # Seated meals debit the real pack at the table. Reconcile the day
        # from those receipts instead of charging a second midnight ration.
        meals=[row for row in h.ledger if row["kind"]=="meal"
               and max(minute-1440,h.last_consumed_minute)<row["minute"]<=minute]
        served={row["member"] for row in meals}
        exact=[n for n in members if self.manages_meals(n) or n.uid in served]
        distant=[n for n in members if n not in exact]
        remaining=(len(distant)+2)//3
        need=remaining+len(exact)
        mix=dict(Counter(self._food_group(iid) for row in meals
                         for iid in row.get("items", {row["item"]: 1})))
        addresses = {n.home_id for n in distant}
        containers=[c for c in self._containers(h) if c.property_id in addresses]
        available=Counter()
        for container in containers:
            available.update({iid:int(qty) for iid,qty in container.items.items() if int(qty)>0})
        # Prefer a varied basket before consuming duplicates. Scarcity still wins:
        # if only one food exists the household eats it rather than starving.
        ordered=sorted((iid for iid in available if iid in self._food_ids),key=lambda iid:(h.diet_mix.get(self._food_group(iid),0),-available[iid],iid))
        while remaining>0 and ordered:
            progressed=False
            for iid in ordered:
                if remaining<=0:break
                c=next((row for row in containers if row.items.get(iid,0)>0),None)
                if c is None:continue
                c.items[iid]-=1
                meal_quality.move(self.state, {iid:1}, "container:" + c.uid)
                if c.items[iid]<=0:c.items.pop(iid,None)
                group=self._food_group(iid);mix[group]=mix.get(group,0)+1;remaining-=1;progressed=True
            if not progressed:break
        remaining+=sum(n.uid not in served for n in exact)
        h.diet_mix=mix
        variety=len([v for v in mix.values() if v>0]);h.nutrition_quality=max(10,min(100,35+variety*20-(remaining*20)))
        h.food_shortage=remaining;h.days_short=(h.days_short+1 if remaining else 0);h.last_consumed_minute=int(minute)
        hunger_delta=(12+remaining*8) if remaining else (-12 if h.nutrition_quality>=75 else -8)
        for npc in members:
            if npc in distant:npc.hunger=max(0,min(100,npc.hunger+hunger_delta))
            if h.nutrition_quality<45:npc.needs["health"]=min(100,npc.needs.get("health",0)+3)
            elif h.nutrition_quality>=75:npc.needs["health"]=max(0,npc.needs.get("health",0)-2)
        self._ledger(h,minute,"daily_food",needed=need,shortage=remaining,diet=dict(mix),quality=h.nutrition_quality)

    @staticmethod
    def _take_item(containers,item_id:str,quantity:int)->int:
        remaining=max(0,int(quantity));taken=0
        for c in containers:
            have=max(0,int(c.items.get(item_id,0)));use=min(remaining,have)
            if use:
                left=have-use
                if left:c.items[item_id]=left
                else:c.items.pop(item_id,None)
                taken+=use;remaining-=use
            if remaining<=0:break
        return taken

    def _consume_essentials(self,h,minute:int)->None:
        day=int(minute)//1440
        h.fuel_shortage=h.hygiene_shortage=h.medical_shortage=0
        for residents,containers in self._addresses(h):
            size=max(1,(len(residents)+3)//4)
            fuel=size if day%2==0 else 0
            soap=size if day%7==0 else 0
            medicine=int(any(n.hp<70 or n.infections for n in residents))
            cold=fuel-self._take_item(containers,"core:wood",fuel)
            dirty=soap-self._take_item(containers,"core:soap",soap)
            untreated=medicine-self._take_item(containers,"core:herbal_tonic",medicine)
            h.fuel_shortage+=cold;h.hygiene_shortage+=dirty;h.medical_shortage+=untreated
            for npc in residents:
                if cold:npc.needs["safety"]=min(100,npc.needs.get("safety",0)+4)
                if dirty:npc.needs["health"]=min(100,npc.needs.get("health",0)+3)
                if untreated and (npc.hp<70 or npc.infections):npc.needs["health"]=min(100,npc.needs.get("health",0)+8)
        hardship=min(100,h.food_shortage*30+h.fuel_shortage*15+h.hygiene_shortage*8+h.medical_shortage*25+max(0,55-h.nutrition_quality)//3)
        h.hardship_score=hardship;h.stable_days=(h.stable_days+1 if hardship==0 else 0)
        for npc in self._members(h):
            if hardship==0:npc.needs["safety"]=max(0,npc.needs.get("safety",0)-2)
        self._ledger(h,minute,"daily_essentials",fuel_shortage=h.fuel_shortage,hygiene_shortage=h.hygiene_shortage,medical_shortage=h.medical_shortage,hardship=hardship)

    def _pay_prior_work(self,h,minute:int,reviews=None)->int:
        if h.last_income_minute // 1440 >= int(minute) // 1440 or self.economy is None:return 0
        day=int(minute)//1440;town=self.state.settlements.get(h.settlement_id)
        if town is None:return 0
        if reviews is None:
            reviews = careers.payroll(self, [h], minute, DAILY_WAGE)
        # Include settled porter earnings in the same day's family budget.
        jobs = getattr(self.economy, "employment", None)
        if jobs:
            for worker in self._members(h):
                if worker.employment:
                    jobs.settle_remote(worker, town, minute)
        earned=workers=0
        paid_members = {r["member"] for r in h.ledger if r.get("kind") in {"workshop_wage","market_wage"}
                        and r.get("minute", -1)//1440 == day-1 and r.get("member") in h.member_uids}
        # Pay only completed work. A physically fed worker's half shift tracks
        # the actual finite energy basket, with a municipal spending ceiling.
        food_cost = None
        staple=min((self.economy.trade_price(town.uid,iid,buy=True)
                    for iid in self.foods if town.stocks.get(iid,0)>0),default=0)
        for n in self._members(h):
            if n.age<16 or n.work_assignment_day!=day-1 or n.work_hours_today<=0:continue
            premium = 0
            if n.uid in reviews:
                skill, gross, premium, rank, xp = reviews[n.uid]
                n.skills[skill] = rank
                n.skill_xp[skill] = xp
            else:
                daily=DAILY_WAGE.get(n.occupation,6)
                gross=max(1,daily*min(12,n.work_hours_today)//8)
            if self.manages_meals(n):
                if n.metabolism:
                    if food_cost is None:
                        food_cost = npc_metabolism.daily_food_cost(self, town)
                    gross = max(gross, (min(4, n.work_hours_today) * min(48, food_cost) + 3) // 4)
                else:
                    gross=max(gross,(min(4,n.work_hours_today)*min(12,staple)+1)//2)
            paid=min(max(0,int(town.wealth)),gross + premium)
            if paid<=0:continue
            town.wealth-=paid;n.wealth+=paid;earned+=paid;workers+=1
            paid_members.add(n.uid)
            self.economy.record_transaction(town.uid,"household_wage",town.uid,n.uid,copper_value=paid,minute=minute)
        h.last_income_minute=int(minute);h.total_income+=earned
        if earned:self._ledger(h,minute,"wages",amount=earned,workers=workers)
        return len(paid_members)

    def _market_pos(self,h)->WorldPos:
        town=self.state.settlements[h.settlement_id]
        if self.physicalization is not None:
            p=self.physicalization.destination_for_function(town.uid,("market",))
            if p is not None:return p
        return WorldPos(int(town.x),int(town.y),0)

    def _carrier(self,h,address):
        members=[n for n in self._residents(h) if n.home_id==address
                 and not any(t.get("dock_ship") for t in n.tasks)]
        adults=[n for n in members if n.age>=16] or members
        busy={d.carrier_uid for d in self.state.household_deliveries.values()
              if d.household_uid==h.uid and d.physical_cargo and d.status in {"assigned","carried"}}
        # Do not send the only on-duty barkeeper away on a shopping trip.
        available=[n for n in adults if n.uid not in busy and
                   (n.occupation != "innkeeper" or
                    not schedule_at(n,self.seed,self.state.clock_minute).is_work)]
        return min(available,key=lambda n:(len(n.tasks),n.hunger,n.uid),default=None)

    def _destination(self,h,item_id:str,address):
        options=[(self._fit(c,item_id),c) for c in self._containers(h) if c.property_id==address]
        options=[row for row in options if row[0]>0]
        if not options:return None,0
        from worldseed.systems.furniture_storage import storage_preference
        fit,c=min(options,key=lambda row:(storage_preference(row[1],(item_id,),self.registry),-row[0],row[1].uid));return c,fit

    def _route_delivery(self,d,carrier,minute):
        """Resume an existing paid order without re-buying its goods."""
        if carrier.occupation == "innkeeper":
            if schedule_at(carrier,self.seed,minute).is_work:
                return  # Preserve the paid order for the off-duty trip.
        if any(t.get("delivery_uid")==d.uid for t in carrier.tasks):
            return
        town=self.state.settlements.get(d.settlement_id)
        if town is None or self.storage_access is None or self.commerce is None:
            return
        if d.status=="assigned" and self.manages_meals(carrier):
            block=schedule_at(carrier,self.seed,minute)
            if block.activity=="sleep" or (block.is_work and d.item_id not in self.foods):
                return
        dest=next((c for c in self._containers(self.state.households[d.household_uid])
                   if c.uid==d.destination_uid and c.property_id==carrier.home_id),None)
        if dest is None:return
        steps=self.storage_access.transfer_tasks(carrier,dest,'household_dropoff',
                {d.item_id:d.quantity},delivery_uid=d.uid,commerce_task=True)
        if not steps:return
        if d.status=="assigned":
            market=self.commerce.market_position(town)
            carrier.tasks.extend([
                dict(kind='move',x=market.x,y=market.y,z=market.z,physical_path=True,commerce_task=True,delivery_uid=d.uid),
                dict(kind='perform',action='household_pickup',commerce_task=True,delivery_uid=d.uid),
            ])
        carrier.tasks.extend(steps)

    def _queue_purchase(self,h,item_id:str,requested:int,minute:int,*,address=None,reserve_cash=0)->int:
        if self.economy is None or requested<=0:return 0
        address=address or h.home_id
        town=self.state.settlements.get(h.settlement_id)
        if town is None or town.stocks.get(item_id, 0) <= 0:return 0
        carrier=self._carrier(h,address)
        if carrier is None:return 0
        dest,fit=self._destination(h,item_id,address)
        if dest is None:return 0
        available=max(0,int(town.stocks.get(item_id,0)));unit=self.economy.trade_price(town.uid,item_id,buy=True)
        afford=max(0,self.household_wealth(h)-reserve_cash)//max(1,unit)
        qty=min(int(requested),available,afford,fit)
        physical=self.active_resident(carrier)
        if qty <= 0:return 0
        if physical:
            qty=min(qty,self.storage_access.goods.carry_fit(carrier,item_id))
            if not self.storage_access.transfer_tasks(carrier,dest,'household_dropoff',{item_id:qty}):return 0
        if qty<=0:return 0
        cost=qty*unit
        if not self._debit(h,cost):return 0
        town.stocks[item_id]=available-qty;town.wealth+=cost
        uid=self.state.uid("household-delivery");market=self._market_pos(h);distance=abs(market.x-dest.x)+abs(market.y-dest.y)
        delivery=HouseholdDeliveryState(uid,h.uid,town.uid,carrier.uid,item_id,qty,dest.uid,cost,int(minute),coarse_due_minute=int(minute)+max(180,min(720,120+distance*4)))
        self.state.household_deliveries[uid]=delivery
        meal_quality.move(self.state, {item_id:qty}, town.uid, uid)
        if physical:
            delivery.physical_cargo=True
            self._route_delivery(delivery,carrier,minute)
        else:
            carrier.tasks.extend([
                {"kind":"move","x":market.x,"y":market.y,"delivery_uid":uid},{"kind":"perform","action":"household_pickup","delivery_uid":uid},
                {"kind":"move","x":dest.x,"y":dest.y,"delivery_uid":uid},{"kind":"perform","action":"household_dropoff","delivery_uid":uid},
            ])
        h.total_spent+=cost;h.last_procurement_minute=int(minute)
        self.economy.record_transaction(town.uid,"household_purchase",h.uid,town.uid,copper_value=cost,minute=minute,requested={item_id:qty})
        self._ledger(h,minute,"purchase_reserved",item=item_id,quantity=qty,cost=cost,delivery_uid=uid,address=address)
        return qty

    def _provisions(self, h, unit_kcal=None):
        """One forecast per address. Paid cargo is counted at its destination only."""
        for members, containers in self._addresses(h):
            have = Counter(self._inbound(h, {c.uid for c in containers}))
            for c in containers:
                have.update(c.items)
            active = [n for n in members if self.manages_meals(n)]
            # A serving of roots and a whole loaf occupy one inventory
            # slot each but support very different amounts of work.
            distant = (len(members) - len(active) + 2) // 3
            if active and unit_kcal:
                target = npc_metabolism.DAY_KCAL
                daily = len(active) * ((target + unit_kcal - 1) // unit_kcal) + distant
                packed = sum(min(target, sum(self.registry.items[i].calories * qty
                                              for i, qty in household_meals.free_food(self, n)))
                             for n in active)
                pantry = sum(self.registry.items[i].calories * have[i] for i in self.foods if have[i])
                have["food"] = (pantry + packed) // unit_kcal
            else:
                daily = 2 * len(active) + distant
                packed = sum(min(2, sum(qty for _, qty in household_meals.free_food(self, n))) for n in active)
                have["food"] = sum(have[i] for i in self.foods) + packed
            yield members, bool(active), daily, have

    def plan_procurement(self, h, minute: int, *, workers=None) -> None:
        town = self.state.settlements.get(h.settlement_id)
        offers = household_budget.food_offers(self, town)
        active_bodies = [n.metabolism for n in self._members(h)
                         if n.metabolism.get("active_hours") and self.manages_meals(n)]
        unit_kcal = None
        if active_bodies and self.registry:
            def value(offer):
                price, iid, _ = offer
                item = self.registry.items[iid]
                benefit = sum(npc_metabolism.food_value(item, body) for body in active_bodies)
                return price * 10000 // max(1, benefit), price, iid
            # Express a day's requirement in the locally preferred staple.
            # Bound a trip to two substantial loaves or twelve small portions.
            ranked = sorted(offers, key=value)
            unit_kcal = max(150, min(900, self.registry.items[ranked[0][1]].calories)) if ranked else 300
        addresses = list(self._provisions(h, unit_kcal))
        daily = sum(need for _, _, need, _ in addresses)
        covered = sum(min(need, have["food"]) for _, _, need, have in addresses)
        cash = self.household_wealth(h)
        if workers is not None:
            adults = sum(n.age >= 16 for n in self._members(h))
            household_budget.observe_budget(h, minute, cash, workers, adults, daily, covered, offers)
        budget = household_budget.latest_budget(h)
        comfortable = bool(budget and budget["status"] == "secure")
        tomorrow, shortage, _ = household_budget.quote_meals(offers, daily, cash)
        # Reserve targets count one fallback ration per active person per day.
        # A large nominal purse can buy less in a scarce, expensive market.
        h.reserve_days = 2
        if comfortable and not shortage:
            h.reserve_days = 5 if cash >= 4 * tomorrow else 3
        choices = ([iid for _, iid, _ in ranked] if unit_kcal else
                   household_budget.food_choices(self, h, offers, comfortable=comfortable))
        targets, unmet = Counter(), Counter()
        requests = []
        last_meal = {row["member"]: row["minute"] for row in h.ledger
                     if row.get("kind") == "meal" and row.get("member")}
        for members, active, need, have in addresses:
            address = members[0].home_id
            target = address_targets(members, h.reserve_days, active=active)
            target["food"] = max(need, target["food"])
            targets.update(target)
            for item, amount in target.items():
                missing = amount - have[item]
                if missing <= 0:
                    continue
                # Give priority to an underfed address even when another home
                # could fill a larger order in a single trip.
                urgent = max(0, need - have["food"]) if item == "food" else 0
                priority = min((last_meal.get(n.uid, -1), -n.hunger) for n in members) if urgent else (0, 0)
                rank = {"food": 0 if urgent else 5, "core:herbal_tonic": 1,
                        "core:wood": 2 if not have[item] else 6, "core:clean_water": 3, "core:soap": 4}[item]
                requests.append((rank, priority, address, item, missing, urgent))
        h.target_stock = dict(targets)
        requests.sort()
        _, _, gap = household_budget.quote_meals(offers, daily - covered, cash)
        portions = household_budget.share_meals(requests, daily - covered - gap)
        outstanding = sum(portions.values())
        extras = max(0, sum(stock for _, _, stock in offers) - outstanding)
        for rank, _, address, item, missing, urgent in requests:
            left = missing
            floor = 0 if rank <= 1 else tomorrow
            if urgent:
                left = portions[address]
                outstanding -= left
                if unit_kcal and outstanding:
                    floor = household_budget.quote_meals(offers, outstanding, cash)[0]
                # Extra stock may use money left after the entire family eats.
                if comfortable and not gap:
                    extra = min(extras, missing - left)
                    extras -= extra
                    left += extra
                    # Hold money for other addresses and tomorrow. Never
                    # commit the entire purse to a premium order.
                    floor = tomorrow + household_budget.quote_meals(offers, outstanding, cash)[0]
            for iid in choices if item == "food" else [item]:
                if left <= 0:
                    break
                qty = self._queue_purchase(h, iid, left, minute, address=address, reserve_cash=floor)
                missing -= qty
                left -= qty
            if missing:
                unmet[item] += missing
        h.unmet_needs = dict(unmet)

    def pickup_delivery(self,delivery_uid:str,carrier_uid:str,minute:int)->bool:
        d=self.state.household_deliveries.get(str(delivery_uid))
        if d is None or d.carrier_uid!=str(carrier_uid) or d.status!="assigned":return False
        if d.physical_cargo:
            carrier=self.state.npcs.get(d.carrier_uid);town=self.state.settlements.get(d.settlement_id)
            if carrier is None or town is None or self.commerce is None:return False
            market=self.commerce.market_position(town)
            if carrier.uid in self.state.interior_actors or carrier.z!=market.z or abs(carrier.x-market.x)+abs(carrier.y-market.y)>1:return False
            if self.storage_access.goods.carry_fit(carrier,d.item_id)<d.quantity:return False
            carrier.inventory[d.item_id]=carrier.inventory.get(d.item_id,0)+d.quantity
            # Keep grades under the delivery ID until unpacking so the carrier
            # cannot consume a paid order's better portions with personal food.
            # Assigned quantity owns reserved market goods; once carried, this
            # record describes the obligation and NPC.inventory owns the cargo.
        d.status="carried";d.picked_minute=int(minute);return True

    def _finish_delivery(self,d,minute:int)->bool:
        h=self.state.households.get(d.household_uid);dest=next((c for c in self.state.containers.values() if c.uid==d.destination_uid),None)
        if h is None or dest is None:return False
        fit=self._fit(dest,d.item_id);placed=min(d.quantity,fit)
        remainder=d.quantity-placed
        retained=0
        if d.physical_cargo and d.status=='carried':
            carrier=self.state.npcs.get(d.carrier_uid)
            if carrier is None or carrier.inventory.get(d.item_id,0)<d.quantity:return False
            # Another actor can fill the pantry while the order is in transit.
            # Release the carrier at the fixture. Any overflow is already paid
            # for and remains in the pack, never refunded or copied.
            retained=remainder
            carrier.inventory[d.item_id]-=placed
            if not carrier.inventory[d.item_id]:carrier.inventory.pop(d.item_id)
        elif remainder:
            town=self.state.settlements.get(d.settlement_id)
            refund=(d.copper_value//max(1,d.quantity))*remainder
            if town is None or town.wealth<refund or not self._members(h):
                return False
            town.stocks[d.item_id]=town.stocks.get(d.item_id,0)+remainder;town.wealth-=refund
            meal_quality.move(self.state, {d.item_id:remainder}, d.uid, town.uid)
            self._credit(h,refund,d.carrier_uid);h.total_spent=max(0,h.total_spent-refund);self._ledger(h,minute,"delivery_refund",item=d.item_id,quantity=remainder,amount=refund)
        if placed:dest.items[d.item_id]=dest.items.get(d.item_id,0)+placed
        meal_quality.move(self.state, {d.item_id:placed}, d.uid, "container:" + dest.uid)
        if retained:
            meal_quality.move(self.state, {d.item_id:retained}, d.uid, d.carrier_uid)
        d.status="delivered";d.delivered_minute=int(minute)
        self._ledger(h,minute,"delivery_complete",item=d.item_id,quantity=placed,retained=retained,delivery_uid=d.uid)
        carrier=self.state.npcs.get(d.carrier_uid)
        if carrier is not None:carrier.tasks=[t for t in carrier.tasks if t.get("delivery_uid")!=d.uid]
        return True

    def dropoff_delivery(self,delivery_uid:str,carrier_uid:str,minute:int)->bool:
        d=self.state.household_deliveries.get(str(delivery_uid))
        if d is None or d.carrier_uid!=str(carrier_uid) or d.status not in {"assigned","carried"}:return False
        if d.physical_cargo:
            carrier=self.state.npcs.get(d.carrier_uid)
            dest=next((c for c in self.state.containers.values() if c.uid==d.destination_uid),None)
            if d.status!='carried' or carrier is None or dest is None or self.storage_access is None:return False
            if not self.storage_access.in_reach(carrier,dest):return False
        return self._finish_delivery(d,minute)

    def process_overdue(self,minute:int)->int:
        done=0
        for d in list(self.state.household_deliveries.values()):
            if d.status not in {"assigned","carried"}:continue
            carrier=self.state.npcs.get(d.carrier_uid)
            if d.physical_cargo and carrier is not None and self.active_carrier is not None and self.active_carrier(carrier):
                if d.household_uid in self.state.households and carrier.alive:self._route_delivery(d,carrier,minute)
                continue
            if d.coarse_due_minute>=0 and int(minute)>=d.coarse_due_minute:
                if self._finish_delivery(d,minute):done+=1
        return done

    def hourly_update(self,minute:int)->None:self.process_overdue(minute)

    def daily_update(self,minute:int)->None:
        # Daily billing moves goods but never builds, moves or removes fixtures.
        # Keep live container references only until this pass has finished.
        self._daily_stores={c.uid:c for c in self.state.containers.values()}
        try:
            self._settle_day(minute)
        finally:
            self._daily_stores=None

    def _settle_day(self,minute:int)->None:
        self.process_overdue(minute)
        for uid,d in tuple(self.state.household_deliveries.items()):
            if d.status=="delivered" and 0<=d.delivered_minute<minute-7*1440:
                del self.state.household_deliveries[uid]
        # A persistent shortage gets an earlier chance at scarce market
        # supplies instead of always losing to the same household ID.
        homes = sorted(self.sync(), key=lambda h: (-h.days_short, -h.food_shortage, h.uid))
        reviews = careers.payroll(self, homes, minute, DAILY_WAGE)
        for h in homes:
            if h.last_consumed_minute==int(minute):continue
            workers=self._pay_prior_work(h,minute,reviews)
            if h.logistics_mode!="exact":
                h.unmet_needs={"physical_storage":1}
                continue
            self._consume_food(h,minute);self._consume_essentials(h,minute)
            self.plan_procurement(h,minute,workers=workers)

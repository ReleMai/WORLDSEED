"""Named workers trade carried goods at the existing settlement market."""
from __future__ import annotations

from collections import Counter

from worldseed.core.coords import WorldPos
from worldseed.systems import careers, workshop_accounts
from worldseed.systems.household_economy import address_targets, debit_purses, food_items, record_work_trade


def at_market(state, physicalization, npc, town, point):
    """Street exchange or the actual prepared market associated with this point."""
    actor = getattr(state, "interior_actors", {}).get(npc.uid)
    if actor is None:
        return npc.z == point.z and abs(npc.x-point.x)+abs(npc.y-point.y) <= 1
    plan = state.interiors.get(actor.space_id)
    if not plan or plan.function != "market" or plan.floor_index or actor.waypoints:
        return False
    shell = physicalization.shell_for_building(plan.building_id)
    return bool(shell and shell.settlement_id == town.uid and shell.function == "market"
                and physicalization.frontage_for(shell.uid) == point
                and actor.target_x is not None and actor.target_y is not None
                and max(abs(actor.x-actor.target_x), abs(actor.y-actor.target_y)) <= 200)


def market_priority(skeleton, structure):
    # V22 lots put the primary exchange first, then neighborhood halls. Keep
    # this stable plan order, independent of a hashed building identifier.
    booth = getattr(structure, "building_form", "") == "street_stall"
    if getattr(getattr(skeleton, "plan", None), "version", 0) >= 22:
        return booth, ""
    return booth, structure.uid


def market_frontage(physicalization, town):
    """Resolve the public meeting point on the active physical plan."""
    lookup = getattr(physicalization, 'skeleton_for', None)
    skeleton = lookup(town.uid) if lookup else None
    frontage = getattr(physicalization, 'frontage_for', None)
    if skeleton is not None and frontage:
        halls = (s for s in getattr(skeleton, 'structures', ()) if s.function == 'market' and not s.destroyed)
        for structure in sorted(halls, key=lambda s: market_priority(skeleton, s)):
            target = frontage(structure.uid)
            if target is not None:
                return target
    destination = getattr(physicalization, 'destination_for_function', None)
    point = destination(town.uid, ('market',)) if destination else None
    if point is not None:
        return point
    # During regional preparation only the selected plan may have exact
    # coordinates. Never look up a neighboring site to place its board.
    if hasattr(town, 'x') and hasattr(town, 'y'):
        return WorldPos(town.x, town.y, 0)
    return WorldPos(skeleton.plan.anchor_x, skeleton.plan.anchor_y, 0)


class NPCCommerceSystem:
    def __init__(self, state, registry, economy, goods, physicalization, storage_access):
        self.state = state
        self.registry = registry
        self.economy = economy
        if economy is not None:
            economy.commerce = self
        self.goods = goods
        self.physicalization = physicalization
        self.storage_access = storage_access
        self.foods = frozenset(food_items(registry))

    def market_position(self, town):
        point = getattr(self.physicalization, "market_points", {}).get(town.uid)
        return point or market_frontage(self.physicalization, town)

    def _market_tasks(self, town, action, items, customer):
        from .merchant_counters import street_order
        pos = self.market_position(town)
        seller = street_order(self, town, customer, action, items)
        if seller:
            pos = WorldPos(seller.x, seller.y, seller.z)
        return [dict(kind='move', x=pos.x, y=pos.y, z=pos.z, physical_path=True,
                     commerce_task=True),
                dict(kind='perform', action=action, items=dict(items), commerce_task=True,
                     **({"street_counter":seller.workplace_id} if seller else {}))]

    def plan_inputs(self, npc, town, inputs, minute):
        """Plan owned-storage withdrawals and a paid purchase, without moving goods."""
        needed = {iid: max(0, qty-int(npc.inventory.get(iid, 0))) for iid, qty in inputs.items()}
        tasks = []
        for container in self.storage_access.own_storages(npc, town):
            take = {iid: min(qty, max(0, int(container.items.get(iid, 0))))
                    for iid, qty in needed.items() if qty > 0}
            take = {iid: qty for iid, qty in take.items() if qty > 0}
            if not take:
                continue
            steps = self.storage_access.transfer_tasks(npc, container, 'profession_withdraw', take)
            if not steps:
                continue
            tasks.extend(steps)
            for iid, qty in take.items():
                needed[iid] -= qty
        purchase = {iid: qty for iid, qty in needed.items() if qty > 0}
        cost = sum(self.economy.trade_price(town.uid, iid, True)*qty for iid, qty in purchase.items())
        if cost > self.input_budget(npc, town):
            return None
        if purchase:
            walk = self._market_tasks(town, 'commerce_buy', purchase, npc)
            if not walk[-1].get("street_counter") and any(
                    town.stocks.get(iid, 0) < qty for iid, qty in purchase.items()):
                return None
            tasks.extend(walk)
        return tasks

    def _input_payers(self,npc):
        h=self.state.households.get(npc.family_uid)
        if not h or npc.uid not in h.member_uids:
            return [npc]
        members = [n for uid in h.member_uids if (n := self.state.npcs.get(uid)) and n.alive
                   and not n.migration_uid and n.settlement_id == npc.settlement_id]
        if npc.occupation in {"healer", "cook"}:
            return members
        if len(members) > 1 and careers.specialty(members) == npc.occupation:
            return members
        return [npc]

    def input_budget(self, npc, town):
        members=self._input_payers(npc)
        if len(members) <= 1 and npc.occupation not in {"cook","healer"}:
            return max(0,npc.wealth)
        # A family can finance the batch together, leaving money for a
        # meal for each resident. The quote is rechecked after the walk.
        staple=min((self.economy.trade_price(town.uid,iid,True)
                    for iid in self.foods if town.stocks.get(iid,0)>0),default=0)
        if npc.occupation in {"cook", "healer"}:
            return max(0,sum(n.wealth for n in members)-len(members)*staple)
        # For a family workshop only half the surplus above two meals per
        # person is risk capital. Unavailable food stops kin-funded purchases.
        surplus = max(0, sum(n.wealth for n in members) - 2 * len(members) * staple) if staple else 0
        return max(0, npc.wealth, surplus // 2)

    def _reserve(self, npc, item_id, source=None):
        # Preserve household food/fuel, replanting seed and one process batch.
        reserve = 2 if item_id in self.foods or item_id == 'core:wood' else 0
        if npc.occupation == "cook" and source and source.property_id != npc.home_id:
            reserve = 0
        h = self.state.households.get(npc.family_uid)
        if h and source and source.property_id == npc.home_id and npc.uid in h.member_uids:
            residents = [n for uid in h.member_uids if (n:=self.state.npcs.get(uid)) is not None
                         and n.alive and n.home_id == npc.home_id]
            target = address_targets(residents,h.reserve_days,active=True)
            if item_id in self.foods:
                # Assign a shared food floor across stacks in stable order.
                # Recompute at pickup in case a resident ate after planning.
                left=target['food']
                for iid in sorted(source.items):
                    if iid == item_id:break
                    if iid in self.foods:left-=source.items[iid]
                reserve=max(0,left)
            else:
                reserve=max(reserve,target.get(item_id,0))
        if any(c.seed_item == item_id for c in self.registry.crops.values()):
            reserve = max(reserve, 4)
        proc = self.registry.settlement_processes.get(npc.assigned_process_id)
        return max(reserve, int(proc.inputs.get(item_id, 0)) if proc else 0)

    def plan_surplus(self, npc, town, item_ids, minute, container=None, *, workshop=True):
        containers = [container] if container else self.storage_access.own_storages(npc, town)
        for source in containers:
            if source is None:
                continue
            items = {}
            budget = max(0, int(town.wealth))
            for iid in sorted(set(item_ids)):
                price = self.economy.trade_price(town.uid, iid, False)
                qty = min(max(0, int(source.items.get(iid, 0))-self._reserve(npc, iid, source)),
                          self.goods.carry_fit(npc, iid), budget//price)
                if qty:
                    items[iid] = qty
                    budget -= qty*price
            if not items:
                continue
            steps = self.storage_access.transfer_tasks(npc, source, 'commerce_pickup', items,
                                                        commerce_task=True)
            if not steps:
                continue
            steps += self._market_tasks(town, 'commerce_sell', items, npc)
            if workshop and npc.workshop_days:
                steps[-1]['workshop_site'] = npc.workplace_id
            # Unsold cargo returns to its real source; a cash shortage never deletes it.
            steps += self.storage_access.transfer_tasks(npc, source, 'commerce_return', items,
                                                        commerce_task=True)
            return steps
        return []

    def after_deposit(self, npc, town, container, item_ids, minute):
        if not any(t.get('commerce_task') for t in npc.tasks):
            npc.tasks.extend(self.plan_surplus(npc, town, item_ids, minute, container))

    @staticmethod
    def _update_cargo_leg(npc, action, items):
        """The AI pops a transfer before execution. Adjust only its next linked walk."""
        if len(npc.tasks) < 2:
            return False
        walk, transfer = npc.tasks[:2]
        if (walk.get('kind') != 'move' or not walk.get('commerce_task')
                or transfer.get('action') != action or not transfer.get('commerce_task')):
            return False
        if items:
            transfer['items'] = dict(items)
        else:
            del npc.tasks[:2]
        return True

    def execute(self, npc, town, task, minute):
        if task.get('completed'):
            return False
        action = task.get('action')
        if action in {'commerce_consign', 'commerce_deposit_consignment'}:
            from .caravan_consignments import finish_visit
            task['completed'] = True
            return finish_visit(self, npc, town, task, minute)
        items = {str(i): max(0, int(q)) for i, q in task.get('items', {}).items()}
        if action in {'commerce_pickup', 'commerce_return'}:
            container = next((c for c in self.storage_access.own_storages(npc, town)
                              if c.uid == task.get('container_uid')), None)
            if container is None or not self.storage_access.in_reach(npc, container):
                return False
            if action == 'commerce_pickup':
                floor = int(bool(task.get('distress_sale')))
                items = {iid: min(qty, max(0, container.items.get(iid, 0)-max(floor,self._reserve(npc, iid, container))))
                         for iid, qty in items.items()}
                row = self.goods.withdraw(npc, container, minute, items=items, source_kind='market_surplus')
                # Another resident may already have collected this surplus.
                # Never fill the shortfall out of the worker's personal cargo.
                linked = self._update_cargo_leg(npc, 'commerce_sell', row.items if row else {})
                if linked and row is None:
                    self._update_cargo_leg(npc, 'commerce_return', {})
            else:
                self.goods.deposit(npc, container, minute, items=items, source_kind='unsold_cargo')
            task['completed'] = True
            return True
        pos = self.market_position(town)
        if site := task.get("street_counter"):
            counter = self.physicalization.structure_by_id(site)
            if (not counter or counter.destroyed or counter.function != "market"
                    or counter.building_form != "street_stall" or site not in town.property_owners
                    or npc.uid in self.state.interior_actors or npc.z != 0
                    or not any(abs(npc.x-x)+abs(npc.y-y) <= 1 for x,y in counter.footprint)):
                if action == "commerce_buy":
                    npc.tasks.clear()
                return False
        elif not at_market(self.state, self.physicalization, npc, town, pos):
            return False
        if action == 'commerce_buy':
            from .merchant_counters import quotes, settle
            offers = {i: row for i, row in quotes(self, npc, town, items).items()
                      if -row[0][1] >= items[i]}
            cost = sum((offers[iid][0][0] if iid in offers else self.economy.trade_price(town.uid, iid, True))*qty
                       for iid, qty in items.items())
            site = task.get('workshop_site')
            fee = 0
            if site and task.get('workshop_quote'):
                proc = self.registry.settlement_processes.get(task['process_id'])
                if site != npc.workplace_id or not proc or proc.occupation != npc.occupation:
                    npc.tasks.clear()
                    return False
                priority, reason = workshop_accounts.quote_order(
                    self, npc, town, proc, task['workshop_quote'], minute, task['workshop_minutes'])
                if not priority:
                    workshop_accounts.open_day(npc, minute // 1440)['reason'] = reason
                    npc.tasks.clear()
                    npc.routine_phase = 'workshop_idle'
                    return False
                book = workshop_accounts.workshop_summary(npc, minute)
                fee = int(bool(book and book['today']))
            mass, volume = self.goods.inventory_load(npc)
            cap_mass, cap_volume = self.goods.carry_capacity(npc)
            for iid, qty in items.items():
                item = self.registry.items.get(iid)
                if item is None:
                    return False
                mass += item.mass_g*qty; volume += item.volume_ml*qty
            if (cost + fee > self.input_budget(npc,town) or mass > cap_mass or volume > cap_volume
                    or any(iid not in offers and town.stocks.get(iid, 0) < qty for iid, qty in items.items())):
                # The market can change during the walk. Abandon the dependent
                # work plan, retaining already collected inputs for replanning.
                npc.tasks.clear()
                npc.routine_phase = 'waiting_for_supplies'
                return False
            if not debit_purses(self._input_payers(npc),cost,npc.uid):
                return False
            payments = settle(self, town, npc, items, offers, minute)
            for iid, qty in items.items():
                npc.inventory[iid] = npc.inventory.get(iid, 0)+qty
            record_work_trade(self.state,npc,minute,'inputs',cost,items)
            if site and site == npc.workplace_id:
                workshop_accounts.open_day(npc, minute // 1440)['purchases'] += cost
            for seller, (order, amount) in payments.items():
                self.economy.record_transaction(town.uid, 'npc_input_purchase', npc.uid, seller,
                                                copper_value=amount, minute=minute, requested=order)
        elif action == 'commerce_sell':
            from .artifacts import transfer_inventory_metadata
            from . import meal_quality
            from .merchant_counters import wholesale_buyer
            equipped = Counter(getattr(npc, 'equipment', {}).values())
            sold = {}; revenue = 0; private = {}
            workshop = task.get('workshop_site') and task['workshop_site'] == npc.workplace_id
            for iid, wanted in sorted(items.items()):
                price = self.economy.trade_price(town.uid, iid, False)
                marked = iid in self.state.meal_grades.get(npc.uid, {})
                if wanted and npc.inventory.get(iid, 0) > equipped[iid]:
                    first = meal_quality.quote(self.state, npc.uid, iid, 1, price) if marked else price
                    offer = wholesale_buyer(self, npc, town, iid, first)
                    if offer:
                        buyer, bid = offer
                        npc.inventory[iid] -= 1
                        if not npc.inventory[iid]:
                            del npc.inventory[iid]
                        buyer.inventory[iid] = 1
                        buyer.wealth -= bid
                        npc.wealth += bid
                        wanted -= 1
                        private[iid] = 1
                        lot = {iid:1}
                        transfer_inventory_metadata(self.state, self.registry, lot, npc.uid,
                                                    buyer.uid, minute, "Merchant wholesale purchase")
                        record_work_trade(self.state, npc, minute, "sale", bid, lot)
                        record_work_trade(self.state, buyer, minute, "inputs", bid, lot)
                        self.economy.record_transaction(town.uid, "npc_output_sale", npc.uid, buyer.uid,
                                                        copper_value=bid, minute=minute, offered=lot)
                        if workshop:
                            workshop_accounts.post_sale(npc, minute, lot, {iid:bid})
                available = min(wanted, max(0, npc.inventory.get(iid, 0)-equipped[iid]))
                qty = 0
                if not available:
                    continue
                lots = meal_quality.lots(self.state, npc.uid, iid, available, price) if marked else ((price, available),)
                for unit, count in lots:
                    funded = min(count, max(0, town.wealth-revenue)//unit)
                    qty += funded
                    revenue += funded*unit
                    if workshop and funded:
                        workshop_accounts.post_sale(npc, minute, {iid:funded}, {iid:unit})
                    if funded < count:
                        break
                if not qty:
                    continue
                npc.inventory[iid] -= qty
                if not npc.inventory[iid]:
                    npc.inventory.pop(iid)
                town.stocks[iid] = town.stocks.get(iid, 0)+qty
                sold[iid] = qty
            npc.wealth += revenue; town.wealth -= revenue
            if sold:
                transfer_inventory_metadata(self.state, self.registry, sold, npc.uid, town.uid,
                                            minute, "Worker's market sale")
                record_work_trade(self.state,npc,minute,'sale',revenue,sold)
                self.economy.record_transaction(town.uid, 'npc_output_sale', npc.uid, town.uid,
                                                copper_value=revenue, minute=minute, offered=sold)
            unsold = dict(Counter(items) - Counter(sold) - Counter(private))
            self._update_cargo_leg(npc, 'commerce_return', unsold)
        else:
            return False
        task['completed'] = True
        return True

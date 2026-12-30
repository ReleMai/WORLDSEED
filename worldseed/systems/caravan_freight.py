"""Fund and settle two-way village contracts on the existing strategic graph."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import replace

from worldseed.core.rng import hash_u64
from .artifacts import transfer_inventory_metadata
from .caravan_routes import STOP_MINUTES, closed
from .civic_leagues import EXPORTS
from .state import CaravanState
from .industry import input_requirements
from .regional_markets import MANIFEST, inbound
from .guilds import charter_sponsors
from . import caravan_orders, caravan_consignments
from .caravan_order_state import reserved

RAW = frozenset('core:'+name for group in EXPORTS.values() for name in group) | {
    'core:clay_lump', 'core:iron_bloom', 'core:steel_billet', 'core:beans', 'core:bone_chips',
    'core:leather', 'core:medicinal_herb', 'core:flour', 'core:carrot', 'core:barley', 'core:milk', 'core:egg'}
TOOLS = ('core:iron_pick','core:steel_pick','core:stone_axe','core:iron_sword',
         'core:wood_round_shield','core:leather_hood','core:steel_helmet','core:steel_sword',
         'core:iron_helmet','core:iron_lamellar_vest','core:harvest_sickle','core:jointed_fishing_rod')
SUPPLIES = ('core:bread','core:smoked_fish','core:flour','core:soap','core:woven_cloth','core:clay_pot',
            'core:wooden_bowl','core:wood_storage_box','core:herbal_tonic','core:bone_needle',
            'core:leather_vest','core:walking_boot','core:linen_shirt','core:counting_vest',
            'core:berry_barley_bun','core:hearth_root_stew','core:bean_crispbread','core:roast_haunch',
            'core:twice_baked_rusk')
MAX_HOPS = 4


def _contracts(state):
    """One bounded reverse search per seat, following existing two-way edges."""
    edges = {}
    incoming = defaultdict(list)
    for route in sorted(state.trade_routes.values(),key=lambda r:r.uid):
        if not route.physical_route_id or closed(state,route) or route.danger >= 90:
            continue
        edges[route.origin,route.destination] = route
        incoming[route.destination].append(route.origin)
    for seat in sorted(state.settlements.values(),key=lambda s:s.uid):
        if not seat.is_capital or seat.population<=0 or seat.quarantine_level>=95:
            continue
        seen = {seat.uid}
        pending = deque([(seat.uid,[],[])])
        while pending:
            current,forward,back = pending.popleft()
            if len(forward) >= MAX_HOPS:
                continue
            for uid in incoming[current]:
                if uid in seen or (current,uid) not in edges:
                    continue
                town = state.settlements.get(uid)
                if (not town or town.faction_id!=seat.faction_id or town.population<=0
                        or town.quarantine_level>=90 or not town.founding_population):
                    continue
                seen.add(uid)
                outbound = [edges[uid,current],*forward]
                inbound = [*back,edges[current,uid]]
                pending.append((uid,outbound,inbound))
                if not town.is_capital:
                    yield town,seat,outbound+inbound


def _captain(seed, town, sponsor):
    names = ('Bryn','Cato','Oren','Ida','Maris','Tomas','Yara','Lucan','Arden','Enna','Hugo','Petra')
    surnames = ('Vale','Blackthorn','Gale','Moss','Greaves','Hill','Holt','Stone','Keel','Oak','Ash','Flint')
    n = hash_u64(seed,'wagon-master',town.uid,sponsor)
    return names[n%len(names)]+' '+surnames[(n//len(names))%len(surnames)]


class Freight:
    def __init__(self, economy):
        self.economy = economy
        self.state = economy.state
        self.reindex()

    def reindex(self):
        self.by_road = defaultdict(set)
        self.crews = {}
        for row in self.state.caravans.values():
            if row.leader and row.status=='traveling':
                self.crews[row.home_uid] = row
                route = self.state.trade_routes.get(row.route_id)
                if route:
                    self.by_road[route.physical_route_id].add(row.uid)

    @staticmethod
    def reserve_crew(pool, row):
        """Keep hired workers off the town's other shifts while away."""
        for need,roles in ((1+row.porters,('merchant','general')),
                           (row.guards,('guard','general','merchant'))):
            for role in roles:
                count = min(need,pool.get(role,0))
                if count:
                    pool[role] -= count
                    pool['caravan'] = pool.get('caravan',0)+count
                    need -= count

    def _value(self, town, cargo):
        return sum(q*self.economy._import_price(town,iid) for iid,q in cargo.items())

    def _move(self, goods, source, destination, minute):
        transfer_inventory_metadata(self.state,self.economy.registry,goods,source,destination,
                                    minute,'Caravan transfer')

    def _pack(self, choices):
        counts = self.economy.regional_calculation(MANIFEST, list(choices.values()))
        return {iid: n for iid, n in zip(choices, counts) if n}

    def _load(self, town, seat, capacity, funds, demand=None, pending=None):
        if funds <= 0 or capacity <= 0:
            return {}
        specialty = {'core:'+item for tag in town.resource_specializations for item in EXPORTS.get(tag,())}
        choices = {}
        local = input_requirements(self.economy, town)
        if demand is None:
            demand = input_requirements(self.economy, seat)
        for iid in sorted(RAW):
            count = town.stocks.get(iid, 0)
            if count <= 0 or iid not in self.economy.registry.items:
                continue
            target = self.economy.targets.get(iid, 30)
            reserve = max(4, target*min(town.population, 100)//100, local.get(iid, 0))
            food = iid in self.economy.foods
            if food:
                if town.food_stress >= 40:
                    continue
                reserve = max(reserve, self.economy._food_need_for_population(town.population)*2)
            price = self.economy._import_price(seat, iid)
            if count <= reserve or (iid not in specialty and price <= self.economy._import_price(town, iid)):
                continue
            stock = seat.stocks.get(iid, 0) + (pending.get((seat.uid, iid), 0) if pending else 0)
            urgent = food and seat.food_stress >= 40
            # Continue standing specialty contracts when trade exceeds this
            # month's workshop orders, but fill a production bottleneck first.
            available = count - reserve
            priority = int(iid in specialty)
            deficit = max(0, demand.get(iid, 0) - stock)
            if urgent:
                choices[iid, "relief"] = (available, available, price, 4, capacity, funds)
                continue
            order = min(available, deficit)
            if order:
                choices[iid, "order"] = (order, order, price, 2+priority, capacity, funds)
            if available > order:
                spare = available - order
                choices[iid, "standing"] = (spare, spare, price, priority, capacity, funds)
        cargo = defaultdict(int)
        for (iid, _), qty in self._pack(choices).items():
            cargo[iid] += qty
        return dict(cargo)

    def dispatch(self, minute):
        state = self.state
        if not any(t.is_capital for t in state.settlements.values()):
            return set()
        traders = charter_sponsors(self.economy, minute)
        busy, committed, last = set(),defaultdict(int),{}
        for c in state.caravans.values():
            if c.leader and not c.leg_index:
                last[c.home_uid] = max(last.get(c.home_uid,-1),c.depart_minute)
            if c.status!='traveling':
                continue
            home = c.home_uid or (c.destination if c.returning else c.origin)
            busy.add(home)
            if c.market_uid:
                busy.add(c.market_uid)
            dest = state.settlements.get(c.market_uid or c.destination)
            if not c.returning and dest:
                committed[dest.uid] += self._value(dest,c.goods)
        orders = {}
        pending = inbound(state)
        for town,seat,legs in _contracts(state):
            if town.uid in busy:
                continue
            busy.update((town.uid,seat.uid))
            sponsor = traders.get(town.uid)
            wallet = sponsor or town
            # A town backs one local trader with a share of its treasury.
            # Spending the entire town budget as one merchant oversizes fleets.
            backing = wallet.wealth if sponsor else wallet.wealth//20
            tier = sum(backing>=n for n in (30,90,210))
            if minute-last.get(town.uid,-99999)<(4-tier)*1440:
                continue
            hands = town.labor_pool.get('merchant',0)+town.labor_pool.get('general',0)
            if hands<2:
                continue
            wagons = 1+int(tier>=2 and hands>=3)
            porters = wagons
            # A hamlet with no standing watch can hire an idle hand as escort.
            guards = min(town.labor_pool.get('guard',0)+int(hands>1+porters),tier+1)
            wages = 2+porters*2+guards*3
            purse = min(400,backing//3)
            if not purse or wallet.wealth<wages+purse:
                continue
            capacity = min(wagons*(12,28,32,36)[tier],*(r.capacity for r in legs))
            if seat.uid not in orders:
                orders[seat.uid] = input_requirements(self.economy, seat)
            employer = sponsor.uid if sponsor else ''
            route = legs[0]
            c = CaravanState("",route.origin,route.destination,{},purse,minute,
                minute+max(180,route.travel_minutes)+2*STOP_MINUTES,route_id=route.uid,
                guards=guards,leader=_captain(self.economy.seed,town,employer),
                sponsor_uid=employer,home_uid=town.uid,market_uid=seat.uid,
                legs=[r.uid for r in legs],wagons=wagons,porters=porters,capacity=capacity,
                advance=purse,hire_cost=wages,checked_minute=minute)
            # Funded orders take precedence over speculative export cargo.
            # Quoting the public load afterwards protects the supplier's reserve.
            if state.freight_orders:
                caravan_orders.source_orders(self.economy, c, town, seat, minute)
                caravan_consignments.load(self.economy, c, route, town, seat, minute)
            sealed = reserved(state,c)
            public_space = capacity-max(1, capacity//10, sealed)
            cargo = self._load(town, seat, public_space, seat.wealth-committed[seat.uid],
                               orders[seat.uid], pending)
            if not cargo and not sealed:
                continue
            uid = c.uid = c.uid or state.uid("caravan")
            c.goods, c.cargo_value = cargo, self._value(seat,cargo)
            from .water_freight import passage_delay
            c.arrive_minute += passage_delay(self.economy, route, cargo, minute, uid)
            committed[seat.uid] += c.cargo_value
            for item, units in cargo.items():
                pending[seat.uid, item] += units
            # The escort is hired through the faction watch. Aggregate carrier
            # wages go to the same local authority, never a second crew wallet.
            wallet.wealth -= wages+purse
            faction = state.factions.get(town.faction_id)
            if faction:
                faction.treasury += wages
            else:
                town.wealth += wages
            for iid,units in cargo.items():
                town.stocks[iid] -= units
            self._move(cargo,town.uid,uid,minute)
            state.caravans[uid] = c
            self.crews[town.uid] = c
            self.reserve_crew(town.labor_pool,c)
            town.unemployment = town.labor_pool.get('general',0)
            self.by_road[route.physical_route_id].add(uid)
            route.last_used_minute = minute
            self.economy.history.record('caravan_departure',
                f'{c.leader} left {town.name} with {wagons} wagons and {guards} guards for {seat.name}.',
                minute,town.region_x,town.region_y,[uid,town.uid,seat.uid],salience=8)
        return busy

    def hold_closed_roads(self, minute):
        for c in self.state.caravans.values():
            if not c.leader or c.status!='traveling':
                continue
            route = self.state.trade_routes.get(c.route_id)
            if not route or minute<=c.checked_minute:
                continue
            from .snowpack import snowbound
            weather=getattr(self.economy,'weather',None)
            if closed(self.state,route) or snowbound(weather,c,route,c.checked_minute):
                # A roadside halt and a closed road can overlap. Charge
                # only the portion that hasn't already delayed the train.
                delay = max(0,minute-max(c.checked_minute,getattr(c,"halt_until",0)))
                c.held_minutes += delay
                c.arrive_minute += delay
            c.checked_minute = minute

    def _market(self, c, town, home, minute, sealed_sales=()):
        # Trade only whole units at current local prices. A city that has
        # spent its money since departure sends unsold goods back.
        sold = {}
        paid = 0
        for iid,count in sorted(c.goods.items()):
            price = self.economy._import_price(town,iid)
            units = min(count,town.wealth//price)
            if units:
                sold[iid] = units
                town.stocks[iid] = town.stocks.get(iid,0)+units
                town.wealth -= units*price
                c.wealth += units*price
                paid += units*price
                c.goods[iid] -= units
                if not c.goods[iid]:
                    del c.goods[iid]
        self._move(sold,c.uid,town.uid,minute)
        # Keep the trader's float and at least a quarter of proceeds in cash.
        budget = max(0,c.wealth-c.advance)*3//4
        delivered = set(sold).union(sealed_sales)
        caravan_orders.source_orders(self.economy, c, town, home, minute, delivered)
        budget = caravan_consignments.buy_for_return(self.economy,c,town,home,minute,budget)
        space = max(0,c.capacity-1-sum(c.goods.values())-reserved(self.state,c))
        choices = {}
        for iid in (*TOOLS,*SUPPLIES):
            if iid not in self.economy.registry.items or not space:
                continue
            price = self.economy._import_price(town,iid)
            available = town.stocks.get(iid,0)
            if available<=1 or iid in delivered:
                continue
            if iid in TOOLS:
                demand = max(0,1+home.population//50-home.stocks.get(iid,0))
            else:
                demand = max(0,self.economy.targets.get(iid,30)-home.stocks.get(iid,0))
            if iid in self.economy.foods and town.food_stress>=40:
                continue
            if demand and budget:
                emergency = iid in self.economy.foods and home.food_stress >= 40
                priority = 4 if emergency else 2 if iid in TOOLS else 1
                choices[iid] = (available//2, demand, price, priority, space, budget)
        bought = self._pack(choices)
        for iid, count in bought.items():
            value = count * choices[iid][2]
            town.stocks[iid] -= count
            c.goods[iid] = c.goods.get(iid, 0)+count
            town.wealth += value
            c.wealth -= value
        self._move(bought,town.uid,c.uid,minute)
        self.economy.history.record('trade',
            f'{c.leader} sold {sum(sold.values())} units for {paid}c at {town.name} and bought {sum(bought.values())} for the return.',
            minute,town.region_x,town.region_y,[c.uid,town.uid,home.uid],salience=12)

    def arrive(self, c, route, minute):
        state = self.state
        home = state.settlements.get(c.home_uid)
        if not home or not route:
            caravan_orders.broken(self.economy,c,minute)
            c.status = 'lost'
            return
        stop = state.settlements[c.destination]
        sealed_sales = caravan_orders.arrive(self.economy, c, stop, minute)
        if self.economy.route_planner and route.toll_copper:
            toll = self.economy.route_planner.collect_toll(route.physical_route_id,
                min(route.toll_copper,c.wealth),home.faction_id)
            c.toll_paid += toll
            c.wealth -= toll
        if c.leg_index+1==len(c.legs):
            from .merchant_counters import unload_charter
            private = unload_charter(self.economy.commerce, home, c, route, minute)
            self._move(c.goods,c.uid,home.uid,minute)
            for iid,units in c.goods.items():
                home.stocks[iid] = home.stocks.get(iid,0)+units
            sponsor = state.npcs.get(c.sponsor_uid)
            if sponsor and sponsor.alive:
                fee = min(c.wealth,c.advance)+max(0,c.wealth-c.advance)//10
                sponsor.wealth += fee
                c.wealth -= fee
            home.wealth += c.wealth
            detail = f' and supplied {private} street stalls' if private else ''
            self.economy.history.record('caravan_return',
                f'{c.leader} delivered {sum(c.goods.values())} goods and {c.wealth}c to {home.name}{detail}.',
                minute,home.region_x,home.region_y,[c.uid,home.uid],salience=12)
        else:
            leg = c.leg_index+1
            next_route = state.trade_routes.get(c.legs[leg])
            if not next_route or next_route.origin!=c.destination:
                caravan_orders.broken(self.economy,c,minute)
                c.status = 'lost'
                return
            if leg==len(c.legs)//2:
                self._market(c,state.settlements[c.market_uid],home,minute,sealed_sales)
            returning = leg>=len(c.legs)//2
            uid = state.uid('caravan')
            # Each leg has an arrival record for disease transport. Transfer
            # ownership to the next leg once, clearing the prior manifest.
            self._move(c.goods,c.uid,uid,minute)
            target = home if returning else state.settlements[c.market_uid]
            if leg != len(c.legs)//2:
                caravan_orders.source_orders(self.economy, c, stop, target, minute)
            state.caravans[uid] = replace(c,uid=uid,origin=next_route.origin,
                destination=next_route.destination,route_id=next_route.uid,depart_minute=minute,
                arrive_minute=minute+max(180,next_route.travel_minutes)+2*STOP_MINUTES,
                returning=returning,status='traveling',pathogen_load={},leg_index=leg,
                held_minutes=0,halt_until=0,checked_minute=minute,cargo_value=self._value(target,c.goods))
            caravan_orders.next_leg(state, c, state.caravans[uid])
            from .water_freight import passage_delay
            state.caravans[uid].arrive_minute += passage_delay(self.economy, next_route, c.goods, minute, uid)
            next_route.last_used_minute = minute
        c.goods = {}
        c.cargo_value = c.wealth = 0

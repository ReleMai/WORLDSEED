"""One read-only supply snapshot per town during a reservation pass."""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from unittest.mock import patch

from tools.blood_terrain.labor_stock import stock_orders
from worldseed.systems.activities import ActivitySystem
from worldseed.systems.physical_goods import SettlementPhysicalGoodsSystem
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.professions_supply import WorkshopSupply
from worldseed.systems.professions import SettlementProfessionSystem
from worldseed.world.world import World


def _salvage_sources(registry):
    """Retain the reference scrap ID order within each possible output."""
    sources = defaultdict(list)
    for scrap, definition in sorted(getattr(registry, "salvage", {}).items()):
        for item, limits in definition.yields.items():
            sources[item].append((scrap, definition, int(limits[0])))
    return sources


def _stores(jobs, properties, npc):
    return tuple(c for prop in sorted({npc.home_id, npc.workplace_id} - {""})
                 for c in properties.get(prop, ())
                 if not c.interior_space_id or jobs.storage_access is not None)


def _market_key(jobs, economy, town, day):
    # Content definitions are fixed for the unmodded session. Compare live
    # quotes, stock, knowledge, demand and buyer population by value.
    return (day, town.uid, town.population, tuple(town.stocks.items()), tuple(town.prices.items()),
            tuple(town.knowledge), tuple(economy.targets.items()), jobs.salvaging is not None,
            jobs.commerce is not None, jobs.storage_access is not None)


def _worker_key(jobs, town, occupation, context):
    workers, properties = context
    result = []
    for npc in workers.get(occupation, ()):
        stores = _stores(jobs, properties, npc)
        cargo = tuple((id(c), c.property_id, c.interior_space_id, tuple(c.items.items())) for c in stores)
        # A cook or healer can draw on the other live members of a household.
        budget = jobs.commerce.input_budget(npc, town) if jobs.commerce else max(0, int(npc.wealth))
        result.append((id(npc), npc.uid, npc.occupation, npc.home_id, npc.workplace_id, budget,
                       tuple(npc.inventory.items()), tuple(npc.skills.items()), tuple(npc.equipment.items()), cargo))
    return result


def _prime(sim, api, residents, original):
    """Stage one nearby town's materials without reading terrain or claiming a job."""
    if not residents or api.client is None:
        return None, {}
    jobs, economy = sim.professions, sim.economy
    day = sim.clock.minute // 1440
    town = next((economy.state.settlements[n.settlement_id] for n in residents
                 if n.work_assignment_day != day and n.settlement_id in economy.state.settlements), None)
    if town is None or any(r.settlement_id == town.uid and r.assigned_day == day
                           for r in economy.state.labor_reservations.values()):
        return None, {}
    context = economy._labor_supply_context(town)
    workers, properties = context
    if (sum(map(len, workers.values())) > 256 or sum(map(len, properties.values())) > 4096
            or len(town.stocks) + len(town.prices) > 8192):
        return None, {}
    groups = defaultdict(list)
    for proc in economy.registry.settlement_processes.values():
        if proc.occupation in workers:
            groups[proc.occupation].append(proc)
    if sum(len(workers[role])*len(rows) for role, rows in groups.items()) > 4096:
        return None, {}
    snapshot = _Reservation(jobs, economy, town, api)
    primed = {}
    for role, processes in groups.items():
        snapshot.prepare({role: processes}, context, original)
        if snapshot.results:
            primed[role] = _worker_key(jobs, town, role, context), snapshot.results
            api.stats["primed"] += len(snapshot.results)
            snapshot.results = {}
    return _market_key(jobs, economy, town, day), primed


class _Reservation:
    """Never reused between towns, reservation attempts or subsequent shifts."""
    def __init__(self, jobs, economy, town, api):
        self.jobs, self.economy, self.town, self.api = jobs, economy, town, api
        self.sources = None
        self.tagged = {}
        self.quotes = {}
        self.results = {}
        self.primed = {}
        self.public = None
        self.needs = None

    def market(self, iid):
        if self.jobs.commerce is None:
            return 0, 0
        if iid in self.quotes:
            return self.quotes[iid]
        stock = max(0, self.town.stocks.get(iid, 0))
        price = self.jobs.commerce.economy.trade_price(self.town.uid, iid, True) if stock else 0
        if len(self.quotes) < 2048:
            self.quotes[iid] = stock, price
        return stock, price

    def _worker(self, npc, stores, processes, packed, cases):
        jobs, town = self.jobs, self.town
        if any(q < 0 for q in npc.inventory.values()):
            return False
        supply = WorkshopSupply(jobs.registry, npc, stores, town.stocks if jobs.commerce is not None else None,
                                tagged=self.tagged)
        own = supply.owned
        mass, volume = jobs.goods.inventory_load(npc)
        max_mass, max_volume = jobs.goods.carry_capacity(npc)
        budget = jobs.commerce.input_budget(npc, town) if jobs.commerce else max(0, int(npc.wealth))
        equipped = set(getattr(npc, "equipment", {}).values())
        alternatives = {}
        for proc in processes:
            # Keep catalysts, substitutes and tool selection in the game's
            # existing recipe resolver. Tagged inputs can overlap.
            required = jobs._recipe_requirements(npc, town, proc, stores, supply=supply)
            if required is None:
                self.results[npc.uid, proc.id] = (npc, proc, stores, 0, None)
                continue
            if len(required) > 128:
                return False
            cases.append((npc, proc, stores, required))
            packed.extend((max_mass-mass, max_volume-volume, budget, len(required)))
            for iid, qty in required.items():
                item = jobs.registry.items.get(iid)
                if (item is None or not 0 <= qty <= 1_000_000
                        or item.mass_g < 0 or item.volume_ml < 0):
                    return False
                count = own.get(iid, 0)
                market, price = self.market(iid) if count < qty else (0, 0)
                options = ()
                if (count < qty and iid in self.sources and
                        (iid in proc.inputs or getattr(jobs._process_recipe(proc), "input_tags", None))):
                    if iid not in alternatives:
                        choices = []
                        for scrap, definition, minimum in self.sources[iid]:
                            if minimum < 1:
                                return False
                            # Even one recovered piece must come from somewhere.
                            if not own.get(scrap) and (jobs.commerce is None or not town.stocks.get(scrap)):
                                continue
                            if scrap not in equipped and jobs._salvage_tool_bonus(npc, definition, scrap) is not None:
                                choices.extend((minimum, own.get(scrap, 0), *self.market(scrap)))
                        alternatives[iid] = choices
                    options = alternatives[iid]
                packed.extend((qty, npc.inventory.get(iid, 0), count, item.mass_g, item.volume_ml,
                               market, price, len(options)//4))
                packed.extend(options)
                if len(packed) > 240000:
                    return False
        return True

    def prepare(self, groups, context, original):
        """One packet per town. No issuer spends a budget during quoting."""
        workers, properties = context
        if sum(len(workers.get(role, ())) * len(rows) for role, rows in groups.items()) > 8192:
            self.api.stats["fallback"] += 1
            return
        if self.sources is None:
            self.sources = _salvage_sources(self.jobs.registry) if self.jobs.salvaging is not None else {}
        packed, cases = [], []
        for role, processes in groups.items():
            prepared = self.primed.pop(role, None)
            if prepared and prepared[0] == _worker_key(self.jobs, self.town, role, context):
                self.results.update(prepared[1])
                self.api.stats["reused"] += len(prepared[1])
                continue
            relevant = [p for p in processes if (not p.knowledge or p.knowledge in self.town.knowledge)
                        and self.town.stocks.get(p.priority_good, 0) < self.economy.targets.get(p.priority_good, 30)
                        and self.jobs._supports_process(p)]
            if not relevant:
                continue
            for npc in workers.get(role, ()):
                stores = _stores(self.jobs, properties, npc)
                if not self._worker(npc, stores, relevant, packed, cases):
                    self.results.clear()
                    self.api.stats["fallback"] += 1
                    return
        if not cases:
            return

        def decode(values):
            if any(flag not in (0, 2, 3) for flag in values):
                raise ValueError("invalid labor readiness")
            return list(values)

        def reference():
            return [int(original(npc, self.town, proc, stores, False)) +
                    2*int(original(npc, self.town, proc, stores, True))
                    for npc, proc, stores, _ in cases]

        results = self.api.attempt("supplies", [0], packed, len(cases), decode, reference)
        if results is None:
            self.results.clear()
            return
        self.api.stats["candidates"] += len(cases)
        for (npc, proc, stores, required), flags in zip(cases, results, strict=True):
            self.results[npc.uid, proc.id] = (npc, proc, stores, flags, required)


@contextmanager
def _workplace_quotes(jobs, api):
    """Share the same prepared workplace while comparing recipes in one pass."""
    acts = jobs.activities
    if (api.client is None or type(acts) is not ActivitySystem or type(acts.world) is not World
            or type(acts.physicalization) is not SettlementPhysicalizationSystem):
        yield
        return
    physical = acts.physicalization
    original = acts.work_affordances
    cache = {}

    def fixtures(npc, town):
        # The assignment pass only reads prepared work cells and never
        # claims a fixture. Actual activity planning always rechecks the site.
        key = (town.uid, npc.occupation, npc.workplace_id, acts.world.revision, physical.revision)
        rows = cache.get(key)
        if rows is None:
            rows = original(npc, town)
            if len(cache) < 256:
                cache[key] = rows
        elif api.verify and rows != original(npc, town):
            raise AssertionError("workplace changed during labor allocation")
        return rows

    # Hundreds of recipes can ask if an output fits in the same chest.
    # Keep only the weight calculation. Capacity and per-item limits stay live.
    goods = getattr(jobs, "goods", None)
    if type(goods) is not SettlementPhysicalGoodsSystem:
        with patch.object(acts, "work_affordances", fixtures):
            yield
        return
    weigh = goods._container_load
    loads = {}

    def weighed(store):
        fingerprint = tuple(store.items.items())
        previous = loads.get(id(store))
        if previous is not None and previous[0] == fingerprint:
            if api.verify and previous[1] != weigh(store):
                raise AssertionError("workplace stock load changed during allocation")
            return previous[1]
        result = weigh(store)
        if len(loads) < 256 and len(fingerprint) <= 256:
            loads[id(store)] = fingerprint, result
        return result

    with patch.object(acts, "work_affordances", fixtures), patch.object(goods, "_container_load", weighed):
        yield


def install_supply(scope, sim, api, residents):
    jobs, economy = sim.professions, sim.economy
    reserve, offers = economy._reserve_labor, economy._local_assignment
    original = jobs._materials_available
    requirements = jobs._recipe_requirements
    missing = economy._recipe_missing
    current = None
    key, primed = _prime(sim, api, residents, original)
    public = stock_orders(economy, economy.state.settlements[key[1]], api, missing) if key else None

    def reservation(town, day, supply_context=None):
        nonlocal current, primed, public
        previous = current
        current = _Reservation(jobs, economy, town, api) if api.client is not None else None
        if public is not None and key[1] == town.uid:
            if current is not None and key == _market_key(jobs, economy, town, day):
                current.primed, current.public = primed, public
            primed = {}
            public = None
        try:
            with _workplace_quotes(jobs, api):
                return reserve(town, day, supply_context)
        finally:
            current = previous

    def stock_missing(town, proc):
        if current is not None and current.town is town and api.client is not None:
            if current.public is None:
                current.public = stock_orders(economy, town, api, missing, current.needs)
            cached = current.public.get(proc.id)
            if cached and cached[0] is proc:
                if api.verify and cached[1] != missing(town, proc):
                    raise AssertionError(f"public stock availability differs for {proc.id}")
                return cached[1]
        return missing(town, proc)

    def occupation(town, day, processes, supply_context, capacity, needs=None):
        if current is not None and current.town is town and current.needs is None and needs is not None:
            current.needs = needs
            groups = defaultdict(list)
            for proc in economy.registry.settlement_processes.values():
                if proc.id in needs and proc.occupation in supply_context[0]:
                    groups[proc.occupation].append(proc)
            if groups:
                current.prepare(groups, supply_context, original)
        return offers(town, day, processes, supply_context, capacity, needs)

    def quoted_case(npc, town, proc, stores):
        if current is None or current.town is not town or api.client is None or stores is None:
            return None
        case = current.results.get((npc.uid, proc.id))
        if (case and case[0] is npc and case[1] is proc and len(case[2]) == len(stores)
                and (all(a is b for a,b in zip(stores,case[2])) or
                     sorted(map(id, stores)) == sorted(map(id, case[2])))):
            return case
        return None

    def ingredients(npc, town, proc, owned_containers=None, *, supply=None):
        # Quoting replacement cost immediately after testing availability
        # needs the same material choices, including tools and catalysts.
        if supply is None and (case := quoted_case(npc, town, proc, owned_containers)):
            if api.verify and case[4] != requirements(npc, town, proc, owned_containers):
                raise AssertionError(f"ingredient choice differs for {npc.uid} and {proc.id}")
            return None if case[4] is None else case[4].copy()
        return requirements(npc, town, proc, owned_containers, supply=supply)

    def materials(npc, town, proc, own_containers, allow_salvage):
        if api.client is not None and current is not None and current.town is town:
            case = quoted_case(npc, town, proc, own_containers)
            if case:
                answer = bool(case[3] & (2 if allow_salvage else 1))
                if api.verify and answer != original(npc, town, proc, own_containers, allow_salvage):
                    raise AssertionError(f"material supply differs for {npc.uid} and {proc.id}")
                api.stats["checks"] += 1
                return answer
        return original(npc, town, proc, own_containers, allow_salvage)

    if type(jobs) is SettlementProfessionSystem:
        can_supply = jobs.can_supply_process

        def supplied(npc, town, proc, owned_containers=None, *, allow_salvage=True):
            # Only reject from a negative result. Available supplies still
            # need the original role, workstation and property checks.
            if (current is not None and current.town is town and api.client is not None
                    and owned_containers is not None):
                case = current.results.get((npc.uid, proc.id))
                if (case and case[0] is npc and case[1] is proc
                        and not case[3] & (2 if allow_salvage else 1)):
                    # Both callers in the allocation loop supply the worker's
                    # own subset. A different subset cannot use this quote.
                    if len(case[2]) == len(owned_containers) and case[2] == tuple(owned_containers):
                        if api.verify and can_supply(npc, town, proc, owned_containers, allow_salvage=allow_salvage):
                            raise AssertionError("skipped an available worker")
                        api.stats["checks"] += 1
                        return False
            return can_supply(npc, town, proc, owned_containers, allow_salvage=allow_salvage)

        scope.enter_context(patch.object(jobs, "can_supply_process", supplied))

    scope.enter_context(patch.object(jobs, "_recipe_requirements", ingredients))
    scope.enter_context(patch.object(economy, "_reserve_labor", reservation))
    scope.enter_context(patch.object(economy, "_recipe_missing", stock_missing))
    scope.enter_context(patch.object(economy, "_local_assignment", occupation))
    scope.enter_context(patch.object(jobs, "_materials_available", materials))

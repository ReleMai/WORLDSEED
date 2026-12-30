"""Worker allocation and stable ordering of physical job candidates."""
from __future__ import annotations

from collections import defaultdict
from itertools import chain, islice
from unittest.mock import patch

from worldseed.systems.furniture_storage import storage_preference
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.workshops import STATION_PIECE_ALIASES


def _occupations(scope, economy, api):
    demand = economy._labor_demand
    shares = economy._labor_shares
    slots = economy._representative_slots
    # The session may already have a decision adapter on the instance.
    # Compare with the Python authority and never retry a rejected packet.
    best_offer = type(economy)._best_work_offer

    def needs(town, processes, pressure):
        """Submit a whole town's shortages before any crew can be promised."""
        def reference():
            return demand(town, processes, pressure)

        if not processes or not api.client or len(processes) > 4096:
            return reference()
        packed = []
        for proc in processes:
            target = economy.targets.get(proc.priority_good, 30)
            stock = town.stocks.get(proc.priority_good, 0)
            bonus = pressure.get(proc.priority_good, 0)
            kind = 2 if proc.named_only else int(bool(proc.recipe_id))
            known = int(not proc.knowledge or proc.knowledge in town.knowledge)
            if (min(target, stock, bonus) < 0 or target + bonus > 2147483647 or len(proc.inputs) > 4096
                    or len(packed) + 6 + 2*len(proc.inputs) > 240000):
                api.stats["fallback"] += 1
                return reference()
            packed.extend((target, stock, bonus, kind, known, len(proc.inputs)))
            for iid, qty in proc.inputs.items():
                packed.extend((town.stocks.get(iid, 0), qty))

        def decode(values):
            result = {}
            for i, proc in enumerate(processes):
                local, score, supplied = values[3*i:3*i+3]
                if (not 0 <= score <= max(0, local) or supplied not in (0, 1) or
                        (score and (proc.named_only or proc.knowledge and proc.knowledge not in town.knowledge))):
                    raise ValueError("invalid labor demand")
                result[proc.id] = local, score, bool(supplied)
            return result

        result = api.attempt("demand", [8], packed, 3*len(processes), decode, reference)
        if result is None:
            return reference()
        api.stats["jobs"] += len(processes)
        return result

    def offer(offers):
        # Consume the game generator exactly once, including worker-specific
        # station, crop and quote checks. Bound the prefix for modded towns.
        iterator = iter(offers)
        choices = list(islice(iterator, 8193))
        if len(choices) > 8192 or api.client is None:
            api.stats["fallback"] += 1
            return best_offer(chain(choices, iterator))
        if len(choices) < 2:
            return best_offer(choices)
        processes = {pid: i for i, pid in enumerate(sorted({r[2] for r in choices}))}
        workers = {uid: i for i, uid in enumerate(sorted({r[3] for r in choices}))}
        packed = []
        for priority, demand, pid, uid in choices:
            packed.extend((priority, demand, processes[pid], workers[uid]))

        def decode(values):
            index = values[0]
            if not 0 <= index <= len(choices):
                raise ValueError("invalid local order")
            if not index:
                if any(priority and (demand > 0 or priority > 1) for priority, demand, *_ in choices):
                    raise ValueError("skipped executable order")
                return ()
            priority, demand, pid, uid = choices[index-1]
            if not priority or (demand <= 0 and priority <= 1):
                raise ValueError("unavailable local order")
            return pid, uid

        result = api.attempt("offers", [6], packed, 1, decode, lambda: best_offer(choices) or ())
        return best_offer(choices) if result is None else result or None

    def allocate(scores, available, process_id, worker_uid, preferred):
        def reference():
            return shares(scores, available, process_id, worker_uid, preferred)

        if not scores or api.client is None:
            return reference()
        if len(scores) > 4096 or available <= 0:
            api.stats["fallback"] += 1
            return reference()
        suppliers = economy._supplied_labor_workers
        numbers = {worker_uid: 0} if worker_uid else {}
        candidates, packed = [], []
        lead = -1
        for i, (score, proc) in enumerate(scores):
            if score <= 0 or proc.workers < 1:
                api.stats["fallback"] += 1
                return reference()
            if proc.id == process_id:
                lead = i
            allowed = suppliers.get(proc.id)
            if allowed is None:
                candidates.append(None)
                packed.extend((score, proc.workers, -1))
                continue
            if len(allowed) > 4096 or len(packed) + len(allowed) + 3 > 240000:
                api.stats["fallback"] += 1
                return reference()
            ordered = sorted(allowed, key=lambda uid: (preferred.get(uid) != proc.id, uid))
            candidates.append(ordered)
            packed.extend((score, proc.workers, len(ordered)))
            packed.extend(numbers.setdefault(uid, len(numbers)) for uid in ordered)
        if len(numbers) > 4096:
            api.stats["fallback"] += 1
            return reference()
        params = (4, available, len(scores), lead, numbers.get(worker_uid, -1))
        words = 1 + len(packed) - 2*len(scores)

        def decode(values):
            count = values[0]
            if not 1 <= count <= len(scores):
                raise ValueError("invalid crew count")
            plan, reserved = [], set()
            at = 1 + len(scores)
            left = available
            minimum = min(proc.workers for _, proc in scores)
            for i in range(count):
                proc = scores[i][1]
                size = values[1+i]
                if not 0 <= size <= left or size % proc.workers or (i and left < minimum):
                    raise ValueError("invalid crew size")
                chosen = None
                if candidates[i] is not None:
                    marks = values[at:at+len(candidates[i])]
                    at += len(marks)
                    chosen = {uid for uid, mark in zip(candidates[i], marks, strict=True) if mark}
                    if (any(m not in (0, 1) for m in marks) or size != len(chosen)*proc.workers
                            or not chosen.isdisjoint(reserved)):
                        raise ValueError("invalid supplier binding")
                    reserved.update(chosen)
                if i == lead:
                    reserved.add(worker_uid)
                left -= size
                plan.append((proc, size, chosen))
            if count != len(scores) and left >= minimum:
                raise ValueError("incomplete crew allocation")
            return plan

        plan = api.attempt("shares", params, packed, words, decode, reference)
        return reference() if plan is None else plan

    def bind(rows, representatives, supplied, preferred, day):
        def reference():
            return slots(rows, representatives, supplied, preferred, day)

        if api.client is None or not rows or not representatives:
            return reference()
        if len(rows) > 4096 or len(representatives) > 32768:
            api.stats["fallback"] += 1
            return reference()
        by_role = defaultdict(list)
        packed, candidates = [], []
        processes = economy.registry.settlement_processes
        for i, row in enumerate(rows):
            if row.process_id not in processes or row.workers <= 0:
                api.stats["fallback"] += 1
                return reference()
            limit = max(1, row.workers // max(1, processes[row.process_id].workers))
            packed.extend((limit, row.workers, int(row.process_id in supplied)))
            by_role[row.occupation].append(i)
        for npc in representatives:
            choices = []
            if not npc.employment or npc.employment["reserved_day"] != day:
                for i in by_role[npc.occupation]:
                    pid = rows[i].process_id
                    if pid not in supplied or npc.uid in supplied[pid]:
                        choices.append(i)
            if len(packed) + 1 + len(choices) > 240000:
                api.stats["fallback"] += 1
                return reference()
            candidates.append(choices)
            packed.append(len(choices))
            selected = preferred.get(npc.uid)
            packed.extend(2*i + int(rows[i].process_id == selected) for i in choices)

        def decode(values):
            used = [0] * len(rows)
            for index, choices in zip(values, candidates, strict=True):
                if index == -1:
                    if any(used[i] < packed[3*i] for i in choices):
                        raise ValueError("skipped available representative job")
                    continue
                if index not in choices or used[index] >= packed[3*index]:
                    raise ValueError("invalid worker assignment")
                used[index] += 1
            return list(values)

        result = api.attempt("bindings", [2, len(rows)], packed, len(representatives), decode, reference)
        if result is None:
            return reference()
        api.stats["representatives"] += len(result)
        return result

    scope.enter_context(patch.object(economy, "_labor_demand", needs))
    scope.enter_context(patch.object(economy, "_best_work_offer", offer))
    scope.enter_context(patch.object(economy, "_labor_shares", allocate))
    scope.enter_context(patch.object(economy, "_representative_slots", bind))


def _workplace_index(scope, jobs, economy, api):
    """Keep one plan's static placements. Never cache standing space or locks."""
    physical = jobs.physicalization
    activities = jobs.activities
    if not hasattr(physical, "revision") or not hasattr(activities, "_workplace_pieces"):
        return
    pieces = activities._workplace_pieces
    stations = jobs._station_ids
    available = economy._station_available
    previous = plan = None
    by_property, by_station = defaultdict(list), defaultdict(set)
    buildings = defaultdict(set)

    def ready(skeleton):
        nonlocal previous, plan
        if api.client is None or len(skeleton.pieces) > 65536:
            return False
        key = physical.revision, len(skeleton.pieces)
        if previous != key or plan is not skeleton.pieces:
            by_property.clear()
            by_station.clear()
            buildings.clear()
            for piece in skeleton.pieces:
                by_property[piece.structure_plan_id].append(piece)
                station = STATION_PIECE_ALIASES.get(piece.piece_id)
                if station:
                    by_station[station].add(piece.uid)
                    buildings[station].add(piece.structure_plan_id)
            previous, plan = key, skeleton.pieces
        return True

    def placements(skeleton, workplace_id):
        if not ready(skeleton):
            return pieces(skeleton, workplace_id)
        result = tuple(by_property.get(workplace_id, ()))
        if api.verify and result != pieces(skeleton, workplace_id):
            raise AssertionError("workplace placement order differs")
        api.stats["workplaces"] += 1
        return result

    def station_ids(skeleton, station):
        if not ready(skeleton):
            return stations(skeleton, station)
        result = by_station.get(station, set())
        if api.verify and result != stations(skeleton, station):
            raise AssertionError("station identity differs")
        return result

    def live_station(skeleton, station, live):
        # A building can be destroyed without relocating any of its pieces.
        if not ready(skeleton):
            return available(skeleton, station, live)
        sites = buildings.get(station)
        result = bool(sites) and (live is None or not sites.isdisjoint(live))
        if api.verify and result != available(skeleton, station, live):
            raise AssertionError("live station availability differs")
        return result

    # Registering household interiors only projects fixture IDs out of the
    # outdoor view. The source skeleton's work pieces are unchanged. Any
    # separate physical revision still forces a full rebuild on next use.
    register = getattr(physical, "register_interior", None)
    if type(physical) is SettlementPhysicalizationSystem:
        def registered(plan):
            nonlocal previous
            before = physical.revision
            result = register(plan)
            if previous is not None and previous[0] == before:
                previous = physical.revision, previous[1]
            return result

        scope.enter_context(patch.object(physical, "register_interior", registered))

    scope.enter_context(patch.object(activities, "_workplace_pieces", placements))
    scope.enter_context(patch.object(jobs, "_station_ids", station_ids))
    scope.enter_context(patch.object(economy, "_station_available", live_station))


def install_jobs(scope, sim, api):
    _occupations(scope, sim.economy, api)
    jobs = sim.professions
    _workplace_index(scope, jobs, sim.economy, api)
    storage = jobs.storage_access
    station_order, best_tree = jobs._station_order, jobs._best_tree

    def order(stage, rows, keys, reference):
        packed = [item for key in keys for item in key]

        def decode(values):
            if sorted(values) != list(range(len(rows))):
                raise ValueError("invalid candidate permutation")
            return [rows[i] for i in values]

        result = api.attempt(stage, [3], packed, len(rows), decode, reference)
        return reference() if result is None else result

    def stations(npc, rows):
        if not 2 <= len(rows) <= 256:
            return station_order(npc, rows)
        names = {uid: i for i, uid in enumerate(sorted({r.target_uid for r in rows}))}
        x, y = int(npc.x), int(npc.y)
        keys = ((abs(x-r.use_x) + abs(y-r.use_y), -r.work_bonus, names[r.target_uid], 0) for r in rows)
        return order("stations", rows, keys, lambda: station_order(npc, rows))

    def tree(rows):
        if not 2 <= len(rows) <= 12:
            return best_tree(rows)
        y, x = rows[0][2:4]
        keys = ((r[0], r[1], r[2]-y, r[3]-x) for r in rows)
        result = order("logging", rows, keys, lambda: sorted(rows, key=lambda r: r[:4]))
        if api.verify and result[0] != best_tree(rows):
            raise AssertionError("selected tree differs")
        return result[0]

    if hasattr(storage, "_storage_order"):
        store_order = storage._storage_order

        def stores(rows, item_ids):
            if not 2 <= len(rows) <= 256:
                return store_order(rows, item_ids)
            ids = {uid: i for i, uid in enumerate(sorted({r.uid for r in rows}))}
            keys = ((int(not r.interior_space_id),
                     storage_preference(r, item_ids, storage.goods.registry) if storage.goods else 0,
                     -r.capacity_volume_ml, ids[r.uid]) for r in rows)
            return order("stores", rows, keys, lambda: store_order(rows, item_ids))

        scope.enter_context(patch.object(storage, "_storage_order", stores))
    scope.enter_context(patch.object(jobs, "_station_order", stations))
    scope.enter_context(patch.object(jobs, "_best_tree", tree))

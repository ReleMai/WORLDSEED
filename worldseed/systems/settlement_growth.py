"""Fund bounded infill on existing streets, keeping generated plans rebuildable."""

from worldseed.core.coords import WorldPos
from worldseed.systems.settlement_access import _fingerprint
from worldseed.systems.settlement_planner import SettlementSkeleton, lodging_capacity

# Plans have supported replayable street infill since v12. Keep the upper
# boundary explicit so a new layout must pass the growth audit before use.
INFILL_VERSIONS = frozenset(range(12, 27))
MAX_LOTS = 4
RANK_POPULATION = {"homestead": 1, "hamlet": 6, "village": 21, "town": 61, "city": 181}
MATERIALS = {"core:wood": 12, "core:stone": 6}
CREW = 3
COST = 36


def valid_development(rows, settlement_id=None):
    if not isinstance(rows, list) or len(rows) > MAX_LOTS:
        return False
    ids = set()
    last = -1
    try:
        for row in rows:
            if (type(row["minute"]) is not int or row["minute"] <= last
                    or type(row["base_population"]) is not int
                    or row["base_population"] != rows[0]["base_population"]
                    or not 1 <= row["base_population"] <= 1200
                    or len(row["roads"]) > 2 or len(row["pieces"]) > 300
                    or len(row["parcels"]) != 1 or len(row["structures"]) != 1):
                return False
            last = row["minute"]
            addition = SettlementSkeleton.from_dict(row)
            if (addition.plan.version not in INFILL_VERSIONS
                    # v21 doubled charter populations for capitals.
                    or (addition.plan.version < 21 and row["base_population"] > 800)
                    or (addition.plan.version == 12 and row["base_population"] not in RANK_POPULATION.values())
                    or addition.plan.version != rows[0]["plan"]["version"]
                    or addition.plan.uid != rows[0]["plan"]["uid"]
                    or settlement_id is not None and addition.plan.settlement_id != settlement_id):
                return False
            structure, parcel = addition.structures[0], addition.parcels[0]
            if len(addition.roads) == 2:
                # V15 allows a second access path only for a second exterior door.
                exits = {(p.x,p.y) for p in addition.pieces if p.role == "entrance"}
                if (addition.plan.version < 15 or len(exits) != 2 or
                        any(r.road_class != "service_path" or not r.polyline
                            or r.settlement_plan_id != addition.plan.uid for r in addition.roads)
                        or any(not any(abs(x-r.polyline[0][0])+abs(y-r.polyline[0][1]) == 1
                                       for r in addition.roads) for x,y in exits)):
                    return False
            if (not structure.uid or structure.uid in ids or structure.entrance not in structure.footprint
                    or structure.settlement_plan_id != addition.plan.uid
                    or parcel.settlement_plan_id != addition.plan.uid
                    or not parcel.access_road_id or not 0 < len(parcel.cells) <= 49
                    or not set(structure.footprint).issubset(parcel.cells)
                    or parcel.structure_ids != [structure.uid]
                    or not addition.rooms or not addition.pieces
                    or any(r.structure_plan_id != structure.uid for r in addition.rooms + addition.pieces)
                    or row["fingerprint"] != _fingerprint(addition)):
                return False
            ids.add(structure.uid)
    except (KeyError, ValueError, IndexError, TypeError, AttributeError):
        return False
    return True


def _append(result, addition):
    plan = result.plan
    lot = addition.parcels[0]
    structure = addition.structures[0]
    if plan.uid != addition.plan.uid or structure.uid in plan.structure_site_ids:
        return
    for key in ("roads", "parcels", "structures", "rooms", "pieces"):
        getattr(result, key).extend(getattr(addition, key))
    plan.parcel_ids.append(lot.uid)
    plan.road_segment_ids.extend(r.uid for r in addition.roads)
    plan.structure_site_ids.append(structure.uid)
    plan.land_use_summary[lot.kind] = plan.land_use_summary.get(lot.kind, 0) + len(lot.cells)
    if structure.function == "residence":
        plan.housing_capacity += lodging_capacity(structure, addition.rooms)
    elif structure.workplace_role:
        role = structure.workplace_role
        plan.workplace_capacity[role] = plan.workplace_capacity.get(role, 0) + max(1, structure.interior_area // 5)
    points = list(lot.cells) + [cell for r in addition.roads for cell in r.polyline]
    if plan.atlas_bounds:
        points.extend((plan.atlas_bounds[:2], plan.atlas_bounds[2:]))
    xs, ys = zip(*points)
    plan.atlas_bounds = min(xs), min(ys), max(xs), max(ys)
    plan.history_projection_revision += 1


def apply_development(base, town):
    """Replay completed lots without planning, realizing terrain or collecting costs."""
    if not town or not town.development:
        return base
    result = SettlementSkeleton.from_dict(base.to_dict())
    for row in town.development:
        _append(result, SettlementSkeleton.from_dict(row))
    result.fingerprint = _fingerprint(result)
    return result


def construction_supplies(stocks, wood, stone):
    """Quote actual building materials, respecting the mason's 2:1 conversion."""
    if stocks.get("core:wood", 0) < wood:
        return None
    # Finished blocks are ready to build with. Leave loose stone for other
    # crafts when possible. An odd final requirement uses a whole block.
    blocks = min(max(0, stocks.get("core:dressed_stone", 0)), (stone + 1) // 2)
    loose = max(0, stone - 2 * blocks)
    if stocks.get("core:stone", 0) < loose:
        return None
    supplies = {"core:wood": wood}
    if blocks:
        supplies["core:dressed_stone"] = blocks
    if loose:
        supplies["core:stone"] = loose
    return supplies


def fund_project(town, supplies, cash, crew, category):
    """Apply one approved quote against public stocks and unassigned labor."""
    for item, count in supplies.items():
        town.stocks[item] -= count
    town.wealth -= cash
    town.labor_pool["general"] -= crew
    town.unemployment = town.labor_pool["general"]
    town.budget[category] = town.budget.get(category, 0) + cash
    town.budget["balance"] = town.budget.get("balance", 0) - cash


def _project_type(town, base, foods):
    if (town.population < 12 or town.food_stress >= 25 or town.wealth < 2*COST
            or town.labor_pool.get("general", 0) < CREW
            or sum(town.stocks.get(i, 0) for i in foods) < town.population):
        return None
    # Commission the next residence when at most one household can still
    # move in. Population growth is itself capped at the existing bed count.
    if town.population + 4 >= base.plan.housing_capacity:
        return "residence"
    # Require repeated scarcity and a local source of grain before adding an oven.
    if ("farming" in town.resource_specializations and town.stocks.get("core:wheat", 0) >= 12
            and not any(s.function == "bakery" and not s.destroyed for s in base.structures)):
        prices = town.market_history.get("core:bread", [])[-7:]
        if len(prices) == 7 and all(q < 3 for _, _, q in prices):
            return "bakery"
    return None


def _find_lot(sim, town, base, function):
    """Consider at most 24 free street frontages inside the active region."""
    from worldseed.world.regional_plan import SettlementPlanState
    planner = sim.settlement_planner
    plan = base.plan
    roads = planner._road_cell_set(base.roads)
    reserved = set(plan.common_cells) | {p for lot in base.parcels for p in lot.cells}
    reserved.update((p.x, p.y) for p in base.pieces)
    occupied = reserved | roads
    state = sim.state

    def blocked(center, cells):
        # Carcasses, portable chests and animal homes are UID keyed. Check
        # their spatial buckets once per lot alongside the cell-keyed maps.
        x, y = center
        bounds = x - 3, y - 3, x + 3, y + 3, 0
        return ((sim.player_pos.z == 0 and (sim.player_pos.x, sim.player_pos.y) in cells)
                or sim.npcs.nearby_npcs(WorldPos(x, y, 0), 3)
                or any(table.near_rect(*bounds) for table in (
                    state.creatures, state.structures, state.crops, state.ground_piles,
                    state.containers, state.carcasses, state.fires, state.animal_homes, state.fluids))
                or any(sim.settlement_physicalization.cell_at(WorldPos(*cell, 0))
                       for cell in sorted(cells)))

    attempts = 0
    for road in sorted(base.roads, key=lambda r: r.uid):
        if road.road_class == "service_path":
            continue
        for x, y in road.polyline:
            for dx, dy in ((0,4),(4,0),(0,-4),(-4,0)):
                center = (x+dx, y+dy)
                if ((center[0]//512,center[1]//512) != (town.region_x,town.region_y)
                        or not all(11 <= coord % 512 <= 500 for coord in center)):
                    continue
                cells = planner._rect(center, 7, 7)
                if cells & occupied:
                    continue
                attempts += 1
                if attempts > 24:
                    return None
                if blocked(center, cells):
                    continue
                slot = "infill:" + function
                kind = "residential" if function == "residence" else "industrial"
                lot = planner._parcel(plan.uid, slot, kind, "home_lot" if kind == "residential" else function,
                                      center, 7, 7, forbidden=reserved, road_cells=roads,
                                      access_road_id=road.uid, min_legal_ratio=100)
                if not lot:
                    continue
                street = list(base.roads)
                result = planner._plan_building(lot, street, slot=slot, function=function,
                                                archetype=plan.archetype, large=False)
                if not result:
                    continue
                structure, rooms, pieces = result
                new_roads = street[len(base.roads):]
                if (any(cell not in cells and cell not in roads for r in new_roads for cell in r.polyline)
                        or any((p.x,p.y) not in cells for p in pieces)):
                    continue
                lot.structure_ids.append(structure.uid)
                header = SettlementPlanState(plan.uid, town.uid, plan.version, plan.anchor_x, plan.anchor_y, plan.archetype)
                return SettlementSkeleton(header, new_roads, [lot], [structure], rooms, pieces)
    return None


def develop_town(sim, town, minute):
    physical = sim.settlement_physicalization
    base = physical.skeleton_for(town.uid)
    if not base or base.plan.version not in INFILL_VERSIONS or len(town.development) >= MAX_LOTS:
        return False
    if town.development and minute-town.development[-1]["minute"] < 30*1440:
        return False
    function = _project_type(town, base, sim.economy.foods)
    supplies = construction_supplies(town.stocks, MATERIALS["core:wood"], MATERIALS["core:stone"])
    if not function or not supplies:
        return False
    addition = _find_lot(sim, town, base, function)
    if not addition:
        return False
    row = addition.to_dict()
    row.update(minute=minute, base_population=base.founding_population or RANK_POPULATION[base.plan.rank])
    if not valid_development([row], town.uid):
        raise ValueError("Invalid infill plan")
    result = SettlementSkeleton.from_dict(base.to_dict())
    _append(result, addition)
    result.fingerprint = _fingerprint(result)
    town.development.append(row)
    fund_project(town, supplies, COST, CREW, "construction")
    from .meal_quality import move
    move(sim.state, supplies, town.uid)
    physical.extend_active(result, addition)
    sim.settlement_population.reconcile_active([town])
    sim.settlement_population.bind_settlement(town, reposition_unbound=False)
    sim.civics.ensure_settlement(town.uid)
    sim.property_storage.sync_active()
    sim.property_security.sync_active()
    sim.households.sync(town.uid)
    costs = ", ".join(f"{qty} {iid.split(':')[-1].replace('_', ' ')}" for iid, qty in supplies.items())
    sim.history.record("construction", f"{town.name} built a {function} using {COST}c, {costs}.",
                       minute, town.region_x, town.region_y, [town.uid], salience=45)
    return True

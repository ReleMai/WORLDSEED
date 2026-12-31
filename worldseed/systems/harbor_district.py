"""Shipyard and quay parcels on the same landing used by commercial shipping."""
from collections import Counter
from dataclasses import dataclass

from worldseed.core.coords import WorldPos
from worldseed.world.regional_plan import (LandUseParcel, RoadSegmentPlan,
                                          StructurePlanState, stable_plan_uid)
from .ocean_routes import port_approach
from .settlement_works import _public_site


@dataclass(frozen=True, slots=True)
class HarborSite:
    shipyard: StructurePlanState
    dock: StructurePlanState
    warehouse: WorldPos
    pier: WorldPos


def harbor_site(skeleton):
    """Read existing structures only. Work happens outside the south door."""
    if getattr(getattr(skeleton, "plan", None), "version", 0) < 21:
        return None
    live = {s.function: s for s in skeleton.structures if s.function in ("shipyard", "dock")
            and not s.destroyed and getattr(s, "condition", 100) > 0 and s.entrance}
    if "shipyard" in live and "dock" in live:
        yard, dock = live["shipyard"], live["dock"]
        x, y = yard.entrance
        return HarborSite(yard, dock, WorldPos(x, y+1), WorldPos(*dock.entrance))


def _distance(a, b):
    return abs(a[0]-b[0]) + abs(a[1]-b[1])


def _yard(d, street, quay, excluded):
    """Prefer a south-facing frontage on the first street behind the quay."""
    left, top, right, bottom = d.bounds
    near = sorted((c for c in street if _distance(c, quay) <= 32),
                  key=lambda p: (_distance(p, quay), p))
    for size in (9, 7):
        radius = size//2
        for dx, dy in ((0,-1), (1,0), (-1,0), (0,1)):
            for x, y in near:
                center = a, b = (x + dx*(radius+1), y + dy*(radius+1))
                if not left+radius <= a <= right-radius or not top+radius <= b <= bottom-radius:
                    continue
                cells = d.planner._rect(center, size, size)
                if not cells.isdisjoint(street) or not cells.isdisjoint(excluded):
                    continue
                lot = d.planner._parcel(d.plan.uid, "shipwright", "industrial", "shipyard",
                    center, size, size, forbidden=excluded, road_cells=street, min_legal_ratio=100)
                if lot:
                    return lot, (x, y)


def reserve_waterfront(d, roads, network, parcels, occupied, reserved):
    """Survey only if a real sea lane can use the water and dry access can
    reach an existing road. Commit the two lots and the road together.
    """
    plan, planner = d.plan, d.planner
    if plan.rank == "homestead" or not network:
        return
    approach = port_approach(planner.world.generator, (plan.anchor_x, plan.anchor_y))
    if not approach:
        return
    water = x, y = approach[0]
    left, top, right, bottom = d.bounds
    excluded = occupied | reserved | d.wall

    def usable(p):
        a, b = p
        return (left <= a <= right and top <= b <= bottom and p not in excluded
                and planner._legal(a, b))

    # Start at the exact wet endpoint. Only the landward apron and dry loading
    # place are walkable. No collision override or player pier is introduced.
    ends = sorted(((x-1,y), (x+1,y), (x,y-1), (x,y+1)),
                  key=lambda p: (_distance(p, d.center), p))
    for gate in ends:
        if not usable(gate):
            continue
        path = ([gate] if gate in network else
                planner._service_path(gate, network, excluded-network, limit=96))
        if path[-1] not in network or any(not usable(p) and p not in network for p in path):
            continue
        u, v = gate
        dx, dy = u - water[0], v - water[1]
        deck = [gate]
        for i in range(4):
            for side in (0, -1, 1, -2, 2):
                cell = u + dx*i - dy*side, v + dy*i + dx*side
                if cell != gate and usable(cell) and any(_distance(p, cell) == 1 for p in deck):
                    deck.append(cell)
        if len(deck) < 4:
            continue
        yard = _yard(d, network.union(path), gate, excluded.union(deck))
        if not yard:
            continue
        workshop, frontage = yard
        if len(path) > 1:
            uid = stable_plan_uid("road", plan.uid, "quay", path)
            roads.append(RoadSegmentPlan(uid, settlement_plan_id=plan.uid,
                road_class="road", polyline=path, surface="packed_earth"))
            network.update(path)
        workshop.access_road_id = next(r.uid for r in roads if frontage in r.polyline)
        dock = LandUseParcel(stable_plan_uid("parcel", plan.uid, "dock", deck), plan.uid,
                             kind="transport", purpose="dock", cells=deck,
                             access_road_id=next(r.uid for r in roads if gate in r.polyline))
        parcels.extend((workshop, dock))
        occupied.update(deck)
        occupied.update(workshop.cells)
        return


def fit_pier(d, parcels, structures, pieces):
    pier = next((p for p in parcels if p.purpose == "dock"), None)
    if not pier:
        return
    props = [(cell, "core:dock_walk_piece", "floor") for cell in pier.cells]
    _public_site(d.plan, parcels, structures, pieces, "dock", pier.cells,
                 pier.cells[0], pier.access_road_id, props, parcel=pier)
    structures[-1].workplace_role = "dock_porter"


def hire_shore_workers(skeleton, residents, recruits):
    """Reserve actual new representatives without changing an existing career."""
    harbor = harbor_site(skeleton)
    if not harbor:
        return
    free = [n for n in recruits if n.alive and n.age >= 18 and n.occupation not in ("guard", "merchant")]
    counts = Counter(n.occupation for n in (*recruits, *residents) if n.alive and n.age >= 16)
    posts = (("carpenter", harbor.shipyard), ("dock_porter", harbor.dock),
             ("sailor", harbor.dock), ("dock_porter", harbor.dock))
    occupied = Counter(n.occupation for n in residents
                       if n.alive and n.workplace_id in (harbor.shipyard.uid, harbor.dock.uid))
    for role, workplace in posts:
        if occupied[role]:
            occupied[role] -= 1
            continue
        if not free:
            break
        worker = min(free, key=lambda n: (n.occupation != role, n.occupation != "unemployed",
                                          counts[n.occupation] <= 1, n.uid))
        free.remove(worker)
        counts[worker.occupation] -= 1
        worker.occupation = role
        worker.workplace_id = workplace.uid
        counts[role] += 1

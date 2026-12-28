"""Repair the legacy alternating rails on surveyed trade parcels at activation.

The rebuildable layout keeps its generator fingerprint. A single sparse plan
delta records the usable rear work courts, including decisions to leave a
cramped parcel unfenced. No entrances, farm pens or working props are moved.
"""
from dataclasses import replace

from worldseed.systems.settlement_access import _fingerprint
from worldseed.systems.state import pos_key
from worldseed.world.regional_plan import stable_plan_uid


_YARD = {"yard_gate", "yard_fence"}
_CARDINAL = ((0,-1), (-1,0), (1,0), (0,1))


def _court(building, parcel, occupied, fixtures, allowed):
    """A continuous U behind the shop, with clear lanes either side of a gate.

    Work in facade coordinates so all four orientations use identical rules.
    The access street stays outside the yard. Leave small workshops open when
    even a single lane behind the stored goods will not fit on their parcel.
    """
    if not building.entrance or not building.footprint:
        return []
    x, y = building.entrance
    footprint = set(building.footprint)
    fronts = [(i,j) for i,j in _CARDINAL if (x+i, y+j) not in footprint]
    if len(fronts) != 1:
        return []
    dx, dy = fronts[0]
    sides = [px*dy-py*dx for px,py in footprint]
    back = max(-px*dx-py*dy for px,py in footprint)

    def cell(u, depth):
        return u*dy-(back+depth)*dx, -u*dx-(back+depth)*dy

    near, far = min(sides)-2, max(sides)+2
    if far-near > 32:
        return []
    # The back fence needs a passable strip on both sides, and two arms
    # returning to the building. A barn's shed, hay and well retain their sites.
    lane = {cell(u,d) for u in range(near,far+1) for d in range(1,5)}
    if not lane <= parcel or (lane & occupied) - fixtures:
        return []
    if not all(allowed(*p) for p in sorted(lane)):
        return []
    middle = (near+far)//2
    gate = cell(middle,3)
    fence = {cell(u,3) for u in range(near,far+1)}
    fence.update(cell(u,d) for u in (near,far) for d in range(3))
    fence.update(cell(u,0) for u in (near+1,far-1) if cell(u,0) not in fixtures)
    if not fence <= parcel or fence & occupied or not all(allowed(*p) for p in sorted(fence-lane)):
        return []
    if any(cell(u,d) in occupied for u in range(near+1,far) for d in (2,4)):
        return []
    # Require a standing cell beside each service fixture. Never wall off a
    # pre-existing well, yard station or stockpile to finish a fence.
    blocked = (fence - {gate}) | occupied
    for a,b in fixtures:
        if any((a+i,b+j) not in occupied for i,j in _CARDINAL) and all(
                (a+i,b+j) in blocked for i,j in _CARDINAL):
            return []
    return [gate, *sorted(fence-{gate})]


def apply_yard_delta(skeleton, cache):
    """Replay saved courtyard cells on the same parent structures, without planning."""
    load = getattr(cache, "load_physical_plan_delta", None)
    if not load or skeleton.plan.version != 12:
        return skeleton
    row = load(skeleton.plan.uid + ":yards")
    if not row or row["plan_kind"] != "workyards" or row["revision"] != 1:
        return skeleton
    courts = row["payload"]["courts"]
    active = {b.uid for b in skeleton.structures if b.uid in courts and not b.destroyed}
    old = [p for p in skeleton.pieces if p.role in _YARD and p.structure_plan_id in active]
    if not old:
        return skeleton
    removed = {p.uid for p in old}
    props = [p for p in skeleton.pieces if p.uid not in removed]
    originals = {(p.structure_plan_id,p.role): p for p in old}
    structures = []
    for building in skeleton.structures:
        uid = building.uid
        if uid not in courts or building.destroyed:
            structures.append(building)
            continue
        ids = [key for key in building.piece_ids if key not in removed]
        for index, (x,y) in enumerate(courts[uid]):
            prototype = originals[uid,"yard_fence" if index else "yard_gate"]
            key = prototype.uid if not index else stable_plan_uid(
                "piece", uid, f"{prototype.piece_id}:yard_fence:{x}:{y}", [(x,y)])
            props.append(replace(prototype, uid=key, x=x, y=y))
            ids.append(key)
        structures.append(replace(building, piece_ids=ids))
    result = replace(skeleton, structures=structures, pieces=props,
                     plan=replace(skeleton.plan,plan_revision=max(1,skeleton.plan.plan_revision)))
    result.fingerprint = _fingerprint(result)
    return result


def prepare_yards(skeleton, world, state):
    """One bounded correction per v12 settlement. Preserve access and player work."""
    cache = world.delta_source
    load = getattr(cache, "load_physical_plan_delta", None)
    store = getattr(cache, "store_physical_plan_delta", None)
    key = skeleton.plan.uid + ":yards"
    if skeleton.plan.version != 12 or not (load and store):
        return skeleton
    previous = load(key)
    if previous:
        # The planner normally already projected the row. A direct activation
        # after rebuilding the base cache may still have the original layout.
        if previous.get("payload",{}).get("base_fingerprint") == skeleton.fingerprint:
            return apply_yard_delta(skeleton,cache)
        return skeleton
    owners = {p.structure_plan_id for p in skeleton.pieces if p.role in _YARD}
    if not owners:
        return skeleton
    parcels = {sid:set(parcel.cells) for parcel in skeleton.parcels
               for sid in parcel.structure_ids if sid in owners}
    occupied = {(p.x,p.y) for p in skeleton.pieces if p.role not in _YARD}
    occupied.update(cell for r in skeleton.roads for cell in r.polyline)
    occupied.update(cell for b in skeleton.structures for cell in b.footprint)
    occupied.update(skeleton.plan.common_cells)
    from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
    planner = SettlementSkeletonPlanner(world,version=12)

    def allowed(x,y):
        key = pos_key(x,y,0)
        return (not any(key in getattr(state, collection, {}) for collection in
                        ("structures","containers","crops","ground_piles","soils"))
                and planner._legal(x,y))

    courts = {}
    for building in sorted(skeleton.structures, key=lambda b:b.uid):
        uid = building.uid
        if uid not in owners or building.destroyed:
            continue
        props = [p for p in skeleton.pieces if p.structure_plan_id == uid]
        fixtures = {(p.x,p.y) for p in props if p.role == "yard_fixture"}
        cells = []
        if _YARD <= {p.role for p in props}:
            cells = _court(building,parcels.get(uid,set()),occupied,fixtures,allowed)
        occupied.update(cells)
        courts[uid] = cells
    store(key, "workyards", 1, {"base_fingerprint":skeleton.fingerprint,"courts":courts})
    commit = getattr(cache, "commit_generated", None)
    if commit:
        commit()
    return apply_yard_delta(skeleton,cache)

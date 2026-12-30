"""Disposable floor geometry for idle local residents. No inventory is created here."""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from copy import copy
from types import SimpleNamespace
from unittest.mock import patch

from worldseed.systems.interior_furnishing import furnish_plan
from worldseed.systems.interiors import InteriorSystem


def _stores(state, uid):
    # bind_storage reads only identity and dimensions from a container profile.
    return tuple((c.uid, c.profile_id, c.interior_furniture_uid, c.owner)
                 for c in state.containers.values() if c.interior_space_id == uid)


def _signature(structure, door, rooms, pieces, shell, stores):
    # The structure and its rooms are mutable plan objects. Compare their
    # current contents, not just their stable identities. Shells are frozen.
    return (repr(structure), shell, door.uid, door.x, door.y, door.z, door.owner_uid,
            repr(rooms), tuple((p.uid, p.piece_id, p.role) for p in pieces
                               if p.role in ("fixture", "tile_decor")), stores)


def _empty_floors(system, structure, door, rooms, pieces, shell, stores):
    detached = copy(system)
    uid = "interior:" + structure.uid
    detached.state = SimpleNamespace(interiors={}, interior_actors={}, containers={
        key: SimpleNamespace(uid=key, profile_id=profile, interior_space_id=uid,
                             interior_furniture_uid=furniture, owner=owner)
        for key, profile, furniture, owner in stores})
    detached._actors_by_space = {}
    detached._storage_by_space = {}
    floors = InteriorSystem._new_floors(detached, structure, door, rooms, pieces, shell)
    for floor in floors:
        if floor.furnishing_version < 2:
            furnish_plan(floor, system.sim.registry)
            floor.furnishing_version = 2
    return floors, {c.uid: c.interior_furniture_uid for c in detached.state.containers.values()}


def _prepare(system, residents):
    sim = system.sim
    physical = sim.settlement_physicalization
    groups = defaultdict(dict)
    count = 0
    for actor in residents:
        for uid in (actor.home_id, actor.workplace_id):
            if not uid or "interior:" + uid in sim.state.interiors:
                continue
            shell = physical.shell_for_building(uid)
            structure = physical.structure_by_id(uid)
            if not shell or not structure or structure.destroyed or not structure.enclosed:
                continue
            group = groups[shell.settlement_id]
            if uid in group or count >= 48:
                continue
            door = sim.property_security.door_by_id(shell.door_uid)
            if door and door.property_id == uid:
                group[uid] = structure, door, shell
                count += 1
    cache = {}
    for settlement, group in groups.items():
        skeleton = physical.skeleton_for(settlement)
        if not skeleton:
            continue
        rooms, pieces = defaultdict(list), defaultdict(list)
        for r in skeleton.rooms:
            if r.structure_plan_id in group:
                rooms[r.structure_plan_id].append(r)
        for p in skeleton.pieces:
            if p.structure_plan_id in group and p.role in ("fixture", "tile_decor"):
                pieces[p.structure_plan_id].append(p)
        for uid, (structure, door, shell) in group.items():
            args = structure, door, rooms[uid], pieces[uid], shell, _stores(system.state, "interior:" + uid)
            cache[uid] = _signature(*args), _empty_floors(system, *args)
    return cache


def _approaches(system, cache, drafts):
    """Predict the first household access probes, never a placement or allocation."""
    from worldseed.systems.furniture_storage import storage_function
    from worldseed.systems.household_goods import _place_loose

    detached = copy(system)
    detached._landing_cache = {}
    shadow = SimpleNamespace(seed=system.sim.seed, registry=system.sim.registry, interiors=detached)
    for _, (floors, links) in cache.values():
        for floor in floors:
            if floor.version != 5 or floor.layout_id == "core:modular_home":
                continue
            plan = copy(floor)
            plan.piles = []
            predicted = [SimpleNamespace(interior_furniture_uid=f.uid) for f in plan.furniture
                         if f.uid in links.values() or storage_function(f.piece_id)]
            drafts[plan.uid] = plan
            try:
                _place_loose(shadow, plan, predicted)
            finally:
                drafts.clear()


@contextmanager
def prepared_rooms(sim, residents, stats, verify=False, *, drafts=None):
    system = sim.interiors
    if type(system) is not InteriorSystem or not residents:
        yield
        return
    cache = _prepare(system, residents)
    stats["primed_rooms"] = len(cache)
    if drafts is not None and cache:
        _approaches(system, cache, drafts)
    original = system._new_floors

    def adopt(structure, door, rooms, pieces, shell):
        cached = cache.pop(structure.uid, None)
        args = structure, door, rooms, pieces, shell
        if cached:
            signature, (floors, links) = cached
            stores = _stores(system.state, floors[0].uid)
            if (signature == _signature(*args, stores)
                    and not any(f.uid in system.state.interiors or system.actors_in_space(f.uid) for f in floors)
                    and not any(floors[0].uid + ":floor:" + str(i) in system.state.interiors for i in (1, 2))):
                if verify and (floors, links) != _empty_floors(system, *args, stores):
                    raise AssertionError(f"Prepared geometry changed for {structure.uid}")
                for floor in floors:
                    system.state.interiors[floor.uid] = floor
                for container in system.state.containers.values():
                    if container.interior_space_id == floors[0].uid:
                        container.interior_furniture_uid = links[container.uid]
                stats["adopted_rooms"] += 1
                # The caller now binds storage, transfers goods and registers
                # physical fixtures in the normal authoritative order.
                return floors
        return original(*args)

    with patch.object(system, "_new_floors", adopt):
        yield

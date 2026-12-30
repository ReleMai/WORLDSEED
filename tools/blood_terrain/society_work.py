"""Ingredient assignment and roof stability on bounded live inputs."""
from __future__ import annotations

from copy import copy
from unittest.mock import patch

from worldseed.core.coords import WorldPos
from worldseed.systems import crafting_ingredients, crafting_quality
from worldseed.systems.state import pos_key
from worldseed.systems.talents import power


def bind_work(scope, sim, request):
    if getattr(sim, "crafting", None):
        _crafting(scope, sim.crafting.registry, request)
        _grades(scope, sim.crafting.registry, request)
    if getattr(sim, "building", None):
        _construction(scope, sim.building, request)
        _rooms(scope, sim.building, request)


def _grades(scope, catalog, request):
    measure = crafting_quality._material_grade
    finish = crafting_quality._finish_grade

    def material(registry, rows):
        if registry is not catalog or not rows:
            return measure(registry, rows)
        ids = {key: i for i, key in enumerate(sorted({r["id"] for r in rows}))}
        data = [v for row in rows for v in (row["mass_g"], row["qty"], row["quality"], ids[row["id"]])]

        def reference():
            grade, dominant = measure(registry, rows)
            return grade, next(i for i, row in enumerate(rows) if row is dominant)

        output = request(12, (), data, 2, lambda v: 0 <= v[0] <= 100 and 0 <= v[1] < len(rows), reference,
                         supported=len(rows) <= 4096 and min(data) >= 0 and min(data[::4]) > 0
                         and max(data[2::4]) <= 100)
        return measure(registry, rows) if output is None else (output[0], rows[output[1]])

    def finished(registry, quality, skill_level, work_bonus):
        def reference():
            return finish(registry, quality, skill_level, work_bonus)

        if registry is not catalog:
            return reference()
        output = request(13, (), (quality, int(skill_level), int(work_bonus)), 1,
                         lambda v: 5 <= v[0] <= 99, lambda: (reference(),))
        return reference() if output is None else output[0]

    scope.enter_context(patch.object(crafting_quality, "_material_grade", material))
    scope.enter_context(patch.object(crafting_quality, "_finish_grade", finished))


def _crafting(scope, catalog, request):
    allocate = crafting_ingredients._allocate_units

    def assign(registry, tags, supplies, demands):
        def original():
            return allocate(registry, tags, supplies, demands)

        if registry is not catalog or not supplies:
            return original()
        count = len(supplies)
        bits = {tag: 1 << i for i, tag in enumerate(tags)}
        rows = [v for _, units, matches in supplies for v in (units, sum(bits[t] for t in matches))]
        rows.extend(demands[t] for t in tags)

        def reference():
            result = original()
            return (result[t].get(iid, 0) for t in tags for iid, _, _ in supplies)

        def valid(v):
            # A partial assignment is allowed for the requirements screen.
            if min(v) < 0:
                return False
            for i, tag in enumerate(tags):
                if sum(v[i*count:(i+1)*count]) > demands[tag]:
                    return False
            for i, (_, units, matches) in enumerate(supplies):
                if sum(v[i::count]) > units or any(n and t not in matches for t, n in zip(tags, v[i::count])):
                    return False
            return True

        result = request(7, (count, len(tags)), rows, count * len(tags), valid, reference,
                         supported=count <= 48 and len(tags) <= 16 and min(rows) >= 0)
        if result is None:
            return original()
        return {tag: {iid: result[t * count + i] for i, (iid, _, _) in enumerate(supplies)
                      if result[t * count + i]} for t, tag in enumerate(tags)}

    scope.enter_context(patch.object(crafting_ingredients, "_allocate_units", assign))


def _construction(scope, building, request):
    state = building.state
    original = building.hourly_update

    def update():
        if not state.roofs:
            return original()
        roofs = list(state.roofs.items())
        rows = []
        supported = len(roofs) <= 4096
        definitions = building.registry.structures
        for part in state.structures.values():
            definition = definitions.get(part.structure_id)
            if definition is None:
                supported = False
                break
            strength = definition.support_strength
            if not strength:
                continue
            if part.owner == "player":
                if "wall" in definition.tags:
                    strength += power(state, "construction", "wall")
                if "support" in definition.tags:
                    strength += 2 * power(state, "construction", "support")
            rows.extend((part.x, part.y, part.z, strength))
            supported &= 1 <= strength <= 10000
        count = len(rows) // 4
        supported &= count <= 4096 and count * len(roofs) <= 4194304
        for _, roof in roofs:
            bonus = power(state, "construction", "roof") if roof.owner == "player" else 0
            rows.extend((roof.x, roof.y, roof.z, definitions[roof.structure_id].load, roof.condition, bonus))

        def reference():
            shadow = copy(building)
            shadow.state = copy(state)
            shadow.state.roofs = {k: copy(r) for k, r in roofs}
            copies = tuple(shadow.state.roofs.values())
            original.__func__(shadow)
            return (r.condition for r in copies)

        def valid(v):
            for i, (_, roof) in enumerate(roofs):
                offset = 4 * count + 6 * i
                decay = (max(1, rows[offset+3]) + 7) // 8
                repaired = min(100, roof.condition + 1 + rows[offset+5])
                if v[i] != repaired and not roof.condition - decay <= v[i] < roof.condition:
                    return False
            return True

        result = request(8, (count, len(roofs)), rows, len(roofs), valid, reference, supported=supported)
        if result is None:
            return original()
        collapsed = []
        for (key, roof), condition in zip(roofs, result):
            roof.condition = condition
            if condition <= 0:
                state.roofs.pop(key)
                collapsed.append(WorldPos(roof.x, roof.y, roof.z))
        return collapsed

    scope.enter_context(patch.object(building, "hourly_update", update))


def _rooms(scope, building, request):
    original = building._built_room
    state = building.state
    kinds = ("outdoors", "courtyard", "room", "bedroom", "smithy", "workshop")

    def room(pos, max_cells):
        def reference():
            return original(pos, max_cells)

        rows = [0] * 729
        stations = {}
        supported = max_cells > 0 and "structure_at" not in vars(building)
        if state.structures or state.roofs:
            # Only consult the existing local dictionaries. No observation
            # here may ask for terrain, weather, or a new settlement plan.
            for i in range(729):
                key = pos_key(pos.x + i % 27 - 13, pos.y + i // 27 - 13, pos.z)
                flags = 16 if key in state.roofs else 0
                part = state.structures.get(key)
                if part:
                    definition = building.registry.structures.get(part.structure_id)
                    if definition is None:
                        supported = False
                        break
                    tags = definition.tags
                    flags |= int(not definition.passable) | (2 * ("door" in tags)) | (4 * ("bed" in tags))
                    if "station" in tags:
                        flags |= 8 | (32 * ("Forge" in definition.name))
                        stations[i] = definition.name
                rows[i] = flags

        def valid(v):
            if not (v[0] in (0, 1) and 1 <= v[1] <= 729 and 0 <= v[2] <= 100 and
                    0 <= v[3] <= 4*v[1] and 0 <= v[4] <= 4*v[1] and v[5] in (0, 1) and 0 <= v[6] < 6):
                return False
            if bool(v[5]) != (v[0] and v[2] >= 60) or bool(v[0]) != bool(v[6]):
                return False
            masks = [0] * 25
            for i in stations:
                masks[i//30] |= 1 << (i % 30)
            return all(not bits & ~mask for bits, mask in zip(v[7:], masks))

        def result(v):
            names = {name for i, name in stations.items() if v[7+i//30] & (1 << (i % 30))}
            return dict(enclosed=bool(v[0]), sheltered=bool(v[5]), roof_percent=v[2], area=v[1],
                        doors=v[3], beds=v[4], stations=sorted(names), classification=kinds[v[6]])

        values = request(14, (max_cells,), rows, 32, valid, reference, supported=supported, project=result)
        return reference() if values is None else result(values)

    scope.enter_context(patch.object(building, "_built_room", room))

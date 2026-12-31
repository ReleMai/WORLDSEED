"""Share a single habitat survey across newly activated wildlife cohorts."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
from time import perf_counter_ns
from unittest.mock import patch

from worldseed.core.coords import WorldPos
from worldseed.systems.ecology import ECO_CELL, EcologySystem, cohort_species


def _survey(world, cx, cy, species):
    # Only the 16 observed terrain names need bits. Preserve the reference
    # row-major read order, including the first miss for each cold chunk.
    samples = array("i")
    habitats = {}
    for gy in range(4):
        for gx in range(4):
            pos = WorldPos(cx * ECO_CELL + 32 + gx * 64, cy * ECO_CELL + 32 + gy * 64)
            name = world.tile_at(pos).terrain_id.rsplit(":", 1)[-1]
            fields = world.generator.sample_fields(pos)
            bit = habitats.setdefault(name, 1 << len(habitats))
            samples.extend((bit, fields.temperature, fields.moisture))

    definitions = array("i")
    for sp in species:
        mask = 0
        for name in sp.habitats:
            mask |= habitats.get(name, 0)
        if "forest" in sp.habitats:
            mask |= habitats.get("berry_thicket", 0)
        definitions.extend((mask, sp.min_temp, sp.max_temp, sp.min_moisture, sp.max_moisture))
    return samples, definitions


@contextmanager
def entity_batches(gen, verify=False):
    """Leave seeded draws, cohort writes and the individual spawn search in Python."""
    original = EcologySystem.ensure_cell
    stats = dict(batches=0, species=0, samples=0, verified=0, fallback=0, batch_ns=0, dll_ns=0)

    def ensure(system, cx, cy, z=0):
        if not system.world or system.world.generator is not gen or z < 0:
            return original(system, cx, cy, z)
        pending = [sp for sid, sp in system.registry.species.items()
                   if cohort_species(sp) and "underground" not in sp.habitats
                   and f"{cx},{cy},0:{sid}" not in system.state.cohorts]
        if not pending:
            return original(system, cx, cy, z)
        if (len(pending) > 1024 or not hasattr(gen, "sample_batch")
                or any(not (-2**31 <= sp.min_temp <= sp.max_temp < 2**31
                            and -2**31 <= sp.min_moisture <= sp.max_moisture < 2**31) for sp in pending)):
            stats["fallback"] += 1
            return original(system, cx, cy, z)

        start = perf_counter_ns()
        samples, definitions = _survey(system.world, cx, cy, pending)
        scores, elapsed = gen.sample_batch.entities(samples, definitions)
        by_id = {sp.id: score for sp, score in zip(pending, scores, strict=True)}
        stats["batch_ns"] += perf_counter_ns() - start
        stats["dll_ns"] += elapsed
        stats["batches"] += 1
        stats["species"] += len(pending)
        stats["samples"] += len(samples) // 3
        if verify:
            for sp in pending:
                expected = system._surface_suitability(cx, cy, sp)
                if expected != by_id[sp.id]:
                    raise AssertionError(f"Habitat mismatch for {sp.id} at {(cx, cy)}: {by_id[sp.id]} != {expected}")
                stats["verified"] += 1

        # The authoritative loop decides which species to realize, in its
        # normal order. Do not keep a cell cache beyond this call.
        with patch.object(system, "_surface_suitability", lambda x, y, sp: by_id[sp.id]):
            return original(system, cx, cy, z)

    with patch.object(EcologySystem, "ensure_cell", ensure):
        yield stats

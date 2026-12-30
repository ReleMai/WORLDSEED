"""Disposable initialization adapters. Keep all decisions and world writes in Python."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from time import perf_counter_ns
from unittest.mock import patch

from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import chunk_origin
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.world.environmental_fields import EnvironmentalFields, ResourceOpportunity


def _drainage(hydro, domain, x, y, *, sites=False):
    """Pack the union of Python's 5x5 node windows for this 64-cell square."""
    nodes, segments = [], []
    for gy in range(y // 16 - 2, y // 16 + 6):
        for gx in range(x // 16 - 2, x // 16 + 6):
            i = domain.global_index(gx, gy)
            if i is None:
                return None
            fp = domain.floodplain_strength[i]
            nodes.extend((fp, max(0, domain.filled_elevation[i] - domain.elevation[i])))
            cls, target = domain.river_class[i], domain.flow_to[i]
            if cls <= 0 or target < 0:
                continue
            tx, ty = domain.global_node_xy(target)
            geometry = gx, gy, tx, ty, domain.channel_gradient[i], cls, domain.accumulation[i], fp
            primary, secondary, width, _ = hydro._channel_paths(*geometry, hydro._upstream_river_count(domain, i))
            # The physicalization kernel needs the source node to restrict
            # membership to the original 5x5 search, and tests banks separately.
            node = len(nodes) // 2 - 1
            for path in (primary, secondary or ()):
                for (ax, ay), (bx, by) in zip(path, path[1:]):
                    if sites:
                        segments.extend((node, ax - x, ay - y, bx - x, by - y, width, domain.channel_gradient[i]))
                    else:
                        segments.extend((ax - x, ay - y, bx - x, by - y, width + 2))
            scar = hydro._oxbow_geometry(*geometry)
            if scar:
                cx, cy, rx, ry = scar
                if sites == 2:
                    # V2 receives each ellipse after its own channel segments.
                    segments.extend((node, cx - x, cy - y, cx - x, cy - y, -rx, ry))
                elif sites:
                    # Earlier kernels delegate the entire bounding circle.
                    segments.extend((node, cx - x, cy - y, cx - x, cy - y, -max(rx, ry), 0))
                else:
                    segments.extend((cx - x, cy - y, cx - x, cy - y, max(rx, ry)))
    return nodes + segments


class PotentialSampler:
    """Only serve dense settlement planning reads from already prepared drainage."""

    sites = False
    stride = 12

    def __init__(self, generator, verify=False):
        self.gen = generator
        self.reference = generator.environmental_fields
        self.verify = verify
        self.blocks = OrderedDict()
        self.stats = dict(native=0, fallback=0, blocks=0, batch_ns=0, dll_ns=0)

    def _water(self, domain, x, y):
        return _drainage(self.gen.hydrology, domain, x, y, sites=self.sites)

    def _block(self, domain, x, y):
        key = (domain.fingerprint, x, y)
        if key in self.blocks:
            self.blocks.move_to_end(key)
            return self.blocks[key]
        start = perf_counter_ns()
        water = self._water(domain, x, y)
        if water is None:
            return None
        values, dll_ns = self.gen.sample_batch(self.gen, x - 32, y - 32, 128, 128, 1, water=water, sites=self.sites)
        self.blocks[key] = values
        if len(self.blocks) > 32:  # 6 MiB of scores, 7 MiB with the two road costs
            self.blocks.popitem(last=False)
        self.stats["blocks"] += 1
        self.stats["batch_ns"] += perf_counter_ns() - start
        self.stats["dll_ns"] += dll_ns
        return values

    def _fallback(self, pos):
        self.stats["fallback"] += 1
        return self.reference.at(pos)

    def _prepared(self, x, y):
        gen = self.gen
        if gen.version not in (8, 9) or gen.hydrology is None:
            return None
        hydro = gen.hydrology
        domain = hydro.cached_domain(*hydro.domain_for_world(x, y))
        if (domain is None or domain.version != 2 or hydro.morphology_version != 2
                or domain.lattice_spacing != 16 or len(domain.channel_gradient) != domain.width * domain.height):
            return None
        return domain

    def at(self, pos):
        gen = self.gen
        domain = self._prepared(pos.x, pos.y) if not pos.z else None
        if domain is None:
            return self._fallback(pos)
        x, y = pos.x // 64 * 64, pos.y // 64 * 64
        v = self._block(domain, x, y)
        i = ((pos.y - y) * 64 + pos.x - x) * self.stride
        if v is None or v[i] == -1:
            return self._fallback(pos)
        if gen.coast_morphology_version >= 2 and gen.coastal_mouths.at(pos, domain, prepared_only=True):
            return self._fallback(pos)
        result = EnvironmentalFields(*v[i:i + 7], ResourceOpportunity(*v[i + 7:i + 11]), bool(v[i + 11]))
        if self.verify:
            expected = self.reference.at(pos)
            if result != expected:
                raise AssertionError(f"Environmental mismatch at {pos}: {result} != {expected}")
        self.stats["native"] += 1
        return result


@contextmanager
def chunk_batches(gen, stats, verify=False, *, margin=2):
    """Prepare a margin only on an actual surface chunk miss, in the original order."""
    generate = gen.generate_chunk
    previous_ns = gen.batch_ns
    stats["chunks"] = 0

    def chunk(key):
        if key.z:
            return generate(key)
        origin = chunk_origin(key)
        old = gen.grid
        try:
            edge = CHUNK_SIZE + 2 * margin
            gen.prepare(origin.x - margin, origin.y - margin, edge, edge, 1)
            stats["chunks"] += 1
            result = generate(key)
        finally:
            gen.grid = old
        if verify and result != generate(key):
            raise AssertionError(f"Surface chunk mismatch at {key}")
        return result

    with patch.object(gen, "generate_chunk", chunk):
        yield
    stats["chunk_batch_ns"] = gen.batch_ns - previous_ns


@contextmanager
def living_batches(gen, verify=False):
    """Scope both experiments to one call to Simulation in the benchmark process."""
    fields = PotentialSampler(gen, verify)
    sync = SettlementPhysicalizationSystem.sync

    def planning(system, *args, **kwargs):
        # Sparse regional queries outside this phase keep the normal sampler.
        with patch.object(gen, "environmental_fields", fields):
            return sync(system, *args, **kwargs)

    with patch.object(SettlementPhysicalizationSystem, "sync", planning), chunk_batches(gen, fields.stats, verify):
        yield fields.stats

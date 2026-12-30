"""Benchmark-only adapters. No classes here are imported by the game."""
from __future__ import annotations

from time import perf_counter_ns

from worldseed.world.generator import WorldGenerator
from worldseed.world.hydrology import HydrologyGenerator


class BatchedGenerator(WorldGenerator):
    """Keep only the current grid. Sparse queries outside it use normal Python sampling."""

    def __init__(self, seed, registry, version, sample):
        self.grid = None
        super().__init__(seed, registry, version=version)
        self.sample_batch = sample
        self.batch_ns = self.dll_ns = self.cells = 0
        self._python_land = self.landforms_v8.sample
        self._python_climate = self.climate_v8.sample
        # These are instance-local callbacks. Coast, cave and slope readers can
        # reuse the same samples without replacing the terrain rules themselves.
        self.landforms_v8.sample = self._land
        self.caves.landform_at = self._land
        self.climate_v8.sample = self._climate

    def prepare(self, x, y, width, height, step):
        start = perf_counter_ns()
        self.grid = self.sample_batch(self, x, y, width, height, step)
        self.batch_ns += perf_counter_ns() - start
        self.dll_ns += self.grid.dll_ns
        self.cells += width * height

    def _land(self, x, y):
        if self.grid is not None and self.grid.contains(x, y):
            return self.grid.land(x, y)
        return self._python_land(x, y)

    def _climate(self, x, y):
        if self.grid is not None and self.grid.contains(x, y):
            return self.grid.climate(x, y)
        return self._python_climate(x, y)

    def _sample_fields(self, pos):
        if self.grid is not None and self.grid.contains(pos.x, pos.y):
            return self.grid.fields(pos.x, pos.y)
        return super()._sample_fields(pos)


class MeasuredHydrology(HydrologyGenerator):
    """Time the same sampling and runoff loop on each side, including batch setup."""

    def _sample_grid(self, width, height, ox, oy, spacing):
        start = perf_counter_ns()
        gen = self.world_generator
        if isinstance(gen, BatchedGenerator):
            gen.prepare(ox * spacing, oy * spacing, width, height, spacing)
        result = super()._sample_grid(width, height, ox, oy, spacing)
        self.sampling_ms = (perf_counter_ns() - start) / 1e6
        return result

"""Opt-in, bounded projections of the game world's physical and ecological state."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack

from .nature_world import world_batches
from .nature_routes import discovery_geometry, route_batches


class _Kernels:
    def __init__(self, client, verify):
        self.client = client
        self.verify = verify
        self.stats = dict(batches=0, verified=0, errors=0, fallback=0, dll_ns=0,
                          hydrology=0, regional=0, weather=0, fire=0, fluids=0,
                          crops=0, cohorts=0, soils=0, channels=0, wildlife=0, movement=0, homes=0,
                          routes=0, discovery=0, mining=0, survey=0, drainage=0)

    def run(self, name, params, rows, words, *, symbol="ws_nature_v1"):
        stats = self.stats
        if self.client is None or not 1 <= len(rows) <= 240000 or not 1 <= words <= 240000:
            self.fallback()
            return None
        try:
            header = array("i", params)
            data = array("i", rows)
        except (OverflowError, TypeError):
            self.fallback()
            return None
        try:
            values, ns = self.client.simulation(symbol, header, data, words)
            if len(values) != words:
                raise ValueError("invalid nature response length")
        except (OSError, RuntimeError, ValueError, EOFError):
            self.client = None
            stats["errors"] += 1
            if self.verify:
                raise
            self.fallback()
            return None
        stats["batches"] += 1
        stats[name] += 1
        stats["dll_ns"] += ns
        return values

    def fallback(self):
        self.stats["fallback"] += 1

    def check(self, name, actual, expected):
        if actual != expected:
            self.stats["errors"] += 1
            raise AssertionError(f"Blood {name} disagrees with Python")
        self.stats["verified"] += 1


@contextmanager
def nature_creation(client, verify=False, *, generator=None):
    """The standalone benchmark owns one world. Preview pins its specific generator."""
    native = _Kernels(client, verify)
    with world_batches(native, generator), route_batches(native, generator), discovery_geometry(native):
        yield native.stats


@contextmanager
def nature_batches(sim, client, verify=False, *, include_husbandry=True):
    from .nature_environment import environment_batches, mining_batches
    from .husbandry import husbandry_scope
    from .nature_wildlife import wildlife_batches

    native = _Kernels(client, verify)
    with ExitStack() as scope:
        generator = getattr(getattr(sim, "world", None), "generator", None)
        if generator is not None:
            scope.enter_context(world_batches(native, generator))
            scope.enter_context(route_batches(native, generator))
        scope.enter_context(discovery_geometry(native))
        if getattr(sim, "environment", None) is not None:
            scope.enter_context(environment_batches(native, sim.environment))
        if getattr(sim, "mining_profession", None) is not None:
            scope.enter_context(mining_batches(native, sim.mining_profession))
        if include_husbandry:
            scope.enter_context(husbandry_scope(sim, native))
        if getattr(sim, "hunting", None) is not None:
            scope.enter_context(wildlife_batches(native, sim.hunting))
        yield native.stats

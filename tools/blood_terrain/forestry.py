"""Prepare only immutable terrain for active logging camps with surveyed drainage."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from copy import copy
from functools import lru_cache
from unittest.mock import patch

from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey
from worldseed.systems.professions import SettlementProfessionSystem
from worldseed.systems.resources import ResourceSystem


@contextmanager
def _channel_checks(hydro):
    """Reject distant segments before exact point tests in coastal fallbacks."""
    contains = hydro._polyline_contains
    count = hydro._upstream_river_count
    upstream = {}

    @lru_cache(maxsize=512)
    def bounds(path):
        xs, ys = zip(*path)
        return min(xs), min(ys), max(xs), max(ys)

    def inside(x, y, path, radius):
        if len(path) < 2:
            return False
        x0, y0, x1, y1 = bounds(path)
        return (x0-radius <= x <= x1+radius and y0-radius <= y <= y1+radius
                and contains(x, y, path, radius))

    def tributaries(domain, index):
        key = id(domain), index
        if key in upstream:
            return upstream[key]
        value = count(domain, index)
        if len(upstream) < 512:
            upstream[key] = value
        return value

    with (patch.object(hydro, "_polyline_contains", inside),
          patch.object(hydro, "_upstream_river_count", tributaries)):
        yield


@contextmanager
def _camp_grid(gen, client, x, y):
    """Share one terrain grid between the walking apron and sparse scouting."""
    from tools.blood_terrain.preview import _terrain

    with _terrain(gen, client):
        # The camp chunks extend at most 33 cells, the search at most 60.
        gen.prepare(x-64, y-64, 129, 129, 1)
        grid = gen.grid
        coast = gen.coast_v8
        elevation = coast._elevation
        get_sample = lru_cache(maxsize=512)(coast.sample)
        # Coast classification reads elevations on 8-cell lattice rings up
        # to 128 cells beyond the candidate. Do not generate those chunks.
        halo = None
        if max(abs(x), abs(y)) <= 10**9 - 192 and hasattr(client, "sparse"):
            x0, y0 = x//8*8, y//8*8
            points = [(a, b) for b in range(y0-184, y0+185, 8)
                      for a in range(x0-184, x0+185, 8) if not grid.contains(a, b)]
            halo = client.sparse(gen, points)

        def height(a, b):
            if grid.contains(a, b):
                return grid.values[grid._index(a, b)+7]
            if halo is not None and halo.contains(a, b):
                return halo.values[halo._index(a, b)+7]
            return elevation(a, b)

        # The same prepared drainage window remains active throughout this pass.
        with (_channel_checks(gen.hydrology), patch.object(coast, "_elevation", height),
              patch.object(coast, "sample", get_sample)):
            yield


class LoggingTerrain:
    def __init__(self):
        self.chunks = {}
        self.terrain = {}
        self.domains = {}
        self.gates = {}
        self.raw = {}
        self.revision = None

    def valid(self, gen):
        # Changing the prepared drainage window invalidates the entire projection.
        hydro = gen.hydrology
        return all(hydro.cached_domain(*key) is d for key, d in self.domains.items())

    def prepare(self, sim, residents, client):
        system = sim.professions
        gen = sim.world.generator
        hydro = gen.hydrology
        if (type(system) is not SettlementProfessionSystem or type(system.resources) is not ResourceSystem
                or not hydro or hydro.version != 2 or hydro.morphology_version != 2):
            return
        camps = set()
        self.revision = sim.world.revision
        for actor in residents:
            if actor.occupation != "lumberjack" or len(camps) >= 2:
                continue
            town = system.state.settlements.get(actor.settlement_id)
            if not town:
                continue
            origin = system._logging_origin(actor, town)
            if origin.z or origin in camps or max(abs(origin.x), abs(origin.y)) > 10**9 - 68:
                continue
            x, y = origin.x, origin.y
            keys = {hydro.domain_for_world(x+dx, y+dy) for dx in (-68, 68) for dy in (-68, 68)}
            domains = {k: hydro.cached_domain(*k) for k in keys}
            if not all(domains.values()):
                continue
            self.domains.update(domains)
            camps.add(origin)
            # The world still chooses whether to load a stored chunk and when
            # to apply deltas. Never put speculative chunks in its resident set.
            with _camp_grid(gen, client, x, y):
                for cy in range((y-2)//32, (y+2)//32+1):
                    for cx in range((x-2)//32, (x+2)//32+1):
                        key = ChunkKey(cx, cy)
                        if key not in self.chunks and sim.world.cache.peek(key) is None:
                            self.chunks[key] = gen.generate_chunk(key)
                self._survey(gen, system, actor, town, origin)

    def _survey(self, gen, system, actor, town, origin):
        # Execute the read-only search on private placement caches. Do not
        # reuse a target, claim, inventory, skill or live resource stage.
        # Only the generator's base terrain and raw seasonal placement survive.
        probe = copy(system)
        resident = copy(actor)
        resident.skills = dict(actor.skills)
        resident.skill_xp = dict(actor.skill_xp)
        resources = probe.resources = copy(system.resources)
        resources._raw_cache = {}
        resources._structural_cache = {}
        resources._feature_chunk_cache = OrderedDict(system.resources._feature_chunk_cache)
        resources._feature_chunk_misses = set()
        terrain = gen.terrain_at
        gate = resources._structural_gate

        def roll(x, y):
            value = gate(x, y)
            if len(self.gates) < 16384:
                self.gates[x, y] = value
            return value

        def capture(pos):
            # The normal sparse reader has already checked pinned terrain,
            # storage and deltas. Reuse a freshly projected camp cell only
            # when the remaining read is for its immutable base terrain.
            cx, lx = divmod(pos.x, CHUNK_SIZE)
            cy, ly = divmod(pos.y, CHUNK_SIZE)
            chunk = self.chunks.get(ChunkKey(cx, cy, pos.z))
            v = gen.registry.terrain_id(chunk.get(lx, ly)) if chunk is not None else terrain(pos)
            if len(self.terrain) < 8192:
                self.terrain[pos] = v
            return v

        with patch.object(gen, "terrain_at", capture), patch.object(resources, "_structural_gate", roll):
            SettlementProfessionSystem._tree_target(probe, resident, town, system.state.clock_minute + 1)
        if len(self.raw) + len(resources._raw_cache) <= 8192:
            self.raw.update(resources._raw_cache)

    @contextmanager
    def placements(self, sim, verify):
        """Keep suppression, prepared rows, cache hits and depletion in the stock reader."""
        if not self.raw or sim.world.revision != self.revision or not self.valid(sim.world.generator):
            yield
            return
        resources = sim.professions.resources
        gate, generate = resources._structural_gate, resources._raw_feature_uncached

        def roll(x, y):
            value = self.gates.get((x, y))
            return gate(x, y) if value is None else value

        def placement(pos, minute):
            # Same row-major lookup, without manufacturing a chunk key for
            # every candidate in every ring of this forestry search.
            season = resources._season(minute)
            cx, lx = divmod(pos.x, CHUNK_SIZE)
            cy, ly = divmod(pos.y, CHUNK_SIZE)
            rows = resources._load_prepared_feature_chunk(cx, cy, season)
            return season, rows is not None, rows[ly*CHUNK_SIZE + lx] if rows is not None else None

        def raw(x, y, terrain_id, season, tile_at=None):
            key = x, y, terrain_id, season
            if key not in self.raw:
                return generate(*key, tile_at)
            result = self.raw[key]
            if verify and generate(*key, tile_at) != result:
                raise AssertionError(f"Logging placement differs at {x}, {y}")
            return result

        with (patch.object(resources, "_structural_gate", roll), patch.object(resources, "_placement", placement),
              patch.object(resources, "_raw_feature_uncached", raw)):
            yield

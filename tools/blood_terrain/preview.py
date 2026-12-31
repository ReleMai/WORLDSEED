"""Opt-in Blood acceleration during fresh wilderness creation."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

from tools.blood_terrain.buildings import building_batches
from tools.blood_terrain.construction import construction_batches
from tools.blood_terrain.entities import entity_batches
from tools.blood_terrain.living import chunk_batches
from tools.blood_terrain.nature import nature_creation
from tools.blood_terrain.regional import regional_batches
from tools.blood_terrain.resources import resource_batches
from tools.blood_terrain.settlements import DetailedSiteSampler, road_batches
from tools.blood_terrain.spawn import find_spawn
from tools.blood_terrain.surface import surface_batches
from tools.blood_terrain.worker import terrain_worker
from worldseed import app, config
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.world.topography import RELIEF_RADIUS


@dataclass
class PreviewStatus:
    backend: str = "idle"
    reason: str = ""
    _pending: tuple | None = None

    def release(self):
        if self._pending is not None:
            _, _, owner = self._pending
            self._pending = None
            owner.close()

    def take(self, sim, scope):
        """Transfer ownership once, and only to the context actually created."""
        if self._pending is None:
            return None
        expected, client, owner = self._pending
        if expected is not sim:
            self.release()
            return None
        self._pending = None
        scope.enter_context(owner)
        return client


def _python_reason(sel, prepare_world):
    if not (isinstance(sel, app.StartSelection) and sel.is_new and prepare_world
            and sel.origin == "wilderness"):
        return "Only new wilderness worlds use Blood creation."
    if (config.WORLDGEN_VERSION, config.HYDROLOGY_VERSION, config.HYDROLOGY_MORPHOLOGY_VERSION,
            config.COAST_MORPHOLOGY_VERSION, config.RESOURCEGEN_VERSION, config.SETTLEMENT_PLAN_VERSION,
            config.ROUTEGEN_VERSION, config.CHUNK_SIZE) != (9, 2, 2, 2, 5, 23, 4, 32):
        return "Generation versions differ from the tested preview."
    if (app.INITIAL_PREGEN_CHUNK_RADIUS, app.LOAD_WARM_CHUNK_RADIUS) != (8, 2):
        return "Preparation radii differ from the tested preview."
    if any((Path.cwd() / "mods").glob("*/manifest.json")):
        return "Modded worlds use Python."
    return ""


@contextmanager
def _terrain(gen, client):
    """Lend the actual generator one grid. All listeners keep the original generator."""
    python_land, python_climate = gen.landforms_v8.sample, gen.climate_v8.sample

    def prepare(*args):
        gen.grid = client(gen, *args)

    def land(x, y):
        grid = gen.grid
        return grid.land(x, y) if grid is not None and grid.contains(x, y) else python_land(x, y)

    def climate(x, y):
        grid = gen.grid
        return grid.climate(x, y) if grid is not None and grid.contains(x, y) else python_climate(x, y)

    @lru_cache(maxsize=4096)
    def fields(pos):
        grid = gen.grid
        if grid is not None and grid.contains(pos.x, pos.y):
            return grid.fields(pos.x, pos.y)
        return gen._sample_fields(pos)

    # The benchmark subclasses call prepare on future cache misses. Instead
    # remove the temporary methods and their worker references before handoff.
    with (patch.object(gen, "sample_batch", client, create=True),
          patch.object(gen, "grid", None, create=True),
          patch.object(gen, "batch_ns", 0, create=True),
          patch.object(gen, "prepare", prepare, create=True),
          patch.object(gen, "_cached_fields", fields),
          patch.object(gen.landforms_v8, "sample", land),
          patch.object(gen.caves, "landform_at", land),
          patch.object(gen.climate_v8, "sample", climate),
          surface_batches(gen, detailed=True)):
        yield


@contextmanager
def _initialization(gen):
    sync = SettlementPhysicalizationSystem.sync

    def physicalize(system, *args, **kwargs):
        if system.world.generator is not gen:
            return sync(system, *args, **kwargs)
        fields = DetailedSiteSampler(gen)
        with (patch.object(gen, "environmental_fields", fields),
              road_batches(system, fields),
              building_batches(system.skeleton_planner, gen.sample_batch, verify=False),
              construction_batches(system.skeleton_planner, gen.sample_batch)):
            return sync(system, *args, **kwargs)

    with (chunk_batches(gen, {}, margin=RELIEF_RADIUS), regional_batches(gen), entity_batches(gen),
          patch.object(SettlementPhysicalizationSystem, "sync", physicalize)):
        yield


@contextmanager
def _creation(world, resources, client):
    gen = world.generator
    sample = app.HydrologyGenerator._sample_grid
    chunks = world.pre_generate
    features = resources.pre_generate
    simulation = app.Simulation

    def watersheds(planner, width, height, ox, oy, spacing):
        if planner.world_generator is gen:
            gen.prepare(ox * spacing, oy * spacing, width, height, spacing)
        return sample(planner, width, height, ox, oy, spacing)

    def bake(center, radius, *args, **kwargs):
        x0, y0, x1, y1 = app._pregen_bounds(center, radius)
        gen.prepare(x0 - 2, y0 - 2, x1 - x0 + 5, y1 - y0 + 5, 1)
        return chunks(center, radius, *args, **kwargs)

    def place(*args, **kwargs):
        with resource_batches(resources):
            return features(*args, **kwargs)

    def initialize(*args, **kwargs):
        with _initialization(gen):
            return simulation(*args, **kwargs)

    with (_terrain(gen, client), nature_creation(client, generator=gen),
          patch.object(app.HydrologyGenerator, "_sample_grid", watersheds),
          patch.object(world, "pre_generate", bake),
          patch.object(resources, "pre_generate", place),
          patch.object(app, "Simulation", initialize)):
        yield


def _create(sel, progress, client):
    # Use the existing new-world database handoff. Never retry a partially
    # written world, remove a save or open a path claimed by another process.
    db = app.WorldDatabase.create(sel.path, sel.world_name, sel.seed_hex,
                                  handoff=getattr(progress, "handoff", False) is True)
    try:
        with ExitStack() as scope:
            def select(world, origin, resources):
                scope.enter_context(_creation(world, resources, client))
                return find_spawn(world, origin, resources, {})

            scope.enter_context(patch.object(app, "_find_spawn", select))
            return app._open_world(sel, progress, True, workshop_db=db)
    except BaseException:
        db.close()
        raise


@contextmanager
def preview_startup(report=None, *, retain=False):
    """Each eligible load owns its worker until gameplay takes it or the menu returns."""
    original = app._load_context
    menu = app._choose_world
    status = PreviewStatus()

    def choose(term):
        # A failed first checkpoint or interrupted arrival can skip run_game.
        status.release()
        return menu(term)

    def announce(message):
        if report:
            try:
                report(message)
            except (OSError, UnicodeError):
                # A disconnected console must not interrupt the first checkpoint.
                pass

    def load(sel, progress=None, prepare_world=True):
        status.release()
        reason = _python_reason(sel, prepare_world)

        def python_start(why):
            status.backend, status.reason = "python", why
            announce(f"Python startup. {why}")
            return original(sel, progress, prepare_world)

        if isinstance(sel, app.StartSelection) and sel.is_new and sel.origin == "wilderness":
            # Reserve even when a version or mod check selects Python. The
            # wizard and loader can race another preview using the same name.
            sel.path.parent.mkdir(parents=True, exist_ok=True)
            sel.path.touch(exist_ok=False)
        if reason:
            return python_start(reason)
        status.backend, status.reason = "starting", ""
        with ExitStack() as scope:
            try:
                client = scope.enter_context(terrain_worker(require_full=True))
            except (OSError, RuntimeError, ValueError, EOFError) as exc:
                return python_start(f"Blood worker unavailable. {exc}")
            try:
                result = _create(sel, progress, client)
            except Exception as exc:
                status.backend, status.reason = "error", str(exc)
                raise
            if retain:
                status._pending = result.sim, client, scope.pop_all()
        status.backend = "blood"
        status.reason = "World created. " + ("Worker ready for play." if retain else "Released the startup worker.")
        announce(f"Blood preview. {status.reason}")
        return result

    with ExitStack() as hooks:
        hooks.enter_context(patch.object(app, "_load_context", load))
        if retain:
            hooks.enter_context(patch.object(app, "_choose_world", choose))
        hooks.callback(status.release)
        yield status

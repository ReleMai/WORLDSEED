from contextlib import chdir
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import run_worldseed_gpu
from tools import play_blood_preview
from tools.blood_terrain import preview
from tools.blood_terrain import play
from worldseed import app, config
from worldseed.core.coords import WorldPos
from worldseed.ui import startup


class BloodPreviewTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(chdir(self.root))
        self.selection = app.StartSelection(self.root / "test.db", True, "Test",
                                            b"preview".hex(), "Tester", "wilderness")

    def test_normal_loader_for_resumes_other_origins_mods_and_unsupported_versions(self):
        sel = self.selection
        with (patch.object(app, "_load_context") as original,
              patch.object(preview, "terrain_worker") as worker,
              preview.preview_startup() as status):
            for selection, prepare in ((replace(sel, is_new=False), True),
                                       (replace(sel, path=self.root / "partial.db"), False),
                                       (replace(sel, origin="village"), True),
                                       (replace(sel, origin="bandit"), True)):
                self.assertIs(app._load_context(selection, None, prepare), original.return_value)
                original.assert_called_with(selection, None, prepare)
                self.assertEqual(status.backend, "python")
            with patch.object(config, "WORLDGEN_VERSION", 10):
                app._load_context(replace(sel, path=self.root / "version.db"))
                self.assertIn("versions", status.reason)
            for key in ("INITIAL_PREGEN_CHUNK_RADIUS", "LOAD_WARM_CHUNK_RADIUS"):
                with patch.object(app, key, 24):
                    app._load_context(replace(sel, path=self.root / f"{key}.db"))
                    self.assertIn("radii", status.reason)
            manifest = self.root / "mods" / "test" / "manifest.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text("{}", encoding="utf-8")
            app._load_context(replace(sel, path=self.root / "modded.db"))
            self.assertIn("Modded", status.reason)
            worker.assert_not_called()
        self.assertFalse(sel.path.exists())

    def test_abandoned_creation_releases_worker_before_menu(self):
        with (patch.object(preview, "terrain_worker") as worker,
              patch.object(preview, "_create") as create,
              patch.object(app, "_choose_world") as menu,
              preview.preview_startup(retain=True) as status):
            ctx = app._load_context(self.selection)
            self.assertIs(ctx, create.return_value)
            release = worker.return_value.__exit__
            release.assert_not_called()
            menu.side_effect = lambda term: release.assert_called_once()
            app._choose_world(object())
            self.assertIsNone(status._pending)
        release.assert_called_once()

    def test_existing_file_is_never_opened_for_creation(self):
        self.selection.path.write_bytes(b"another game")
        with (patch.object(preview, "terrain_worker") as worker,
              preview.preview_startup(), self.assertRaises(FileExistsError)):
            app._load_context(self.selection)
        worker.assert_not_called()
        self.assertEqual(self.selection.path.read_bytes(), b"another game")
        with (patch.object(config, "WORLDGEN_VERSION", 10),
              patch.object(app, "_load_context") as original,
              preview.preview_startup(), self.assertRaises(FileExistsError)):
            app._load_context(self.selection)
        original.assert_not_called()
        self.assertEqual(self.selection.path.read_bytes(), b"another game")

    def test_missing_worker_uses_python_once_before_opening_database(self):
        with (patch.object(app, "_load_context") as original,
              patch.object(preview, "terrain_worker") as worker,
              patch.object(preview, "_create") as hybrid,
              preview.preview_startup(report=Mock(side_effect=BrokenPipeError)) as status):
            worker.return_value.__enter__.side_effect = FileNotFoundError("no terrain library")
            self.assertIs(app._load_context(self.selection), original.return_value)
            self.assertEqual(status.backend, "python")
            self.assertIn("no terrain library", status.reason)
            worker.assert_called_once_with(require_full=True)
            original.assert_called_once_with(self.selection, None, True)
            hybrid.assert_not_called()

    def test_worker_failure_after_creation_restores_hooks_without_retry_or_deletion(self):
        original, spawn, simulation = app._load_context, app._find_spawn, app.Simulation
        with (patch.object(preview, "terrain_worker") as worker,
              patch.object(preview, "find_spawn", side_effect=TimeoutError("no reply")) as find,
              preview.preview_startup() as status):
            with self.assertRaisesRegex(TimeoutError, "no reply"):
                app._load_context(self.selection)
            self.assertEqual(status.backend, "error")
            worker.return_value.__exit__.assert_called_once()
            self.assertIs(app._find_spawn, spawn)
            self.assertIs(app.Simulation, simulation)
            self.assertFalse(hasattr(find.call_args.args[0].generator, "sample_batch"))
        self.assertIs(app._load_context, original)
        self.assertTrue(self.selection.path.is_file())
        db = app.WorldDatabase.open(self.selection.path)
        try:
            self.assertEqual(db.get_meta("world_seed"), self.selection.seed_hex)
            self.assertIsNone(db.load_component(1, "Position"))
        finally:
            db.close()

    def test_late_hydrology_and_field_reads_have_no_worker_dependency(self):
        registry = app.ContentRegistry.load(config.DATA_DIR)
        gen = app.WorldGenerator(b"preview", registry)
        world = app.World(gen, registry, None, auto_hydrology=False)
        resources = app.ResourceSystem(app.LivingWorldState(), registry, gen.world_seed, world)
        hydro = app.HydrologyGenerator(gen)
        original = (gen._cached_fields, gen.landforms_v8.sample, gen.caves.landform_at,
                    gen.climate_v8.sample, gen.generate_chunk, world.pre_generate,
                    resources.pre_generate, hydro._sample_grid)
        point = WorldPos(32, -16)
        reference = gen.sample_fields(point)
        client = Mock()
        client.return_value.contains.return_value = True
        client.return_value.fields.return_value = reference
        with preview._creation(world, resources, client):
            expected = hydro._sample_grid(1, 1, 2, -1, 16)
            client.assert_called_once_with(gen, 32, -16, 1, 1, 16)
            client.return_value.fields.assert_called_once_with(32, -16)
        client.side_effect = AssertionError("worker already closed")
        self.assertEqual(original, (gen._cached_fields, gen.landforms_v8.sample, gen.caves.landform_at,
                                    gen.climate_v8.sample, gen.generate_chunk, world.pre_generate,
                                    resources.pre_generate, hydro._sample_grid))
        self.assertTrue({"prepare", "grid", "sample_batch", "batch_ns"}.isdisjoint(vars(gen)))
        self.assertEqual(hydro._sample_grid(1, 1, 2, -1, 16), expected)
        self.assertEqual(gen.sample_fields(point), reference)
        hydro._sample_grid(2, 2, 800, -400, 16)
        self.assertEqual(client.call_count, 1)

    def test_play_limits_and_missing_worker_leave_python_in_control(self):
        ctx = Mock()
        sim = ctx.sim
        term = object()
        with (patch.object(app, "run_game") as original, patch.object(play, "terrain_worker") as worker,
              play.preview_gameplay()):
            for mod, gen, plan in (("mods", 9, 17), ("none", 8, 17), ("none", 9, 16)):
                sim.mod_hash = mod
                sim.world.generator.version = gen
                sim.world.settlement_plan_version = plan
                self.assertIs(app.run_game(ctx, term), original.return_value)
            worker.assert_not_called()
            worker.return_value.__enter__.side_effect = FileNotFoundError("no DLL")
            for plan in (17, 18, 19, 20, 21, 22, 23, 24, 25, 26):
                worker.reset_mock()
                sim.world.settlement_plan_version = plan
                self.assertIs(app.run_game(ctx, term), original.return_value)
                worker.assert_called_once_with(require_full=True)
            self.assertEqual(original.call_count, 13)

    def test_live_worker_stops_and_gameplay_exception_is_never_replayed(self):
        ctx = Mock()
        ctx.sim.mod_hash = "none"
        ctx.sim.world.generator.version = 9
        ctx.sim.world.settlement_plan_version = 17
        term = object()
        before = app.run_game
        selector = ctx.sim.npcs.tick_managed_npcs
        with (patch.object(app, "run_game", side_effect=RuntimeError("during turn")) as original,
              patch.object(play, "terrain_worker") as worker,
              play.preview_gameplay(report=Mock(side_effect=BrokenPipeError))):
            worker.return_value.__enter__.return_value.simulation.side_effect = OSError("cost table unavailable")
            with self.assertRaisesRegex(RuntimeError, "during turn"):
                app.run_game(ctx, term)
            original.assert_called_once_with(ctx, term)
            worker.return_value.__exit__.assert_called_once()
            self.assertIs(ctx.sim.npcs.tick_managed_npcs, selector)
        self.assertIs(app.run_game, before)

    def test_launcher_uses_isolated_draft_once_then_returns_to_game_menu(self):
        saves = self.root / "saves"
        saves.mkdir()
        previous = saves / "Blood_Preview.db"
        previous.write_bytes(b"existing")

        def game(args):
            self.assertEqual(args, ["--size", "1280x720"])
            self.assertEqual(Path.cwd(), self.root)
            selection = app._choose_world(None)
            self.assertTrue(selection.is_new)
            self.assertEqual(selection.path.parent, saves)
            self.assertNotEqual(selection.path, previous)
            self.assertEqual(selection.origin, "wilderness")
            self.assertEqual(selection.seed_hex, b"worldseed".hex())
            self.assertIsNone(app._choose_world(None))
            return 0

        with (patch.object(play_blood_preview, "RUNTIME", self.root),
              patch.object(startup, "DEFAULT_SAVE_DIR", saves),
              patch.object(app, "_choose_world", return_value=None) as menu,
              patch.object(run_worldseed_gpu, "main", game)):
            self.assertEqual(play_blood_preview.main(["--seed", "worldseed", "--size", "1280x720"]), 0)
            menu.assert_called_once_with(None)
        self.assertEqual(previous.read_bytes(), b"existing")

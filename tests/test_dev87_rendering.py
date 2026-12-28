"""Dev87 shared plates, room sound, physical doors and recoverable caches."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests import test_dev74_presentation as sound_case
from tests import test_dev75_terrain_routes as route_case
from tests.test_dev83_architecture import shop
from worldseed.persistence.database import WorldDatabase
from worldseed.presentation import gpu_scene_bridge as bridge
from worldseed.presentation import portal_art
from worldseed.presentation.equipment_plate import dress
from worldseed.systems.state import LivingWorldState
from worldseed.ui.body_chart import illustration


class Dev87Rendering(unittest.TestCase):
    def test_empty_equipment_keeps_health_plate_and_fittings_are_removable(self):
        import pygame as pg
        state = LivingWorldState()
        plain = illustration(pg, state, False)
        pixels = pg.image.tobytes(plain, "RGBA")
        dress(pg, plain, {}, "")
        self.assertEqual(pg.image.tobytes(plain, "RGBA"), pixels)
        dress(pg, plain, {"left_arm": "core:forearm_wrap"}, "")
        self.assertNotEqual(pg.image.tobytes(plain, "RGBA"), pixels)
        self.assertEqual(pg.image.tobytes(illustration(pg, state, False), "RGBA"), pixels)

    def test_room_uses_quieter_filtered_weather_and_excludes_wildlife(self):
        fixture = sound_case.PresentationTests()
        fixture.setUp()
        audio = sound_case.LocalSound(fixture.pg)
        fixture.snapshot.weather["wind_speed"] = 40
        inputs = fixture.snapshot, fixture.sim, fixture.vitals, fixture.pack
        with patch.object(audio, "play") as play:
            audio.observe(*inputs)
            volumes = {c.args[0]: c.args[1] for c in play.call_args_list}
            play.reset_mock()
            fixture.snapshot.interior = True
            fixture.snapshot.minute = 123
            fixture.sim.player_pos = fixture.viewer
            storm, fixture.snapshot.weather = fixture.snapshot.weather, ()
            fixture.sim.environment = SimpleNamespace(visual_conditions=lambda minute, pos: (storm, None))
            audio.observe(*inputs)
            inside = {c.args[0]: c.args[1] for c in play.call_args_list}
            for effect in ("rain", "wind", "thunder"):
                self.assertGreater(inside[effect+"_inside"], 0)
                self.assertLess(inside[effect+"_inside"], volumes[effect])
            # Quieting the old outdoor loops sends an explicit zero-volume stop.
            self.assertFalse(inside.get("stream") or inside.get("birds"))

    def test_dirty_bands_include_both_edges_and_transparent_erasures(self):
        from worldseed.presentation.gl_ui_surface import changed_bands
        w, h = 1500, 70
        old = bytes(w*h*4)
        current = bytearray(old)
        for i in (0, 997, w*31+20, w*65, w*h-1):
            current[4*i+3] = 255
        for previous, target in ((old, current), (current, old)):
            self.assertEqual(changed_bands(previous, previous, w, h), ())
            output = bytearray(previous)
            for x, y, width, height in changed_bands(previous, target, w, h):
                for row in range(y, y+height):
                    a = (row*w+x)*4
                    output[a:a+4*width] = target[a:a+4*width]
            self.assertEqual(output, target)

    def test_service_landings_fit_their_own_cells(self):
        cells = tuple((x, y) for x in range(7) for y in range(5))
        shell = replace(shop(), footprint=cells, entrances=((3, 4), (3, 0), (6, 2)),
                        door_uids=("street", "back", "side"))
        for point, side in [((3, 0), "north"), ((6, 2), "east")]:
            self.assertTrue(portal_art.portal_material(shell, point).startswith(side+"-"))
            x, y, w, h = portal_art.door_layout(shell, point)
            self.assertEqual((int(x*7), int(y*5)), point)
            self.assertLessEqual((x+w)*7, point[0]+1)
            self.assertLessEqual((y+h)*5, point[1]+1)

    def test_mixed_material_sources_respect_pixel_budget(self):
        with patch.object(bridge, "MAX_SOURCE_BYTES", 8):
            cache = bridge.GpuMaterialSource(None)
            cache._read("a", lambda: (1, 1, bytes(4)))
            cache._read("b", lambda: SimpleNamespace(rgba=bytes(8)))
            self.assertEqual(list(cache._cache), ["b"])
            self.assertEqual(cache._source_bytes, 8)
            self.assertEqual(cache._read("large", lambda: (3, 1, bytes(12)))[0], 3)
            self.assertEqual(list(cache._cache), ["b"])

    def test_route_reopens_rebuilds_and_replaces_one_slot_on_detour(self):
        fixture = route_case.TerrainRouteTests()
        fixture.setUp()
        planner = fixture.planner
        args = ((0, 32), (12, 32), (0, 0), set(), planner._terrain_projection((0, 0)))
        with TemporaryDirectory() as directory:
            path = Path(directory)/"roads.db"
            db = WorldDatabase.create(path, "test", "0000000000000000")
            try:
                planner.cache_source = db
                first = planner._terrain_path(*args)
                db.connection.commit()
            finally:
                db.connection.close()
            db = WorldDatabase.open(path)
            try:
                planner.cache_source = db
                planner._terrain_paths.clear()
                with patch.object(planner, "_local_path", side_effect=AssertionError):
                    self.assertEqual(first, planner._terrain_path(*args))
                db.connection.execute("UPDATE generated_local_paths SET payload=x'FF'")
                planner._terrain_paths.clear()
                self.assertEqual(first, planner._terrain_path(*args))
                args[3].add(first[2])
                detour = planner._terrain_path(*args)
                self.assertTrue(detour)
                self.assertNotIn(first[2], detour)
                rows = db.connection.execute("SELECT count(*) FROM generated_local_paths")
                self.assertEqual(rows.fetchone()[0], 1)
            finally:
                db.connection.close()

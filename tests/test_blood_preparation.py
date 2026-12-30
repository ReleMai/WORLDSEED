"""Scoped preparation must leave the game's access and placement rules intact."""
from contextlib import ExitStack
from types import SimpleNamespace as Row
import sys
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.forestry import _camp_grid, _channel_checks
from tools.blood_terrain.labor_jobs import _workplace_index
from tools.blood_terrain.labor_supply import _workplace_quotes
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems import interior_furnishing as furnishing
from worldseed.systems.activities import ActivitySystem
from worldseed.systems.interior_state import InteriorFurniture, InteriorPlan, InteriorRect, InteriorRoom
from worldseed.systems.interior_storage import bind_storage
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.world.generator import WorldGenerator
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.world import World


class PreparationTests(unittest.TestCase):
    def test_household_projection_cannot_hide_an_earlier_workplace_edit(self):
        physical = SettlementPhysicalizationSystem(None, None, None, None)
        activities = ActivitySystem(None, None, physical)
        jobs = Row(physicalization=physical, activities=activities, _station_ids=Mock())
        api = Row(client=object(), verify=True, stats={"workplaces": 0})
        piece = Row(uid="forge", piece_id="core:forge_piece", structure_plan_id="smithy")
        skeleton = Row(pieces=[piece])
        with ExitStack() as scope:
            _workplace_index(scope, jobs, Row(_station_available=Mock()), api)
            self.assertEqual(activities._workplace_pieces(skeleton, "smithy"), (piece,))
            physical.register_interior(plan=Row(function="inn", furniture=[Row(uid="bed")]))
            self.assertEqual(activities._workplace_pieces(skeleton, "smithy"), (piece,))
            piece.structure_plan_id = "workshop"
            physical.revision += 1
            physical.register_interior(plan=Row(function="residence", furniture=[Row(uid="table")]))
            self.assertEqual(activities._workplace_pieces(skeleton, "smithy"), ())
            self.assertEqual(activities._workplace_pieces(skeleton, "workshop"), (piece,))

    def test_workplace_snapshot_ends_with_reservation_and_obeys_revisions(self):
        world = World.__new__(World)
        world.revision = 0
        physical = SettlementPhysicalizationSystem(world, None, None, None)
        activities = ActivitySystem(None, None, physical)
        actor = Row(occupation="cook", workplace_id="inn")
        town = Row(uid="town")
        read = activities.work_affordances = Mock(return_value=[])
        with _workplace_quotes(Row(activities=activities), Row(client=object(), verify=False)):
            activities.work_affordances(actor, town)
            activities.work_affordances(actor, town)
            self.assertEqual(read.call_count, 1)
            physical.revision += 1
            activities.work_affordances(actor, town)
            world.revision += 1
            activities.work_affordances(actor, town)
        self.assertIs(activities.work_affordances, read)
        self.assertEqual(read.call_count, 3)

    def test_storage_search_shares_routes_and_retains_unique_bindings(self):
        plan = InteriorPlan("floor", "building", "door", 0, 0, 0, 14000, 14000,
                            entry_x=7000, entry_y=13000, version=5,
                            rooms=[InteriorRoom("room", "Living room", InteriorRect(0, 0, 14000, 14000))])
        rows = [Row(uid=uid, interior_space_id=plan.uid, interior_furniture_uid="", owner="owner",
                    profile_id="core:household_chest") for uid in ("second", "first")]
        with patch.object(furnishing, "_protected_routes", wraps=furnishing._protected_routes) as routes:
            first = bind_storage(plan, rows)
            self.assertEqual(len(first), 2)
            self.assertEqual(first, bind_storage(plan, list(reversed(rows))))
            routes.assert_called_once()
        self.assertEqual(len(plan.furniture), 2)
        self.assertIs(first[rows[0].interior_furniture_uid], rows[0])

    def test_furniture_apron_edges_stay_open_on_exact_contact(self):
        desk = InteriorFurniture("desk", "table", 2000, 2000, 800, 800)
        plan = InteriorPlan("floor", "building", "door", 0, 0, 0, 8000, 8000, furniture=[desk])
        for version, solid, gap in ((4, True, 350), (5, True, 450), (5, False, 120)):
            plan.version = version
            other = InteriorFurniture("other", "chest", 2800+gap, 2000, 900, 900, solid=solid)
            self.assertTrue(furnishing._fits(plan, other, (), ()))
            other.x -= 1
            self.assertFalse(furnishing._fits(plan, other, (), ()))

    def test_channel_bounds_preserve_tangencies_and_domain_specific_tributaries(self):
        hydro = HydrologyGenerator(Row(world_seed=b"camp"), version=2, morphology_version=2)
        exact = hydro._polyline_contains
        path = ((-4, -4), (-4, -4), (2, 5), (12, 5))
        wet = Row(width=2, height=1, flow_to=(-1, 0), river_class=(1, 1))
        dry = Row(width=2, height=1, flow_to=(-1, 0), river_class=(1, 0))
        with _channel_checks(hydro):
            for x in range(-9, 18):
                for y in range(-9, 11):
                    self.assertEqual(hydro._polyline_contains(x, y, path, 4), exact(x, y, path, 4))
            self.assertEqual([hydro._upstream_river_count(d, 0) for d in (wet, dry, wet)], [1, 0, 1])
        self.assertIs(hydro._polyline_contains, exact)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_camp_grid_and_sparse_coast_elevations_restore_after_use(self):
        gen = WorldGenerator(b"camp", ContentRegistry.load(DATA_DIR), version=9)
        gen.attach_hydrology(HydrologyGenerator(gen, version=2, morphology_version=2))
        coast = gen.coast_v8
        points = [(-67, -28), (-128, -64), (-240, 128), (96, -160), (744, 744)]
        expected = [coast._elevation(*p) for p in points]
        with terrain_worker() as client, _camp_grid(gen, client, -67, -28):
            self.assertEqual([coast._elevation(*p) for p in points], expected)
        self.assertFalse(hasattr(gen, "grid"))
        self.assertNotIn("_elevation", vars(coast))

from array import array
from copy import deepcopy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.interior_paths import movement_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.systems import interiors
from worldseed.systems.interior_state import (
    InteriorActor, InteriorFurniture, InteriorPlan, InteriorRect, InteriorRoom,
)


def _fixture():
    plan = InteriorPlan("floor", "shop", "door", -4, 9, 0, 8000, 6000,
                        walls=[InteriorRect(900, 0, 1, 6000)], version=4)
    actor = InteriorActor(plan.uid, 500, 700, action="walk", waypoints=[[1500, 1200]])
    return SimpleNamespace(state=SimpleNamespace(interiors={plan.uid: plan})), plan, actor


def _reply(*coords):
    return memoryview(array("i", coords)), 23


class IndoorMovementTests(unittest.TestCase):
    def test_sliding_changes_only_position_and_releases_hook(self):
        sim, plan, actor = _fixture()
        client = Mock()
        client.simulation.return_value = _reply(680, 800)
        expected = deepcopy(actor)
        expected.x, expected.y = 680, 800
        original = interiors.move_actor
        with movement_batches(sim, client, verify=True) as stats:
            self.assertTrue(interiors.move_actor(plan, actor, 900, 100))
            self.assertEqual(actor, expected)
            self.assertEqual((stats["batches"], stats["verified"], stats["moved"]), (1, 1, 1))
        self.assertIs(interiors.move_actor, original)
        name, params, rows, words = client.simulation.call_args.args
        self.assertEqual((name, words), ("ws_indoor_move_v1", 2))
        self.assertEqual(list(params), [8000, 6000, 180, 500, 700, 900, 100, 1])
        self.assertEqual(list(rows), [900, 0, 1, 6000])

    def test_clear_but_incorrect_position_is_rejected_before_mutation(self):
        sim, plan, actor = _fixture()
        before = deepcopy(actor)
        client = Mock()
        client.simulation.return_value = _reply(670, 800)
        with movement_batches(sim, client, verify=True):
            with self.assertRaisesRegex(AssertionError, "Indoor movement mismatch"):
                interiors.move_actor(plan, actor, 900, 100)
            self.assertEqual(actor, before)

    def test_worker_failure_or_invalid_reply_uses_original_movement_once(self):
        for bad in (TimeoutError("stopped"), (None, 1), _reply(500), _reply(499, 700),
                    _reply(680, 801), _reply(901, 700), _reply(500, 700, 0)):
            sim, plan, actor = _fixture()
            client = Mock()
            client.simulation.side_effect = [bad]
            with self.subTest(bad=bad), movement_batches(sim, client) as stats:
                self.assertTrue(interiors.move_actor(plan, actor, 900, 100))
                self.assertEqual((actor.x, actor.y), (680, 800))
                self.assertFalse(interiors.move_actor(plan, actor, 90, 0))
                self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))
                client.simulation.assert_called_once()

    def test_foreign_plans_modular_homes_and_oversized_geometry_stay_python(self):
        sim, plan, actor = _fixture()
        client = Mock()
        with movement_batches(sim, client) as stats:
            self.assertTrue(interiors.move_actor(deepcopy(plan), actor, 10, 0))
            plan.layout_id = "core:modular_home"
            self.assertFalse(interiors.move_actor(plan, actor, 10, 0))
            plan.layout_id = ""
            plan.walls *= 257
            self.assertTrue(interiors.move_actor(plan, actor, 10, 0))
            plan.walls.clear()
            self.assertTrue(interiors.move_actor(plan, actor, 10, 0))
            self.assertEqual((actor.x, actor.y), (530, 700))
            self.assertEqual(stats["fallback"], 3)
            client.simulation.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_native_clamps_floor_division_furniture_voids_and_corners(self):
        sim, plan, actor = _fixture()
        original = interiors.move_actor
        with terrain_worker() as client, movement_batches(sim, client, verify=True) as stats:
            plan.walls[:] = [InteriorRect(200, 0, 50, 6000)]
            self.assertTrue(interiors.move_actor(plan, actor, -181, 181))
            self.assertEqual((actor.x, actor.y), (439, 881))
            plan.version = 5
            plan.rooms = [InteriorRoom("floor:wing:1", "Wing", InteriorRect(2700, 1200, 1900, 4000))]
            plan.furniture = [InteriorFurniture("desk", "desk", 3900, 2413, 911, 733)]
            actor.x, actor.y = 2000, 800
            self.assertTrue(interiors.move_actor(plan, actor, 2000, 0))
            self.assertLessEqual(actor.x, 2520)
            for solid in (True, False):
                plan.furniture[0].solid = solid
                actor.x, actor.y = 2000, 2600
                self.assertTrue(interiors.move_actor(plan, actor, 10**15, 0))
                self.assertEqual(actor.x == 6000, not solid)
                for x, y in ((430, 180), (1220, 5600), (3719, 2800), (6789, 2100)):
                    for dx, dy in ((0, 0), (90, 91), (-91, -89), (2111, -997), (-3177, 2541),
                                   (4001, 4100), (-10**15, -4100)):
                        actor.x, actor.y = x, y
                        expected = deepcopy(actor)
                        moved = original(plan, expected, dx, dy)
                        self.assertEqual(interiors.move_actor(plan, actor, dx, dy), moved)
                        self.assertEqual(actor, expected)
            self.assertEqual((stats["batches"], stats["verified"]), (60, 60))
            self.assertEqual((stats["errors"], stats["fallback"]), (0, 0))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_native_doorway_probe_and_both_legs_use_current_floor(self):
        sim, plan, actor = _fixture()
        plan.walls = [InteriorRect(900, 0, 25, 600), InteriorRect(900, 1500, 25, 4500)]
        actor.x, actor.y = 720, 700
        expected = deepcopy(actor)
        self.assertTrue(interiors.follow_opening(plan, expected, 180, 0))
        with terrain_worker() as client, movement_batches(sim, client, verify=True) as stats:
            self.assertFalse(interiors.move_actor(plan, actor, 180, 0))
            self.assertTrue(interiors.follow_opening(plan, actor, 180, 0))
            self.assertEqual(actor, expected)
            self.assertEqual((stats["batches"], stats["verified"], stats["moved"]), (5, 5, 4))

"""Residents finish a home detour and return to their scheduled shift."""
import unittest
from types import SimpleNamespace

from tests import test_interiors as fixtures
from worldseed.systems.ai import NPCSystem
from worldseed.systems.interior_state import InteriorFurniture
from worldseed.systems.npc_schedule import daily_schedule


class HomeShiftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.InteriorPortalTests.setUpClass()

    def guard_at_home(self, goal, hunger=0, rest=0):
        sim, house, door = fixtures.InteriorPortalTests().fixture()
        npc = sim.state.npcs["npc:owner"]
        npc.occupation, npc.goal = "guard", goal
        npc.home_id, npc.workplace_id = house.uid, "watchhouse:elsewhere"
        npc.hunger, npc.thirst, npc.rest = hunger, 0, rest
        npc.tasks = []
        shift = next(b for b in daily_schedule(npc, sim.seed) if b.activity == "guard")
        sim.clock.minute = 1440 + shift.start_minute + 30
        npc.x, npc.y, npc.z = door.x, door.y, door.z
        self.assertTrue(sim.interiors.enter_npc(npc, door.uid))
        sim.npcs = NPCSystem(sim.state, sim.seed, None)
        sim.npcs.attach_interior_system(sim.interiors)
        return sim, npc, sim.state.interior_actors[npc.uid]

    def test_voluntary_meal_with_residual_hunger_does_not_consume_the_shift(self):
        sim, npc, actor = self.guard_at_home("eat", hunger=53)
        start = sim.clock.minute
        for minute in range(start + 1, start + 100):
            sim.npcs.tick_update(minute, sim.player_pos)
            if npc.uid not in sim.state.interior_actors:
                break
        self.assertGreater(actor.last_meal_minute, start)
        self.assertEqual(npc.hunger, 53 + 3 * ((minute - start) // 60) - 32)
        self.assertNotIn(npc.uid, sim.state.interior_actors)
        sim.npcs.tick_update(minute + 1, sim.player_pos)
        self.assertEqual(npc.goal, "guard")

    def test_exhausted_worker_finishes_urgent_meal_then_goes_to_bed(self):
        sim, npc, actor = self.guard_at_home("eat", hunger=100, rest=100)
        # A full meal can satisfy urgent hunger. One cabbage is only 45 kcal.
        npc.inventory["core:bread"] = 1
        meals = []
        sim.households = SimpleNamespace(
            manages_meals=lambda worker: True, registry=sim.registry, foods={"core:bread"},
            state=SimpleNamespace(households={npc.family_uid:object()}, household_deliveries={},
                                  meal_grades=sim.state.meal_grades),
            _ledger=lambda home, tick, kind, **details: meals.append((kind, details["item"])))
        start = sim.clock.minute
        for minute in range(start + 1, start + 160):
            sim.interiors.tick_update(minute)
            self.assertIn(npc.uid, sim.state.interior_actors)
            if npc.rest < 100:
                break
        self.assertEqual(meals, [("meal", "core:bread")])
        self.assertNotIn("core:bread", npc.inventory)
        self.assertEqual(npc.metabolism["kcal_eaten"], sim.registry.items["core:bread"].calories)
        self.assertLess(npc.hunger, 80)
        self.assertLess(npc.rest, 100)

    def test_hourly_fatigue_on_exit_does_not_restart_bed_recovery(self):
        sim, npc, actor = self.guard_at_home("rest", rest=20)
        start = sim.clock.minute
        for minute in range(start + 1, start + 160):
            sim.interiors.tick_update(minute)
            if actor.action == "leaving":
                break
        self.assertEqual(actor.action, "leaving")
        self.assertEqual(npc.rest, 0)
        self.assertIn(npc.uid, sim.state.interior_actors)
        # Cross the hourly need boundary while still walking to the door.
        actor.last_need_minute = minute - 59
        sim.interiors.tick_update(minute + 1)
        self.assertEqual(npc.rest, 2)
        self.assertEqual(actor.action, "leaving")
        for tick in range(minute + 2, minute + 80):
            sim.interiors.tick_update(tick)
            if npc.uid not in sim.state.interior_actors:
                break
        self.assertNotIn(npc.uid, sim.state.interior_actors)

    def test_wall_side_chair_has_a_reachable_approach(self):
        sim, npc, actor = self.guard_at_home("eat", hunger=53)
        plan = sim.state.interiors[actor.space_id]
        # Both the south and east sides abut the exterior wall.
        chair = InteriorFurniture("wall-seat", "core:chair_piece", plan.width - 1100,
                                  plan.height - 900, 850, 650)
        plan.furniture = [chair]
        target = sim.interiors.fixture_use_position(plan, chair)
        self.assertIsNotNone(target)
        start = sim.clock.minute
        for minute in range(start + 1, start + 80):
            sim.interiors.tick_update(minute)
            if actor.last_meal_minute >= start:
                break
        self.assertEqual((actor.target_x, actor.target_y), target)
        self.assertGreater(actor.last_meal_minute, start)
        self.assertLess(npc.hunger, 53)

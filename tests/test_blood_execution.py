from array import array
from copy import deepcopy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tests.test_blood_decisions import _fixture as citizen
from tools.blood_terrain.decisions import decision_batches
from tools.blood_terrain.execution import execution_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.systems.interior_state import InteriorActor, InteriorFurniture, InteriorPlan, InteriorRect
from worldseed.systems.interiors import InteriorSystem


def _room():
    floor = InteriorPlan("room", "site", "door", 0, 0, 0, 8000, 6000,
                         walls=[InteriorRect(4900, 0, 10, 6000)], version=5)
    actor = InteriorActor(floor.uid, 500, 700, waypoints=[[4000, 700]])
    npc = SimpleNamespace(uid="a", alive=True)
    sim = SimpleNamespace(state=SimpleNamespace(interiors={floor.uid: floor}, npcs={"a": npc},
                                                interior_actors={"a": actor}))
    system = sim.interiors = InteriorSystem(sim)
    system.tick_update = lambda minute: system._walk_inside(npc, floor, actor)
    return sim, system, actor, floor


def _reply(*words):
    return memoryview(array("i", words)), 5


def _step(x, y):
    return _reply(1, 0, x, y, 0, 0, 0, 0, 0, 0)


class RouteTests(unittest.TestCase):
    def test_reuse_and_geometry_replacement(self):
        sim, system, actor, plan = _room()
        client = Mock()
        client.simulation.side_effect = [_step(x, 700) for x in (1500, 2500, 3500)]
        with execution_batches(sim, client, verify=True) as stats:
            system.tick_update(1)
            system.tick_update(2)
            plan.walls[0].x = 5400
            system.tick_update(3)
        self.assertEqual((actor.x, actor.y, actor.waypoints), (3500, 700, [[4000, 700]]))
        self.assertEqual([c.args[1][0] for c in client.simulation.call_args_list], [1, 0, 1])
        self.assertEqual([stats[k] for k in ("uploads", "reused", "verified", "applied")], [2, 1, 3, 3])
        self.assertNotIn("_walk_inside", vars(system))

    def test_obstacle_or_new_route_after_batch_uses_current_collision(self):
        for obstacle in (True, False):
            sim, system, actor, plan = _room()
            client = Mock()
            client.simulation.return_value = _step(1500, 700)
            before = system.tick_update

            def change(minute):
                if obstacle:
                    plan.furniture.append(InteriorFurniture("sofa", "seat", 680, 200, 500, 900))
                else:
                    actor.waypoints[:] = [[500, 100]]
                before(minute)

            system.tick_update = change
            with execution_batches(sim, client, verify=True) as stats:
                system.tick_update(1)
            self.assertEqual((stats["applied"], stats["stale"]), (0, 1))
            self.assertEqual(actor.x, 500)
            if obstacle:
                self.assertEqual(actor.waypoints, [])
            else:
                self.assertLess(actor.y, 700)

    def test_clear_endpoint_beyond_thin_wall_is_not_a_legal_slide(self):
        sim, system, actor, plan = _room()
        plan.walls[0].x = 950
        client = Mock()
        client.simulation.return_value = _step(1500, 700)
        with execution_batches(sim, client) as stats:
            system.tick_update(1)
        self.assertEqual(stats["errors"], 1)
        self.assertLessEqual(actor.x, 770)

    def test_bad_group_cannot_spend_a_second_tile(self):
        sim, system, actor, plan = _room()
        actor.waypoints = [[1300, 700], [2100, 700]]
        client = Mock()
        client.simulation.return_value = _reply(2, 0, 1300, 700, 2100, 700, 0, 0, 0, 0)
        with execution_batches(sim, client) as stats:
            system.tick_update(1)
        self.assertEqual((stats["errors"], actor.x, actor.waypoints), (1, 1500, [[2100, 700]]))

    def test_reject_entire_group_before_applying_any_movement(self):
        sim, system, actor, plan = _room()
        sim.state.npcs["b"] = SimpleNamespace(uid="b", alive=True)
        sim.state.interior_actors["b"] = deepcopy(actor)
        client = Mock()
        client.simulation.return_value = _reply(*_step(1500, 700)[0], *_step(5000, 700)[0])
        with execution_batches(sim, client) as stats:
            system.tick_update(1)
            system.tick_update(2)
            self.assertEqual(actor.x, 2500)
            self.assertEqual((stats["errors"], stats["applied"]), (1, 0))
        client.simulation.assert_called_once()

    def test_verify_wrong_displacement_without_live_mutation(self):
        sim, system, actor, plan = _room()
        client = Mock()
        client.simulation.return_value = _step(1250, 700)
        before = deepcopy(actor)
        with execution_batches(sim, client, verify=True):
            with self.assertRaises(AssertionError):
                system.tick_update(1)
        self.assertEqual(before, actor)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "requires Blood DLL")
    def test_native_group_negative_steps_zero_corners_blockage_facing_and_eviction(self):
        sim, system, actor, plan = _room()
        people = sim.state.npcs
        actors = sim.state.interior_actors
        for i in range(1, 12):
            uid = str(i)
            actors[uid] = InteriorActor(plan.uid, 2500, 2500, waypoints=[
                [2500, 2500], [2400, 2300], [500, 500+i], [500, 3000], [500, 5500]])
            people[uid] = SimpleNamespace(uid=uid, alive=True)
        actors["1"].x, actors["1"].y, actors["1"].waypoints = 4720, 700, [[6000, 700]]

        def all_walk(minute):
            for uid, subject in actors.items():
                system._walk_inside(people[uid], sim.state.interiors[subject.space_id], subject)

        system.tick_update = all_walk
        with terrain_worker(require_full=True) as worker, execution_batches(sim, worker, verify=True) as stats:
            system.tick_update(1)
            self.assertEqual(actors["1"].waypoints, [])
            self.assertEqual((people["2"].facing_dx, people["2"].facing_dy), (-1, -1))
            self.assertEqual(len(actors["2"].waypoints), 3)
            self.assertEqual((stats["batches"], stats["uploads"], stats["applied"]), (1, 1, 12))
            for i in range(129):
                other = deepcopy(plan)
                other.uid = actor.space_id = f"floor{i}"
                sim.state.interiors[other.uid] = other
                actor.x, actor.y, actor.waypoints = 500, 700, [[4000, 700]]
                system.tick_update(i+2)
                self.assertEqual(actor.x, 1500)
            self.assertGreaterEqual(stats["uploads"], 130)
            self.assertEqual(stats["errors"], 0)


class RoutineTests(unittest.TestCase):
    def test_group_keeps_existing_deadline_and_revalidates_task(self):
        sim, npc, town = citizen()
        system = sim.npcs
        system.state.settlements[town.uid] = town
        system.state.clock_minute = 500
        task = dict(kind="perform", action="eat", duration_minutes=1, started_minute=450)
        npc.tasks.append(task)
        client = Mock()
        client.simulation.side_effect = [_reply(510, 0), _reply(490, 1)]
        with decision_batches(sim, client, verify=True) as stats:
            for _ in system._indexed_tick_npcs((npc,)):
                self.assertEqual(system._routine_clock(task, "eat", 500), (450, 510, False))
            task["complete_minute"] = 490
            for _ in system._indexed_tick_npcs((npc,)):
                task["complete_minute"] = 520
                self.assertEqual(system._routine_clock(task, "eat", 500), (450, 520, False))
        self.assertEqual((stats["deadlines"], stats["invalidated"]), (1, 1))

    def test_group_mutated_needs_are_rescored_and_decisions_in_actor_order(self):
        sim, npc, town = citizen()
        system = sim.npcs
        system.state.settlements[town.uid] = town
        system.state.clock_minute = 480
        npc.thirst = 75
        second = deepcopy(npc)
        second.uid = "a"
        client = Mock()
        client.simulation.side_effect = [_reply(0, 400, 0, 400), _reply(1, 330)]
        with decision_batches(sim, client, verify=True) as stats:
            seen = []
            for actor in system._indexed_tick_npcs((npc, second)):
                seen.append(system.select_utility_goal(actor, town, 480))
                second.thirst, second.hunger = 0, 80
        self.assertEqual(seen, [("drink", 400), ("eat", 330)])
        self.assertEqual((stats["grouped_goals"], stats["invalidated"], stats["verified"]), (1, 1, 2))

    def test_hour_wait_uses_each_tick_instead_of_the_final_clock(self):
        sim, npc, town = citizen()
        system = sim.npcs
        system.state.settlements[town.uid] = town
        system.state.clock_minute = 540
        task = dict(kind="wait", duration_minutes=5)
        npc.tasks = [task]
        client = Mock()
        client.simulation.return_value = _reply(486, 0)
        with decision_batches(sim, client, verify=True) as stats:
            for _ in system._indexed_tick_npcs((npc,), 481):
                self.assertEqual(system._routine_clock(task, "wait", 481), (481, 486, False))
        self.assertEqual(stats["deadlines"], 1)
        self.assertEqual(client.simulation.call_args.args[1][3], 481)

    def test_bogus_work_deadline_cannot_complete_production_early(self):
        sim, npc, town = citizen()
        system = sim.npcs
        system.state.settlements[town.uid] = town
        task = dict(kind="perform", action="work", duration_minutes=1)
        npc.tasks = [task]
        client = Mock()
        client.simulation.return_value = _reply(481, 1)
        with decision_batches(sim, client) as stats:
            for _ in system._indexed_tick_npcs((npc,), 481):
                self.assertEqual(system._routine_clock(task, "work", 481), (481, 541, False))
        self.assertEqual(stats["errors"], 1)

    def test_wrong_due_flag_has_no_side_effect(self):
        sim, npc, town = citizen()
        system = sim.npcs
        system.state.settlements[town.uid] = town
        system.state.clock_minute = 480
        npc.tasks.append(dict(kind="wait", duration_minutes=2))
        before = deepcopy(npc)
        client = Mock()
        client.simulation.return_value = _reply(485, 1)
        with decision_batches(sim, client) as stats:
            self.assertEqual(list(system._indexed_tick_npcs((npc,))), [npc])
            self.assertEqual(stats["errors"], 1)
            self.assertEqual(system._routine_clock(npc.tasks[0], "wait", 480), (480, 485, False))
        self.assertEqual(before, npc)

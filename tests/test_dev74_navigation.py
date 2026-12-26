"""Prepared, actor-aware approaches and interrupted walks."""
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase

from tests.test_auto_pickup import FakeSim
from tests import test_npc_living_routines as routines
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.npc_water import redirect_occupied_source
from worldseed.systems.pathfinding import local_path
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.state import FireCell, FluidCell, LivingWorldState, pos_key
from worldseed.systems.swimming import exposure
from worldseed.ui.auto_pickup import walk_to_visible_target
from worldseed.ui.npc_activity import activity_label
from worldseed.world.regional_plan import CrossingPlan


class NavigationTests(TestCase):
    def setUp(self):
        self.state, self.town, self.n, self.ai = routines.NPCLivingRoutineTests().fixture()
        self.origin = WorldPos(0, 0)

    def tick(self, minute):
        self.ai.execute_tick(self.n, self.town, minute, self.origin)

    def occupied_well(self):
        peer = deepcopy(self.n)
        peer.uid, peer.x, peer.y = "npc:waiting", 2, 0
        peer.tasks = [dict(kind="wait", until=500)]
        self.state.npcs[peer.uid] = peer
        self.ai.rebuild_spatial_index()
        row = NS(actor_uid=self.n.uid, status="reserved", activity="draw_water",
                 target_kind="fixture", metadata={}, x=3, y=0, use_x=2, use_y=0, use_z=0)
        task = dict(kind="move", x=2, y=0, _route_failures=3, _local_path=[[1,0],[2,0]])
        return peer, row, task

    def test_water_lease_can_change_sides_without_displacing_occupant(self):
        peer, row, task = self.occupied_well()
        redirect_occupied_source(self.ai, self.n, row, task, 0)
        self.assertEqual((row.actor_uid, row.status, row.x, row.y), (self.n.uid, "reserved", 3, 0))
        self.assertEqual((row.use_x, row.use_y), (3, -1))
        self.assertEqual(task, dict(kind="move", x=3, y=-1))
        self.assertEqual(peer.tasks, [dict(kind="wait", until=500)])

    def test_only_well_approach_requests_idle_resident_walk_instead_of_warping(self):
        peer, row, task = self.occupied_well()
        self.ai.world.is_passable = lambda pos: pos.y == 0 and pos.x <= 2
        redirect_occupied_source(self.ai, self.n, row, task, 0)
        self.assertEqual((peer.x, peer.y), (2, 0))
        self.assertEqual((row.use_x, row.use_y), (2, 0))
        self.assertTrue(peer.tasks[0]["clear_frontage"])
        self.assertEqual((peer.tasks[0]["x"], peer.tasks[0]["y"]), (1, 0))
        self.assertEqual(peer.tasks[1:], [dict(kind="wait", until=500)])

    def test_river_lease_uses_a_dry_cardinal_alternative_even_when_water_is_passable(self):
        peer, row, task = self.occupied_well()
        row.target_kind, row.activity = "bank", "drink_freshwater"
        def tile(p):
            dry = p.x < 3 or (p.x, p.y) == (3, 1)
            return NS(terrain=NS(passable=True, tags=() if dry else ("freshwater",)))
        self.ai.world.prepared_tile_at = tile
        redirect_occupied_source(self.ai, self.n, row, task, 0)
        self.assertEqual((row.x, row.y, row.use_x, row.use_y), (3, 0, 3, 1))
        self.assertEqual(task, dict(kind="move", x=3, y=1))
        self.assertEqual(peer.tasks[0]["kind"], "wait")

    def test_blocked_bank_preserves_pending_delivery_and_never_pushes_waiter_into_water(self):
        peer, row, task = self.occupied_well()
        row.target_kind, row.activity = "bank", "drink_freshwater"
        delivery = dict(kind="move", x=9, y=0, delivery_uid="paid")
        peer.tasks.append(delivery)
        def tile(p):
            dry = p.x <= 2 and p.y == 0
            return NS(terrain=NS(passable=True, tags=() if dry else ("freshwater",)))
        self.ai.world.prepared_tile_at = tile
        redirect_occupied_source(self.ai, self.n, row, task, 0)
        self.assertEqual((row.use_x, row.use_y), (2, 0))
        self.assertEqual((peer.tasks[0]["x"], peer.tasks[0]["y"]), (1, 0))
        self.assertEqual(peer.tasks[1:], [dict(kind="wait", until=500), delivery])
        self.assertEqual((peer.x, peer.y), (2, 0))

    def test_final_job_report_keeps_earlier_stall_after_replanning(self):
        from worldseed.labs.npc_jobs import NPCJobLab
        lab = NPCJobLab(scenario="blocked_path")
        lab.run(900)
        metrics = lab.snapshot()["metrics"]
        self.assertTrue(any("Earlier walk stalled" in line for line in metrics["diagnostics"]))
        self.assertFalse(metrics["produced"])

    def test_weighted_search_and_long_window(self):
        seen = set()
        def cost(p):
            self.assertNotIn(p, seen)
            seen.add(p)
            return 8 if p.y == 1 else 12
        route = local_path(self.origin, WorldPos(11, 0), cost, 320, min_cost=8)
        self.assertEqual(sum(p.y == 1 for p in route), 12)
        self.assertLessEqual(len(seen), 320*4)
        diagonal = local_path(self.origin, WorldPos(40, 40), lambda p: 12, 1000, min_cost=8)
        self.assertEqual(len(diagonal), 81)

    def test_ordinary_walk_prefers_open_destination_and_uses_frontage_only_if_blocked(self):
        goal = WorldPos(2, 0)
        def plan(exact=False):
            return self.ai._plan_walk(self.n, self.origin, goal, 540, exact)
        self.assertEqual(plan(), [self.origin, WorldPos(1, 0), goal])
        self.ai.world.is_passable = lambda p: p != goal
        self.assertEqual(plan(), [self.origin, WorldPos(1, 0)])
        self.assertEqual(plan(exact=True), [])

    def test_far_trip_can_pass_unreachable_proxy_and_uses_no_unknown_surface(self):
        def read(p):
            if p.y not in (0, 1) or p == WorldPos(24, 0):
                return None
            return NS(terrain=NS(passable=True, tags=()))
        self.ai.world = NS(prepared_tile_at=read, is_passable=lambda p: self.fail("loaded unknown terrain"))
        self.n.tasks = [dict(kind="move", x=68, y=0, exact=True, physical_path=True)]
        for minute in range(0, 180, 5):
            if not self.n.tasks:
                break
            self.tick(minute)
        self.assertEqual((self.n.x, self.n.y), (68, 0))

    def test_cached_route_repaired_before_entering_fire_and_flood(self):
        self.ai.continuous_motion_enabled = True
        self.n.tasks = [dict(kind="move", x=6, y=0, exact=True)]
        self.tick(5)
        self.assertEqual(self.n.tasks[0]["_local_path"][0], [1, 0])
        self.state.fires["1,0,0"] = FireCell(1, 0, 0, 30, 80)
        self.state.fluids["0,-1,0"] = FluidCell(0, -1, 0, "water", 220)
        self.tick(10)
        self.assertEqual(self.n.tasks[0]["_local_path"][0], [0, 1])

    def test_active_bridge_damage_and_repair_without_rematerialization(self):
        pos = WorldPos(1, 0)
        physical = SettlementPhysicalizationSystem(self.ai.world, NS(settlement_pieces={}), None, None)
        span = CrossingPlan("bridge", "route", 1, 0, kind="bridge", cells=[(1,0)], landing_b=(2,0))
        road = NS(uid="road", route_id="route", road_class="road", polyline=[(1,0)])
        physical._index_regional_route(road, [span])
        self.assertIs(physical.crossing_at(WorldPos(2,0)), span)
        self.assertIsNone(physical.crossing_at(WorldPos(1,0,-1)))
        self.ai.world.is_passable = lambda p: p != pos
        self.ai.settlement_physicalization = physical
        self.ai.route_planner = NS(crossing_blocked=lambda rid, cid, minute: 10 <= minute < 30)
        self.ai.world.tile_at = lambda p: NS(terrain=NS(tags=["water"]))
        self.ai.building = NS(structure_at=lambda p: None, passable=lambda p, base: base)
        scene = NS(settlement_physicalization=physical, route_planner=self.ai.route_planner,
                   building=self.ai.building, environment=NS(fluid_at=lambda p: None), world=self.ai.world)
        for minute, expected in ((5,True), (10,False), (30,True)):
            scene.clock = NS(minute=minute)
            self.assertEqual(self.ai.movement_passable(self.n, pos, minute), expected)
            self.assertEqual(exposure(scene, pos).mode, "dry" if expected else "swimming")

    def test_failed_routine_releases_without_performing_and_retries_after_cooldown(self):
        self.ai.world.is_passable = lambda p: p == self.origin
        self.n.hunger = 90
        self.n.tasks = [dict(kind="move", x=5, y=0, schedule_goal="eat"),
                        dict(kind="perform", action="eat")]
        self.tick(5)
        self.assertIn("Route blocked", activity_label(self.n))
        saved = self.state.to_dict()
        restored = LivingWorldState.from_dict(saved)
        self.assertEqual(restored.npcs[self.n.uid].tasks, self.n.tasks)
        saved["npcs"][self.n.uid]["tasks"][0]["_route_failures"] = 5
        self.assertIn(f"invalid route retries: {self.n.uid}", validate_sim_state(saved))
        self.tick(10)
        self.tick(15)
        self.assertEqual(self.n.tasks[0]["_route_failures"], 2)
        self.tick(20)
        self.tick(35)
        self.assertFalse(self.n.tasks)
        self.assertEqual(self.n.hunger, 90)
        self.assertNotEqual(self.ai.select_utility_goal(self.n, self.town, 36)[0], "eat")
        self.assertEqual(self.ai.select_utility_goal(self.n, self.town, 80)[0], "eat")

    def test_protected_cargo_survives_retries_and_unlock(self):
        self.ai.world.is_passable = lambda p: False
        self.n.inventory["core:wheat"] = 1
        self.n.tasks = [dict(kind="move", x=2, y=0, schedule_goal="work", delivery_uid="paid", exact=True),
                        dict(kind="perform", action="household_dropoff", delivery_uid="paid")]
        for minute in (5,10,20,35,65):
            self.tick(minute)
        self.assertEqual(self.n.tasks[0]["_route_failures"], 4)
        self.ai.world.is_passable = lambda p: True
        self.tick(95)
        self.assertEqual(self.n.x, 2)
        self.assertEqual(self.n.inventory, {"core:wheat":1})
        self.assertEqual(self.n.tasks[0]["delivery_uid"], "paid")

    def test_player_and_resident_choose_same_detour_around_shallows(self):
        sim = FakeSim()
        sim.registry.terrains["water"] = NS(passable=True, tags=("water", "shallow"))
        def read(p):
            tid = "water" if p.y == 0 and 0 < p.x < 5 else "core:grass"
            return NS(terrain_id=tid, terrain=sim.registry.terrains[tid])
        sim.world.prepared_tile_at = self.ai.world.prepared_tile_at = read
        target = WorldPos(5, 0)
        route = self.ai._plan_walk(self.n, self.origin, target, 0, True)
        self.assertEqual(walk_to_visible_target(sim, 1, target, landing=target), (7, ""))
        self.assertEqual([(cmd.dx,cmd.dy) for cmd in sim.calls],
                         [(q.x-p.x,q.y-p.y) for p,q in zip(route,route[1:])])

    def test_player_stops_before_new_hazard_without_probing(self):
        sim = FakeSim()
        execute = sim.execute
        def ignite_after_step(cmd):
            execute(cmd)
            sim.state.fires = {pos_key(2,0,0): FireCell(2,0,0,30,80)}
        sim.execute = ignite_after_step
        moved, message = walk_to_visible_target(sim, 1, WorldPos(4, 0))
        self.assertEqual((moved, len(sim.calls)), (1, 1))
        self.assertIn("obstacle", message)

    def test_opposite_walkers_cannot_mirror_each_other_across_two_lanes(self):
        from tests.test_active_npc_movement import _fixture, _walker
        from worldseed.systems.free_movement import update_npcs_free
        a, b = _walker("a"), _walker("b", y=1)
        sim = _fixture(a, b)
        sim.npcs.world.is_passable = lambda p: p.x in (0, 1)
        for actor, y in ((a, 4), (b, -4)):
            actor.tasks = [dict(kind="move", exact=True, x=0, y=y)]
        for minute in range(30):
            for actor in (a, b):
                sim.npcs.execute_tick(actor, self.town, minute, self.origin)
            for _ in range(6):
                update_npcs_free(sim, 1/12)
                self.assertNotEqual((a.x, a.y), (b.x, b.y))
        self.assertEqual((a.y, b.y), (4, -4))

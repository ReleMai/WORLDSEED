import unittest
from types import SimpleNamespace as Row

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems import npc_portals
from worldseed.systems.ai import NPCSystem
from worldseed.systems.building_shells import shell_from_plan
from worldseed.systems.interior_furnishing import furnish_plan
from worldseed.systems.interior_state import InteriorRect
from worldseed.systems.interiors import InteriorSystem, _segment_hits_rect, build_interior
from worldseed.systems.npc_commerce import at_market
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState
from worldseed.world.regional_plan import RoomPlanState, StructurePiecePlan, StructurePlanState


def resident(uid, x, y):
    return NPCState(uid, uid, 30, "scholar", [], x, y, 0, "town", "")


def setup(function="archive"):
    state = LivingWorldState()
    town = SettlementState("town", "Town", 0, 0, 3, 3, 40, "culture", "religion", "faction")
    state.settlements[town.uid] = town
    site = StructurePlanState("site", "town", "core:house", function, enclosed=True, entrance=(3, 4),
                              footprint=[(x, y) for x in range(7) for y in range(5)])
    doors = {key: Row(uid=key, structure_plan_id="site", property_id="site", role="entrance",
                      x=x, y=y, z=0, locked=False, access="public", owner_uid="town")
             for key, (x, y) in (("south", (3, 4)), ("east", (6, 2)))}
    steps = {"south": WorldPos(3, 5), "east": WorldPos(7, 2)}
    shell = shell_from_plan(site, town.uid, doors.values())
    physical = Row(shell_for_building=lambda uid: shell if uid == site.uid else None,
                   shell_at=lambda pos: shell if (pos.x, pos.y) in shell.footprint else None,
                   skeleton_for=lambda uid: Row(structures=[site]),
                   frontage_for=lambda uid, key="south": steps[key],
                   cell_at=lambda p: None, door_at=lambda p: Row(structure_piece_role="entrance")
                   if (p.x, p.y) in shell.entrances else None)
    security = Row(door_by_id=doors.get,
                   authorized_actor=lambda d, uid: state.npcs[uid].workplace_id == d.property_id,
                   blocks_actor=lambda p, uid, minute=None: any(
                       (d.x, d.y) == (p.x, p.y) and d.locked and not security.authorized_actor(d, uid)
                       for d in doors.values()))
    sim = Row(world=Row(settlement_plan_version=15), seed=b"door", state=state,
              settlement_physicalization=physical, property_security=security,
              clock=Row(minute=600), player_pos=WorldPos(6, 8))
    ai = sim.npcs = NPCSystem(state, sim.seed, None, sim.world)
    ai.property_security = security
    ai.settlement_physicalization = physical
    ai._walk_cost = lambda n, p, m, wet=False: 0 if physical.shell_at(p) else 10
    plan = build_interior(site, doors["south"], shell=shell)
    furnish_plan(plan)
    state.interiors[plan.uid] = plan
    ai.interiors = sim.interiors = InteriorSystem(sim)
    ai.interiors._prepare = lambda door: plan
    return sim, town, shell, doors


def walk(npc, action="learn"):
    npc.goal = action
    npc.tasks = [dict(kind="move", x=3, y=5, schedule_goal=action),
                 dict(kind="perform", action=action, schedule_goal=action)]
    return npc.tasks[0]


class DoorTrafficTests(unittest.TestCase):
    def test_oldest_approach_has_priority_and_a_waiter_keeps_their_trip(self):
        sim, town, shell, doors = setup()
        doors["east"].locked = True
        first, second = resident("Z", 3, 6), resident("A", 2, 6)
        sim.state.npcs = {n.uid: n for n in (first, second)}
        sim.npcs.rebuild_spatial_index()
        for i, n in enumerate((first, second)):
            task = walk(n)
            npc_portals.plan_visit(sim.npcs, n, town, 600+i)
            dest = npc_portals.approach(sim.npcs, n, task, 600+i)
            if i == 0:
                self.assertEqual(dest, WorldPos(3, 5))
            else:
                self.assertIn("_stage", task)
                self.assertNotEqual(dest, WorldPos(3, 5))
                self.assertFalse(npc_portals.by_door(sim.settlement_physicalization, dest or WorldPos(n.x, n.y)))
        restored = LivingWorldState.from_dict(sim.state.to_dict())
        self.assertEqual(restored.npcs["A"].tasks, second.tasks)
        first.tasks = []
        self.assertEqual(npc_portals.approach(sim.npcs, second, task, 602), WorldPos(3, 5))
        self.assertNotIn("_stage", task)
        self.assertEqual(second.tasks[1]["action"], "learn")

    def test_both_real_doors_lead_to_distinct_study_places_and_one_timed_effect(self):
        sim, town, shell, doors = setup()
        people = (resident("Ada", 3, 5), resident("Bo", 7, 2))
        sim.state.npcs = {n.uid: n for n in people}
        sim.npcs.rebuild_spatial_index()
        for n in people:
            walk(n)
            sim.npcs.execute_tick(n, town, 600, sim.player_pos)
        self.assertEqual(set(sim.interiors.door_open_until), set(doors))
        self.assertEqual(set(sim.state.interior_actors), {"Ada", "Bo"})
        for minute in range(601, 640):
            sim.interiors.tick_update(minute)
        actors = list(sim.state.interior_actors.values())
        self.assertEqual(len({(a.target_x, a.target_y) for a in actors}), 2)
        self.assertTrue(all(a.action == "studying" and not a.waypoints for a in actors))
        for n in people:
            self.assertGreater(n.tasks[0]["started_minute"], 600)
            self.assertEqual(n.literacy, 0)
        until = max(n.tasks[0]["complete_minute"] for n in people)
        for minute in range(640, until+1):
            for n in people:
                if n.tasks:
                    a = sim.state.interior_actors[n.uid]
                    from worldseed.systems.npc_visits import tick
                    tick(sim.interiors, n, sim.state.interiors[a.space_id], a, town, minute)
        self.assertEqual([n.literacy for n in people], [1, 1])

    def test_closed_archive_rejects_visitors_but_not_staff(self):
        sim, town, shell, doors = setup()
        pupil, staff = resident("student", 3, 5), resident("teacher", 7, 2)
        staff.workplace_id = shell.uid
        sim.state.npcs = {n.uid: n for n in (pupil, staff)}
        sim.npcs.rebuild_spatial_index()
        for door in doors.values():
            door.locked = True
            door.access = "restricted"
        walk(pupil)
        walk(staff, "work")
        self.assertFalse(sim.interiors.enter_visit_npc(pupil, "south", 600))
        self.assertTrue(sim.interiors.enter_visit_npc(staff, "east", 600))
        self.assertNotIn("student", sim.state.interior_actors)

    def test_idle_waiter_clears_threshold_without_discarding_the_timer(self):
        sim, town, _, _ = setup()
        keeper = resident("keeper", 3, 5)
        sim.state.npcs[keeper.uid] = keeper
        sim.npcs.rebuild_spatial_index()
        wait = dict(kind="wait", reason="water", complete_minute=630, started_minute=600)
        keeper.tasks = [wait]
        npc_portals.clear_waiter(sim.npcs, keeper, 602)
        self.assertTrue(keeper.tasks[0]["clear_frontage"])
        self.assertIs(keeper.tasks[-1], wait)
        self.assertFalse(npc_portals.by_door(sim.settlement_physicalization,
                        WorldPos(keeper.tasks[0]["x"], keeper.tasks[0]["y"])))

    def test_market_access_requires_the_same_building_and_actual_arrival(self):
        sim, town, shell, doors = setup("market")
        merchant = resident("merchant", 7, 2)
        sim.state.npcs[merchant.uid] = merchant
        sim.npcs.rebuild_spatial_index()
        walk(merchant, "market_shift")
        sim.npcs.execute_tick(merchant, town, 600, sim.player_pos)
        point = WorldPos(3, 5)
        self.assertFalse(at_market(sim.state, sim.settlement_physicalization, merchant, town, point))
        for minute in range(601, 651):
            sim.interiors.tick_update(minute)
            if merchant.tasks[0].get("started_minute") == minute:
                break
        self.assertEqual(merchant.tasks[0].get("started_minute"), minute)
        self.assertTrue(at_market(sim.state, sim.settlement_physicalization, merchant, town, point))
        self.assertFalse(at_market(sim.state, sim.settlement_physicalization, merchant, town, point.moved(1, 0)))

    def test_overflow_uses_vacant_real_beds_without_moving_people_or_cargo(self):
        sim, town, _, _ = setup()
        state = sim.state
        residents = [resident(str(i), 10+i, 5) for i in range(3)]
        homes, rooms, pieces = [], [], []
        for i in range(4):
            uid = f"home:{i}"
            homes.append(StructurePlanState(uid, town.uid, "core:house", "residence" if i else "barracks",
                                            entrance=(10+i*5, 7), enclosed=True))
            rooms.append(RoomPlanState("room:"+uid, uid, "bedroom", fixture_ids=["bed:"+uid]))
            pieces.append(StructurePiecePlan("bed:"+uid, uid, "core:single_bed_piece", 1, 1, role="fixture"))
        skeleton = Row(structures=homes, rooms=rooms, pieces=pieces, parcels=[])
        binder = SettlementPopulationBinder(state, ContentRegistry.load(DATA_DIR), sim.seed,
                                            Row(skeleton_for=lambda uid: skeleton))
        for n in residents:
            n.home_id, n.occupation = "home:0", "guard"
            state.npcs[n.uid] = n
        town.property_owners["home:1"] = "player"
        residents[2].tasks = [dict(kind="move", storage_task=True, container_uid="chest")]
        binder.bind_settlement(town, reposition_unbound=False)
        self.assertEqual({n.home_id for n in residents}, {"home:0", "home:2", "home:3"})
        self.assertEqual(residents[2].home_id, "home:0")
        before = [(n.uid, n.x, n.y, n.home_id, n.bed_fixture_id) for n in residents]
        binder.bind_settlement(town, reposition_unbound=False)
        self.assertEqual(before, [(n.uid, n.x, n.y, n.home_id, n.bed_fixture_id) for n in residents])
        self.assertEqual([n.x for n in residents], [10, 11, 12])
        self.assertTrue(all(n.bed_fixture_id == "bed:"+n.home_id for n in residents))
        newcomer = resident("newcomer", 15, 5)
        state.npcs[newcomer.uid] = newcomer
        binder.bind_settlement(town, reposition_unbound=False)
        self.assertNotEqual(newcomer.home_id, "home:1")

    def test_segment_tangency_and_reversed_routes(self):
        rect = InteriorRect(5, 5, 9, 7)
        for a, b, touches in [((3, 3), (5, 5), True), ((1, 12), (20, 12), True),
                              ((5, 5), (5, 5), True), ((1, 1), (1, 1), False),
                              ((1, 7), (7, 1), False), ((3, 7), (7, 3), True)]:
            self.assertEqual(_segment_hits_rect(a, b, rect), touches)
            self.assertEqual(_segment_hits_rect(b, a, rect), touches)

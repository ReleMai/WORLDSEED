"""Embodied residents, town-board access and continuous outdoor clearance."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Row
import unittest

from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.sim.commands import MoveCommand
from worldseed.sim.engine import TickResult
from worldseed.systems.activities import ActivitySystem
from worldseed.systems.ai import NPCSystem
from worldseed.systems.commission_offers import board_location
from worldseed.systems.free_movement import update_player_free
from worldseed.systems.generation import ProceduralSocietyGenerator
from worldseed.systems.pen_routines import tend_pens
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.spatial_index import CreatureSpatialMap
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState, StructureInstance, pos_key


class VillageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.state.creatures = CreatureSpatialMap()
        self.town = town = SettlementState("v", "Vale", 0, 0, 4, 4, 29, "c", "r", "f",
                                            wealth=720, stocks={"core:wood": 32})
        self.state.settlements[town.uid] = town
        cells = [(x,y) for x in range(1,8) for y in range(1,8)]
        self.pen = Row(uid="pen", cells=cells, kind="farm", purpose="animal_pen",
                       livestock_species_ids=["core:chicken","core:pig"], structure_ids=["yard"])
        self.fixture = Row(uid="trough", x=4, y=4, role="worksite_fixture",
                           structure_plan_id="yard", piece_id="core:dev43_livestock_trough_piece")
        self.skeleton = Row(parcels=[self.pen], pieces=[self.fixture], plan=Row(housing_capacity=22),
                            structures=[Row(uid="yard", function="animal_pen", enclosed=False, destroyed=False)])
        self.physical = Row(skeleton_for=lambda uid:self.skeleton, cell_at=lambda p:None,
                            passable=lambda p,ground:ground and (p.x,p.y)!=(4,4))
        self.world = Row(is_passable=lambda p:True)
        self.ai = NPCSystem(self.state, b"village", None, self.world, self.physical)
        self.binder = SettlementPopulationBinder(self.state, self.registry, b"village", self.physical)
        self.ai.attach_settlement_population(self.physical, self.binder)
        self.activities = ActivitySystem(self.state, self.registry, self.physical, self.world)
        self.ai.attach_activity_system(self.activities)

    def resident(self, uid, role, x, y):
        n = NPCState(uid, uid, 26, role, [], x, y, 0, "v", "f", workplace_id="yard", home_id="home")
        self.state.npcs[uid] = n
        self.ai._index_npc(n)
        return n

    def test_existing_town_promotes_once_and_conserves_purses_and_goods(self):
        generator = ProceduralSocietyGenerator(b"village", self.registry)
        def run():
            return generator.active_households(self.state, self.town, self.skeleton)
        self.resident("old", "teacher", 0, 2)
        people = run()
        self.assertEqual(len(people), 15)
        self.assertIn("herder", {n.occupation for n in people})
        self.assertEqual(sum(n.wealth for n in people)+self.town.wealth, 720)
        self.assertEqual(self.town.stocks, {"core:wood":32})
        self.assertEqual(self.town.population, 29)
        self.state.npcs.update({n.uid:n for n in people})
        people[0].alive=False
        people[1].settlement_id="away"
        self.assertEqual(run(), [])
        loaded=LivingWorldState.from_dict(self.state.to_dict())
        self.assertEqual(generator.active_households(loaded, loaded.settlements["v"], self.skeleton), [])
        self.assertEqual(loaded.npcs["old"].occupation, "teacher")
        self.assertEqual(loaded.settlements["v"].wealth, self.town.wealth)

    def test_herder_walks_through_gate_and_animals_respond_only_after_arrival(self):
        herd = self.state.creatures
        self.binder._sync_livestock(self.town, self.skeleton)
        self.assertEqual(len(herd), 4)
        for c in herd.values():
            c.thirst=70
        n = self.resident("keeper", "herder", -1, 3)
        self.physical.passable=lambda p,ground:ground and (p.x,p.y)!=(4,4) and (p.x!=0 or p.y==3)
        n.tasks=self.activities.plan_work(n, self.town, 500)
        lease=self.state.activity_reservations[n.tasks[0]["reservation_uid"]]
        self.assertEqual(self.activities.progress(lease.uid, n.uid, 500), "not_at_target")
        second=self.resident("second","herder",-2,1)
        self.assertFalse(self.activities.plan_work(second, self.town,500))
        player=WorldPos(-3,3)
        reached=set()
        for minute in range(501,590):
            tend_pens(self.ai, minute, player)
            for animal in herd.values():
                self.assertIn((animal.x,animal.y),self.pen.cells)
                self.assertNotEqual((animal.x,animal.y),(4,4))
                self.assertIn(animal, herd.near_rect(animal.x,animal.y,animal.x,animal.y,0))
                if animal.thirst<70:
                    self.assertEqual(lease.status,"active")
                    reached.add(animal.uid)
            self.ai.execute_tick(n,self.town,minute,player)
            if lease.status=="completed":
                break
        self.assertTrue(reached)
        self.assertEqual(lease.status,"completed")
        self.assertEqual((n.x,n.y),(lease.use_x,lease.use_y))
        self.assertGreaterEqual(lease.completed_minute-lease.started_minute,60)
        self.assertEqual(self.town.stocks,{"core:wood":32})
        before=[(a.x,a.y,a.thirst) for a in herd.values()]
        tend_pens(self.ai,minute+1,WorldPos(500,500))
        self.assertEqual(before,[(a.x,a.y,a.thirst) for a in herd.values()])

    def test_baker_must_arrive_then_hold_a_real_oven_for_an_hour(self):
        self.fixture.piece_id="core:bakery_oven_piece"
        n = self.resident("baker","baker",0,3)
        n.tasks=self.activities.plan_work(n,self.town,500)
        lease=self.state.activity_reservations[n.tasks[0]["reservation_uid"]]
        self.assertEqual(n.tasks[-1]["action"],"oven_duty")
        self.assertEqual(lease.target_uid,self.fixture.uid)
        self.assertEqual(self.activities.progress(lease.uid,n.uid,501),"not_at_target")
        for minute in range(502,577):
            self.ai.execute_tick(n,self.town,minute,WorldPos(0,0))
        self.assertEqual(lease.status,"completed")
        self.assertGreaterEqual(lease.completed_minute - lease.started_minute,60)
        self.assertEqual(self.town.stocks,{"core:wood":32})

    def test_locked_lane_and_occupied_destination_do_not_cause_teleport_or_discard(self):
        n=self.resident("walker","farmer",0,0)
        self.resident("visitor","guard",5,0)
        self.ai.property_security=Row(blocks_actor=lambda p,uid,minute:p==WorldPos(2,0) and uid=="walker")
        goal=WorldPos(5,0)
        route=self.ai._plan_walk(n,WorldPos(0,0),goal,540,True)
        self.assertTrue(route)
        self.assertNotIn(WorldPos(2,0),route)
        self.assertNotIn(goal,route)
        self.assertEqual(abs(route[-1].x-5)+abs(route[-1].y),1)
        self.assertEqual((n.x,n.y),(0,0))

    def test_conversation_cannot_continue_after_the_listener_walks_away(self):
        a=self.resident("a","farmer",0,0)
        b=self.resident("b","merchant",1,0)
        a.goal=b.goal="socialize"
        self.ai.generate_plan(a,self.town,1040)
        self.ai.execute_tick(a,self.town,1040,WorldPos(0,0))
        self.ai.execute_tick(a,self.town,1041,WorldPos(0,0))
        self.assertEqual(a.tasks[0]["kind"], "social")
        b.x=3
        self.ai.execute_tick(a,self.town,1045,WorldPos(0,0))
        self.assertFalse(a.tasks)
        self.assertFalse(a.memories)

    def scene(self, kind):
        root = self.enterContext(TemporaryDirectory())
        fixture = build_fixture(kind, self.registry, Path(root))
        self.addCleanup(fixture.close)
        return fixture.sim

    def test_town_board_has_a_clear_reading_position_and_leaves_market_walkable(self):
        sim=self.scene("village_street")
        plan=sim.settlement_physicalization
        uid,=plan.active_settlement_ids
        board=plan.board_points[uid]
        market=plan.market_points[uid]
        self.assertNotEqual(board,market)
        self.assertFalse(plan.cell_at(board).road_ids)
        self.assertFalse(sim.building.passable(board,True))
        self.assertTrue(sim.building.passable(market,True))
        self.assertIsNone(plan.board_at(WorldPos(board.x,board.y,-1)))
        self.assertNotIn(board,{plan.frontage_for(s.uid) for s in plan.skeleton_for(uid).structures})
        sim.entities.get(sim.player_id,Position).value=market
        sim.state.visited_settlements=[uid]
        self.assertEqual(board_location(sim)[1],board)
        self.assertLessEqual(board_location(sim)[2],2)
        inv=Inventory()
        inv.add("core:wood",10)
        self.assertFalse(sim.building.place("core:wood_wall",board,inv)[0])
        self.assertEqual(inv.count("core:wood"),10)

    def test_lock_and_toll_contacts_give_one_hint_per_approach(self):
        sim=self.scene("village_street")
        plan=sim.settlement_physicalization
        uid,=plan.active_settlement_ids
        house=next(s for s in plan.skeleton_for(uid).structures if s.function=="residence")
        door=next(d for d in sim.property_security.doors_for_property(house.uid) if d.role=="entrance")
        door.locked=True
        door.owner_uid="resident"
        door.keyholder_uids=[]
        door.guest_access_until={}
        p=plan.frontage_for(house.uid)
        sim.entities.get(sim.player_id,Position).value=p
        before=len(sim.log)
        for _ in range(20):
            update_player_free(sim,.1,door.x-p.x,door.y-p.y,True)
        self.assertEqual(len(sim.log),before+1)
        self.assertIn("lock blocks the door",sim.log[-1].message)
        self.assertEqual(sim.player_pos,p)

        sim=self.scene("camp")
        toll=Row(uid="post",toll_copper=3)
        sim.settlement_physicalization.border_post_at=lambda p:toll
        before=len(sim.log)
        for _ in range(10):
            sim.clock.minute+=1
            update_player_free(sim,.1,1,0,True)
        self.assertEqual(len(sim.log),before+1)
        self.assertIn("Right-click it to pay",sim.log[-1].message)

    def test_raised_objects_share_clearance_while_floors_and_mats_stay_walkable(self):
        sim=self.scene("camp")
        p=sim.player_pos.moved(1,0)
        # A narrow base can leave the player's centre just inside its tile.
        # Check exact world-space contact from both sides, independent of the
        # previous subtest's final tile. The foot radius stays at 0.14.
        margins = {"bed":0, "campfire":.18, "workbench":0, "support_beam":.37,
                   "drying_rack":0, "stone_hearth":.05, "wood_chest":.15, "storage_basket":.18}
        for kind,inset in margins.items():
            sim.state.structures[pos_key(p.x,p.y,p.z)]=StructureInstance("core:"+kind,p.x,p.y,p.z)
            for direction in (1,-1):
                with self.subTest(kind=kind,direction=direction):
                    sim.entities.get(sim.player_id,Position).value=p.moved(-direction,0)
                    sim.state.player_fx=sim.state.player_fy=.5
                    for _ in range(6):
                        update_player_free(sim,.1,direction,0,True)
                    self.assertEqual(sim.player_pos.y,p.y)
                    contact = p.x + .5 - direction * (.5 + .14 - inset)
                    self.assertAlmostEqual(sim.player_pos.x+sim.state.player_fx,contact,places=4)
                    update_player_free(sim,.1,-direction,0,True)
                    self.assertGreater(direction*(contact-sim.player_pos.x-sim.state.player_fx),.1)
        for kind in ("wood_floor","bridge","sleeping_mat","door"):
            sim.state.structures[pos_key(p.x,p.y,p.z)]=StructureInstance("core:"+kind,p.x,p.y,p.z)
            self.assertTrue(sim.building.passable(p,True))

    def test_diagonal_wall_contact_is_silent_and_a_single_cell_lane_remains_open(self):
        sim=self.scene("camp")
        start=sim.player_pos
        def wall(x,y):
            p=start.moved(x,y)
            sim.state.structures[pos_key(p.x,p.y,p.z)]=StructureInstance("core:wood_wall",p.x,p.y,p.z)
        wall(1,0)
        wall(0,1)
        before=len(sim.log)
        for _ in range(80):
            update_player_free(sim,.1,1,1,True)
        self.assertEqual(sim.player_pos,start)
        self.assertAlmostEqual(sim.state.player_fx,.86,places=4)
        self.assertAlmostEqual(sim.state.player_fy,.86,places=4)
        self.assertEqual(len(sim.log),before)
        for _ in range(12):
            sim._move(MoveCommand(sim.player_id,1,0),TickResult())
        self.assertEqual(len(sim.log),before+1)
        sim._move(MoveCommand(sim.player_id,1,1),TickResult())
        self.assertEqual(sim.player_pos,start)
        wall(-1,0)
        sim.state.player_fx=.5
        for _ in range(4):
            update_player_free(sim,.1,0,-1,True)
        self.assertEqual(sim.player_pos,start.moved(0,-1))

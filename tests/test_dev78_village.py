"""Door traffic, plan-correct courtyards and the shared sight/theft authority."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests import test_dev53_lighting, test_interior_security, test_settlement_profession_yards
from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.sim.commands import StealMarketCommand
from worldseed.systems.ai import NPCSystem
from worldseed.systems.illumination import Q
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorFurniture
from worldseed.systems.interiors import InteriorSystem, position_clear
from worldseed.systems.market_theft import quote, attempt
from worldseed.systems.settlement_yards import _court, prepare_yards, apply_yard_delta
from worldseed.systems.state import NPCState, LivingWorldState


class VillageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def scene(self):
        root = self.enterContext(TemporaryDirectory())
        fixture = build_fixture("village_street", self.registry, Path(root))
        self.addCleanup(fixture.close)
        sim = fixture.sim
        uid, = sim.settlement_physicalization.active_settlement_ids
        market = sim.settlement_physicalization.market_points[uid]
        sim.entities.get(sim.player_id,Position).value = market
        sim.state.npcs.clear()
        sim.npcs.rebuild_spatial_index()
        return sim, sim.state.settlements[uid], market

    def test_public_trade_uses_the_hall_even_with_earlier_private_stalls(self):
        sim, town, market = self.scene()
        physical = sim.settlement_physicalization
        sites = [s for s in physical.skeleton_for(town.uid).structures
                 if s.function == "market" and not s.destroyed]
        stands = [s for s in sites if s.building_form == "street_stall"]
        self.assertTrue(stands)
        self.assertTrue(any(s.enclosed for s in sites))
        self.assertEqual(market, physical.destination_for_function(town.uid, ("market",)))
        self.assertTrue(any(physical.frontage_for(s.uid) == market for s in sites if s.enclosed))
        # The reference village has a synthetic flat survey. Supply the same
        # dry ground to storage placement without generating missing chunks.
        site = SimpleNamespace(environment_at=sim.world.environment_at,
                               tile_at=lambda p: SimpleNamespace(terrain=self.registry.terrains["core:grass"]))
        with patch.object(physical, "world", site):
            sim.property_storage.sync_active()
            sim.property_storage.sync_active()
        for stand in stands:
            bins = [c for c in sim.state.containers.values() if c.property_id == stand.uid]
            self.assertEqual(1, len(bins))
            self.assertIn((bins[0].x, bins[0].y), stand.footprint)
            self.assertFalse(bins[0].room_id or bins[0].interior_space_id)
            work = physical.destination_for(stand.uid)
            self.assertNotEqual(market, work)
            self.assertIn((work.x, work.y), stand.footprint)
            self.assertFalse(physical.cell_at(work).room_id)

    def test_lifting_without_witnesses_still_depends_on_skill_and_bulk(self):
        sim, town, market = self.scene()
        stock = town.stocks
        stock["core:wheat"] = stock["core:broken_cart_axle"] = 20
        def preview(key="core:wheat", quantity=1):
            return quote(sim,town.uid,key,quantity)
        self.assertFalse(preview().can_attempt)
        sim.state.player_hunting_stance = "stalk"
        sim.state.player_stealth_mode = True
        sim.state.player_skills["stealth"] = 0
        before = sim.state.to_dict()
        wheat = preview()
        self.assertEqual(preview(),wheat)
        self.assertEqual(wheat.detection_percent,0)
        self.assertGreater(wheat.fumble_percent,0)
        self.assertLess(preview("core:broken_cart_axle").success_percent, wheat.success_percent)
        self.assertLess(preview(quantity=8).success_percent, wheat.success_percent)
        self.assertFalse(preview(quantity=21).can_attempt)
        self.assertEqual(sim.state.to_dict(),before)
        sim.state.player_skills["stealth"] = 6
        self.assertGreater(preview().success_percent,wheat.success_percent)
        command = StealMarketCommand(sim.player_id,town.uid,"core:wheat",1)
        inv = sim.entities.get(sim.player_id,Inventory)
        count = inv.count("core:wheat")
        cash = town.wealth
        with patch("worldseed.systems.market_theft.hash_u64",return_value=99):
            self.assertIn("fumble",attempt(sim,command))
        self.assertEqual(stock["core:wheat"],20)
        self.assertEqual(inv.count("core:wheat"),count)
        self.assertFalse(sim.state.theft_records)
        with patch("worldseed.systems.market_theft.hash_u64",return_value=0):
            self.assertIn("No witness",attempt(sim,command))
        self.assertEqual(stock["core:wheat"],19)
        self.assertEqual(inv.count("core:wheat"),count+1)
        self.assertEqual(town.wealth,cash)
        self.assertFalse(next(iter(sim.state.theft_records.values())).witness_uids)
        sim.entities.get(sim.player_id,Position).value = market.moved(3,0)
        self.assertFalse(preview().can_attempt)
        attempt(sim,command)
        self.assertEqual(stock["core:wheat"],19)

    def test_a_real_watcher_can_report_the_selected_property(self):
        sim,town,market = self.scene()
        town.stocks["core:wheat"] = 10
        sim.state.player_hunting_stance = "stalk"
        sim.state.player_stealth_mode = True
        uid = "lookout"
        npc = NPCState(uid,"Guard",32,"guard",[],market.x+1,market.y,0,town.uid,"")
        sim.state.npcs[uid] = npc
        sim.npcs.rebuild_spatial_index()
        risk = quote(sim,town.uid,"core:wheat")
        self.assertEqual(risk.witnesses,(uid,))
        self.assertGreater(risk.detection_percent,0)
        self.assertEqual(risk.success_percent+risk.fumble_percent+risk.detection_percent,100)
        with patch("worldseed.systems.market_theft.hash_u64",return_value=99):
            sim._steal_market(StealMarketCommand(sim.player_id,town.uid,"core:wheat",1))
        record = next(iter(sim.state.theft_records.values()))
        self.assertEqual(record.property_id,risk.property_id)
        self.assertIn(uid,record.witness_uids)
        self.assertEqual(sim.state.watch[town.uid]["speaker"],uid)
        self.assertEqual(sim.state.player_crime_heat.get(town.uid,0),0)
        from worldseed.systems import justice
        justice.decision(sim,town.uid,"run")
        self.assertGreater(sim.state.player_crime_heat[town.uid],0)

    def test_cover_equipment_and_observer_skill_affect_live_recognition(self):
        state, npc, sight = test_dev53_lighting.LightingPerceptionTests().fixture(Q)
        sight.registry = self.registry
        state.player_hunting_stance = "stalk"
        state.player_stealth_mode = True
        state.player_skills["stealth"] = 0
        pos = WorldPos(8,0)
        self.assertTrue(sight.can_see(npc,pos,720))
        state.player_equipment["head"] = "core:leather_hood"
        self.assertFalse(sight.can_see(npc,pos,720))
        self.assertLess(sight.movement_noise(100),100)
        npc.skills["hunting"] = 9
        self.assertTrue(sight.can_see(npc,pos,720))
        fence = self.registry.settlement_pieces["core:split_rail_fence_piece"]
        sight.physicalization.piece_def_at = lambda p: fence if p.x==3 else None
        before = state.to_dict()
        status = sight.status(pos,720)
        self.assertFalse(status["seen_by"])
        self.assertGreater(status["cover"],0)
        self.assertEqual(status["seen_by"],sight.snapshot(pos,720)["seen_by"])
        self.assertEqual(state.to_dict(),before)

    def test_tall_furniture_and_sleep_obstruct_witnessing(self):
        state,plan,npc,sight,_,_ = test_interior_security.InteriorSecurityTests().fixture()
        pos = WorldPos(10,10)
        plan.furniture = [InteriorFurniture("f","core:wardrobe_piece",3430,3130,140,1300)]
        self.assertFalse(sight.witnesses(pos,600))
        self.assertEqual(sight.status(pos,600)["cover"],100)
        plan.furniture[0].solid = False
        self.assertTrue(sight.witnesses(pos,600))
        state.interior_actors[npc.uid].action = "resting"
        self.assertFalse(sight.witnesses(pos,600))

    def test_hold_only_this_speaker_in_reach_and_without_danger(self):
        sim,town,p = self.scene()
        ai = sim.npcs
        actor = NPCState("walker","Ada",29,"farmer",[],p.x,p.y+1,0,town.uid,"")
        actor.tasks = [dict(kind="move",x=p.x,y=p.y+2,_local_path=[[p.x,p.y+2]])]
        sim.state.npcs[actor.uid] = actor
        ai.rebuild_spatial_index()
        self.assertIn(actor,ai.continuous_movement_npcs(p))
        ai.speaker_uid = actor.uid
        self.assertNotIn(actor,ai.continuous_movement_npcs(p))
        with patch.object(sim,"combat_active",return_value=True):
            self.assertIn(actor,ai.continuous_movement_npcs(p))
        sim.entities.get(sim.player_id,Position).value = p.moved(4,4)
        self.assertFalse(ai.speaking(actor))
        plan = InteriorPlan("space","home","door",p.x,p.y,0,12000,9000)
        sim.state.interiors[plan.uid] = plan
        sim.interiors._put_actor("player",InteriorActor(plan.uid,3000,3000))
        interior = InteriorActor(plan.uid,3200,4000,action="leaving",waypoints=[[6700,4000]])
        sim.interiors._put_actor(actor.uid,interior)
        sim.interiors.tick_update(720)
        self.assertEqual((interior.x,interior.y),(3200,4000))
        ai.speaker_uid = ""
        self.assertFalse(ai.speaking(actor))

    def test_silent_contacts_and_empty_exit_route_replans_around_furniture(self):
        state = LivingWorldState()
        plan = InteriorPlan("space","home","door",0,0,0,12000,9500,entry_x=8500,entry_y=4000)
        plan.furniture = [InteriorFurniture("table","core:table_piece",4000,3300,1600,1500)]
        state.interiors[plan.uid] = plan
        state.interior_actors["player"] = InteriorActor(plan.uid,3819,4000)
        indoors = InteriorSystem(SimpleNamespace(state=state))
        for _ in range(4):
            self.assertEqual(indoors.move_player(1,0),"")
        self.assertEqual(state.interior_actors["player"].x,3819)
        actor = InteriorActor(plan.uid,2500,4000,action="leaving")
        npc = NPCState("n","Ada",29,"farmer",[],0,0,0,"t","")
        for minute in range(10):
            indoors._workplace_tick(npc,actor,plan,minute)
            self.assertTrue(position_clear(plan,actor.x,actor.y))
            if abs(actor.x-plan.entry_x)+abs(actor.y-plan.entry_y) <= 350:
                break
        self.assertLessEqual(abs(actor.x-plan.entry_x)+abs(actor.y-plan.entry_y),350)

    def test_doorway_yields_without_moving_people_or_unbinding_jobs(self):
        state = LivingWorldState()
        place = WorldPos(4,4)
        npc = NPCState("n","Ada",29,"farmer",[],4,4,0,"t","")
        state.npcs[npc.uid] = npc
        ai = NPCSystem(state,b"door",None,SimpleNamespace(is_passable=lambda p:True))
        ai.settlement_physicalization = SimpleNamespace(cell_at=lambda p:None)
        npc.tasks = [dict(kind="wait",reservation_uid="r")]
        ai.yield_doorway(place,300)
        self.assertEqual(len(npc.tasks),1)
        npc.tasks = [dict(kind="wait")]
        ai.yield_doorway(place,301)
        self.assertTrue(npc.tasks[0]["clear_frontage"])
        self.assertEqual((npc.x,npc.y),(4,4))
        self.assertEqual(npc.tasks[1],dict(kind="wait"))

    def test_workyards_replay_without_touching_the_base_or_blocking_access(self):
        fixture = test_settlement_profession_yards.ProfessionYardTests()
        fixture.registry = self.registry
        # Only the pinned v12 layout uses the activation-time courtyard repair.
        world, _, base = fixture.skeleton("agrarian","settlement:yard:agrarian",version=12)
        original = base.to_dict()
        result = {}
        cache = world.delta_source
        cache.load_physical_plan_delta = result.get
        cache.store_physical_plan_delta = lambda key,kind,rev,payload: result.update(
            {key:dict(plan_kind=kind,revision=rev,payload=payload)})
        updated = prepare_yards(base,world,LivingWorldState())
        self.assertNotEqual(updated.fingerprint,base.fingerprint)
        self.assertEqual(base.to_dict(),original)
        world.environment_at = lambda p:self.fail("no planning while reading a prepared courtyard")
        self.assertEqual(updated.to_dict(),apply_yard_delta(base,cache).to_dict())
        self.assertEqual(updated.fingerprint,prepare_yards(base,world,None).fingerprint)
        self.assertIs(updated,prepare_yards(updated,world,None))
        roads = {p for road in base.roads for p in road.polyline}
        rails = {(p.x,p.y) for p in updated.pieces if p.role == "yard_fence"}
        gates = [(p.x,p.y) for p in updated.pieces if p.role == "yard_gate"]
        self.assertTrue(gates)
        self.assertFalse((rails|set(gates))&roads)
        for x,y in gates:
            self.assertIn((x+1,y),rails)
            self.assertIn((x-1,y),rails)
            self.assertNotIn((x,y-1),rails)
            self.assertNotIn((x,y+1),rails)
        self.assertEqual({p.uid for p in updated.pieces},{uid for b in updated.structures for uid in b.piece_ids})
        barn = next(b for b in base.structures if b.function=="barn")
        self.assertFalse(_court(barn,set(barn.footprint),set(),set(),lambda *_:True))

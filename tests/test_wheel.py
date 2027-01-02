"""Wheel contacts, physical work, real XP and the carrying bat save boundary."""
from types import SimpleNamespace as Box
from unittest import TestCase, mock

from tests import test_phase4_professions as trades
from tests.test_dev85_party import training_ground
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import UseInteriorFurnitureCommand as Use
from worldseed.systems import pottery as clay, potters
from worldseed.systems.interior_state import InteriorActor, InteriorFurniture, InteriorPlan
from worldseed.systems.state import LivingWorldState, SettlementState


def workshop(sim):
    plan = InteriorPlan("interior:test","test","door",10,9,0,11000,11000,function="pottery")
    plan.furniture.extend((InteriorFurniture("wheel",clay.WHEEL,1500,2500,1000,1000),
                           InteriorFurniture("kiln",clay.KILN,3900,2500,1000,1000)))
    sim.state.interiors[plan.uid] = plan
    sim.state.interior_actors["player"] = InteriorActor(plan.uid,3200,3000)
    inv = sim.entities.get(sim.player_id, Inventory)
    inv.add(clay.CLAY,4)
    return inv


def trace(sim, iid, dry=False):
    work = clay.Throw(sim,iid)
    pattern = work.pattern
    for b,r in enumerate(work.target):
        work.touch(b,r,pattern.speed,pattern.angle,0 if dry else 55)
    return work


class PotteryTests(TestCase):
    def test_expertise_in_normal_craft_preview_and_output(self):
        sim,*_ = training_ground(self)
        sim.state.player_knowledge.append("tech:smelting")
        sim.state.player_crafting_discovery_enabled = False
        bag = Inventory({"core:iron_bloom":4,"core:wood":4,"core:hide":4})
        sword = "core:iron_sword"
        start = sim.crafting.preview(sword,bag)["outputs"][0]["quality"]
        for i in range(4):
            preview = sim.crafting.preview(sword,bag)["outputs"][0]
            self.assertEqual(preview["quality"],start+3*(i==3))
            ok,reason,_ = sim.crafting.craft(sword,bag,{"core:forge"})
            self.assertTrue(ok,reason)
            piece = list(sim.state.artifacts.values())[-1]
            self.assertEqual(piece.quality,preview["quality"])
        self.assertEqual(sim.state.craft_expertise,{sword:4})

    def test_render_and_drag_all_patterns_without_spending(self):
        try:
            import pygame as pg
        except ImportError:
            self.skipTest("Requires pygame")
        from worldseed.ui.pottery import Bench, AXIS, SIZE
        pg.font.init()
        sim,*_ = training_ground(self)
        workshop(sim)
        before = sim.state.to_dict()
        ctx, t = Box(sim=sim,registry=sim.registry,player_id=sim.player_id),Box(pg=pg)
        bench = Bench(ctx,t)
        for iid in clay.PATTERNS:
            bench.begin(iid)
            self.assertEqual(bench.draw().get_size(),SIZE)
            self.assertNotIn("commit",bench.buttons)
            bench.controls = bench.ideals
            bench.grip = "clay"
            for i,r in enumerate(bench.work.target):
                bench.contact((AXIS+r,round(bench.top+i*bench.pattern.height/24)))
            bench.draw()
            self.assertIn("commit",bench.buttons)
            self.assertGreater(bench.work.fit,72)
        self.assertEqual(sim.state.to_dict(),before)

    def test_profiles_precision_and_training(self):
        sim,*_ = training_ground(self)
        before = sim.state.to_dict()
        self.assertEqual(len({tuple(p.profile()) for p in clay.PATTERNS.values()}),10)
        for iid,pattern in clay.PATTERNS.items():
            a = trace(sim,iid)
            b = trace(sim,iid)
            self.assertEqual(a.widths,b.widths)
            self.assertGreater(a.quality,trace(sim,iid,True).quality)
            self.assertGreater(a.fit,72)
            proc = sim.registry.settlement_processes[iid.replace("wheel_","fire_")]
            self.assertEqual(proc.outputs,{iid:1})
            self.assertEqual(proc.inputs,{clay.CLAY:pattern.clay})
        self.assertEqual(before,sim.state.to_dict())
        sim.state.player_skills.update(pottery=10,crafting=10)
        sim.state.player_attributes["dexterity"] = 10
        fine = trace(sim,iid)
        self.assertGreater(fine.quality,a.quality)
        self.assertLess(clay.crack_risk(fine.quality,4),clay.crack_risk(a.quality,0))
        rough = clay.Throw(sim,iid)
        for i in range(250):
            rough.touch(i%25,100,100,1,0)
        self.assertGreater(rough.digs,0)
        for index,(threshold,_,_) in enumerate(clay.TIERS):
            if index:
                clay.record(sim.state,iid,threshold-clay.TIERS[index-1][0])
            self.assertEqual(clay.rank(sim.state,iid),index)
        self.assertEqual(clay.rank(sim.state,next(iter(clay.PATTERNS))),0)
        self.assertGreaterEqual(trace(sim,iid).quality,fine.quality)

    def test_lift_fire_and_break_exactly_once(self):
        sim,*_ = training_ground(self)
        inv = workshop(sim)
        iid = "core:wheel_grain_urn"
        work = trace(sim,iid)
        lift = Use(1,"wheel","throw",iid,tuple(work.contacts))
        t = sim.clock.minute
        sim.execute(Use(1,"kiln","throw",iid,lift.contacts))
        sim.execute(Use(1,"wheel","throw",iid,((999,50,50,50,50),)))
        self.assertEqual(sim.clock.minute,t)
        self.assertEqual(inv.count(clay.CLAY),4)
        reply = sim.execute(lift).chat_reply
        self.assertIn("Unfired",reply)
        sim.execute(lift)
        self.assertEqual(sim.clock.minute,t+15)
        self.assertEqual(inv.count(clay.CLAY),1)
        self.assertEqual(sim.state.unfired_vessel,{"id":iid,"quality":work.quality,"profile":work.widths})
        self.assertEqual(sim.state.craft_expertise[iid],1)
        self.assertGreater(sim.state.player_skill_xp["pottery"],0)
        fire = Use(1,"kiln","fire")
        with mock.patch.object(clay,"crack_risk",return_value=0):
            sim.execute(fire)
        sim.execute(fire)
        self.assertEqual(inv.count(iid),1)
        self.assertEqual(sim.clock.minute,t+50)
        result = next(a for a in sim.state.artifacts.values() if a.base_item==iid)
        self.assertEqual(result.quality,work.quality)
        self.assertGreater(sim.state.player_skill_xp["kiln_firing"],0)
        inv.add(clay.CLAY,2)
        sim.execute(lift)
        with mock.patch.object(clay,"crack_risk",return_value=100):
            sim.execute(fire)
        self.assertEqual(inv.count(iid),1)
        self.assertEqual(inv.count("core:ceramic_shards"),1)
        self.assertEqual(sim.state.unfired_vessel,{})

    def test_bat_saves_and_legacy_defaults(self):
        sim,_,_,db = training_ground(self)
        state = sim.state
        old = state.to_dict()
        old.pop("craft_expertise")
        old.pop("unfired_vessel")
        self.assertEqual(LivingWorldState.from_dict(old).unfired_vessel,{})
        iid = next(iter(clay.PATTERNS))
        clay.record(state,iid,75)
        state.unfired_vessel = {"id":iid,"quality":75,"profile":clay.PATTERNS[iid].profile()}
        raw = state.to_dict()
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.unfired_vessel,state.unfired_vessel)
        self.assertEqual(restored.craft_expertise,{iid:36})
        db.save_state(turn=0,tile_deltas={},player_id=1,position=sim.player_pos,inventory={},sim_state=raw)
        self.assertFalse(db.verify())
        raw["unfired_vessel"]["quality"]=101
        self.assertIn("invalid craft expertise or unfired vessel",validate_sim_state(raw))
        with self.assertRaises(ValueError):
            LivingWorldState.from_dict(raw)

    def test_real_potter_consumes_clay_and_reserves_station(self):
        trades.Phase4ProfessionTests.setUpClass()
        rows = trades.Phase4ProfessionTests().make("potter","core:fire_salt_dish",piece_id=clay.WHEEL)
        state,town,npc,_,_,_,_,_,jobs,storage = rows
        storage.items = {}
        npc.inventory = {clay.CLAY:1}
        jobs.ensure_profile(npc)
        tasks = jobs.plan_work(npc,town,10)
        task = next(t for t in tasks if t.get("on_complete")=="profession_process")
        self.assertFalse(jobs.complete_process(npc,town,task,13))
        booking = state.activity_reservations[task["reservation_uid"]]
        booking.status = "completed"
        booking.completed_minute = 85
        self.assertTrue(jobs.complete_activity(npc,town,task,85))
        self.assertEqual(npc.inventory,{"core:wheel_salt_dish":1})
        self.assertFalse(jobs.complete_process(npc,town,task,86))

    def test_audible_advice_and_staffing(self):
        sim,npc,*_ = training_ground(self)
        town = SettlementState("town","Hill",0,0,10,10,340,"","","")
        npc.occupation = "unemployed"
        site = Box(uid="pottery",function="pottery",destroyed=False)
        potters.staff(town,Box(structures=[site]),[npc],sim.seed)
        self.assertEqual((npc.occupation,npc.workplace_id),("potter","pottery"))
        self.assertGreaterEqual(npc.skills["pottery"],5)
        self.assertFalse(potters.demonstration(sim,[Box(npc=npc,distance=8)],1))
        self.assertTrue(potters.demonstration(sim,[Box(npc=npc,distance=2)],1))
        self.assertIn(sim.heard_speech[-1].text,potters.CALLS)
        self.assertGreater(sim.state.player_skill_xp["pottery"],0)

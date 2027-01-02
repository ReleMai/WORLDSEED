"""Wheel contacts, physical work, real XP and the carrying bat save boundary."""
from types import SimpleNamespace as Box
from unittest import TestCase, mock

from tests import test_phase4_professions as trades
from tests.test_dev85_party import training_ground
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import UseInteriorFurnitureCommand as Use
from worldseed.systems import pottery as clay, potters, kilns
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
    def test_player_built_wheel_uses_exact_location_and_cannot_fire(self):
        from worldseed.systems.state import StructureInstance, pos_key
        sim,*_ = training_ground(self)
        pos = sim.player_pos
        inv = sim.entities.get(sim.player_id,Inventory)
        inv.add(clay.CLAY,2)
        key = pos_key(pos.x,pos.y,pos.z)
        sim.state.structures[key] = StructureInstance("core:pottery_wheel",pos.x,pos.y,pos.z)
        uid = next(clay.stations(sim,clay.WHEEL))
        lift = Use(sim.player_id,uid,"throw",clay.POT,tuple(trace(sim,clay.POT).contacts))
        station = sim.state.structures.pop(key)
        sim.execute(lift)
        self.assertEqual(inv.count(clay.CLAY),2)
        sim.state.structures[key] = station
        sim.execute(lift)
        sim.execute(Use(sim.player_id,uid,"fire"))
        self.assertEqual(inv.count(clay.CLAY),0)
        self.assertEqual(inv.count(clay.POT),0)
        self.assertEqual(sim.state.unfired_vessel["id"],clay.POT)

    def test_no_timed_pots_even_from_an_old_save(self):
        from worldseed.sim.commands import CraftCommand, WorkQueueCommand
        from worldseed.systems import craft_projects
        sim,*_ = training_ground(self)
        inv = workshop(sim)
        sim.state.player_crafting_discovery_enabled = True
        sim.state.player_discovered_recipes = list(clay.POT_RECIPES)
        self.assertEqual([r.id for r in sim.crafting.discovered_recipes(inv)],["core:throw_clay_pot"])
        before = sim.clock.minute
        for rid in clay.POT_RECIPES:
            self.assertFalse(sim.crafting.craft(rid,inv,{"core:campfire","core:pottery_wheel"})[0])
            sim.execute(CraftCommand(1,rid))
            sim.execute(WorkQueueCommand(1,"add","craft",rid))
        self.assertEqual(sim.clock.minute,before)
        self.assertFalse(sim.state.player_work_queue)
        self.assertFalse(sim.state.player_unfinished_crafts)
        self.assertEqual(inv.count(clay.CLAY),4)
        self.assertEqual(inv.count(clay.POT),0)
        ok,_,_ = craft_projects.reserve(sim.crafting,clay.POT,inv,{clay.CLAY:4},120,before,batches=2)
        self.assertTrue(ok)
        sim.execute(CraftCommand(1,clay.POT))
        self.assertEqual(sim.clock.minute,before)
        lift = Use(1,"wheel","throw",clay.POT,tuple(trace(sim,clay.POT).contacts))
        sim.execute(lift)
        self.assertEqual(inv.projects[clay.POT]["inputs"],{clay.CLAY:2})
        self.assertEqual(inv.count(clay.POT),0)
        with mock.patch.object(clay,"crack_risk",return_value=0):
            sim.execute(Use(1,"kiln","fire"))
        sim.execute(lift)
        self.assertFalse(inv.projects)
        self.assertEqual(inv.count(clay.POT),0)
        sim._advance_time(kilns.CYCLE)
        sim.execute(Use(1,"kiln","collect","0"))
        self.assertEqual(inv.count(clay.POT),1)
        self.assertEqual(inv.count(clay.CLAY),0)

    def test_old_hearth_recipe_needs_actual_available_wheel_not_kiln_alias(self):
        from worldseed import app
        sim,*_ = training_ground(self)
        inv = workshop(sim)
        sim.state.player_crafting_discovery_enabled = True
        sim.state.player_discovered_recipes = [clay.POT]
        recipes = sim.crafting.discovered_recipes(inv)
        self.assertEqual([r.id for r in recipes],[clay.POT])
        self.assertEqual(recipes[0].station,"core:pottery_wheel")
        before = sim.state.to_dict()
        def quote():
            return app._recipe_ui_data(sim.registry,sim,inv,recipes)["recipes"][clay.POT]
        self.assertTrue(quote()["ready"])
        self.assertEqual(quote()["batch_limit"],1)
        self.assertEqual(quote()["outputs"][0]["name"],"Unfired Clay Pot")
        with mock.patch.object(sim.interiors,"furniture_use_status",return_value="busy"):
            self.assertFalse(quote()["ready"])
            self.assertEqual(clay.operate(sim,Use(1,"wheel","throw",clay.POT,
                                                   tuple(trace(sim,clay.POT).contacts)))[1],0)
        self.assertEqual(sim.state.to_dict(),before)
        sim.interiors.current_plan().furniture.pop(0)
        self.assertFalse(quote()["ready"])

    def test_context_recipe_and_pack_route_through_live_pointer_controls(self):
        try:
            import pygame as pg
        except ImportError:
            self.skipTest("Requires pygame")
        from worldseed import app
        from worldseed.ui import pottery, unfinished
        pg.font.init()
        sim,*_ = training_ground(self)
        inv = workshop(sim)
        sim.state.player_crafting_discovery_enabled = True
        sim.state.player_discovered_recipes = ["core:throw_clay_pot"]
        ctx = Box(sim=sim,registry=sim.registry,player_id=sim.player_id,entities=sim.entities)
        term = Box(pg=pg,screen=pg.Surface(tuple(n+12 for n in pottery.SIZE)),size=lambda:(120,40))
        def select_wheel(title_term,title,rows,**kw):
            self.assertEqual(rows[0], ("use", "Use " + sim.registry.settlement_pieces[clay.WHEEL].name.lower()))
            self.assertEqual([key for key,_ in rows if key in ("use", "throw", "other_recipes")], ["use"])
            return "use"
        esc = pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE)
        with mock.patch.object(app,"_select",side_effect=select_wheel), mock.patch.object(pg.display,"flip"), \
                mock.patch.object(pg.event,"get",side_effect=[[esc]]) as events:
            app._interior_context_menu(ctx,term,1800,2500,"furniture","wheel")
            events.assert_called_once()
        self.assertFalse(sim.state.unfired_vessel)
        self.assertEqual(inv.count(clay.CLAY),4)

        def click(x,y,kind=pg.MOUSEBUTTONDOWN):
            return pg.event.Event(kind,button=1,pos=(x+6,y+6))
        drag = [click(pottery.AXIS+90,pottery.BASE-216),click(pottery.AXIS+77,pottery.BASE,pg.MOUSEBUTTONUP)]
        for tab,action in (("recipes","UI_ACTION:craft"),("workshops","UI_ACTION:workshop_craft")):
            keys = iter([action,"ESC"])
            term.read_key=lambda:next(keys)
            term.present_feature_menu=lambda *a,**kw:None
            with mock.patch.object(pg.display,"flip"), mock.patch.object(pg.event,"get",side_effect=[drag,[click(750,540)]]):
                app._crafting_menu_graphical(ctx,term,tab,"core:pottery_wheel")
            self.assertEqual(sim.state.unfired_vessel["id"],clay.POT)
            slots = app._inventory_ui_data(sim.registry,inv,sim)["items"]
            self.assertEqual(slots[unfinished.BAT]["name"],"Unfired Clay Pot")
            self.assertEqual(inv.count(clay.POT),int(tab=="workshops"))
            with mock.patch.object(pg.display,"flip"), mock.patch.object(pg.event,"get",side_effect=[[click(740,517)]]), \
                    mock.patch.object(clay,"crack_risk",return_value=0):
                unfinished.resume(sim,unfinished.BAT,ctx,term)
            self.assertNotIn(unfinished.BAT,app._inventory_ui_data(sim.registry,inv,sim)["items"])
            self.assertEqual(inv.count(clay.POT),int(tab=="workshops"))
            sim._advance_time(kilns.CYCLE)
            with mock.patch.object(pg.display,"flip"), mock.patch.object(pg.event,"get",side_effect=[[click(175,214)]]):
                pottery.play_nearby(ctx,term,"fire")
        self.assertEqual(inv.count(clay.POT),2)
        self.assertEqual(inv.count(clay.CLAY),0)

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
            bench.speed_milli = bench.targets[0]*1000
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
        self.assertEqual(len({tuple(p.profile()) for p in clay.PATTERNS.values()}),11)
        for iid,pattern in clay.PATTERNS.items():
            a = trace(sim,iid)
            b = trace(sim,iid)
            self.assertEqual(a.widths,b.widths)
            self.assertGreater(a.quality,trace(sim,iid,True).quality)
            self.assertGreater(a.fit,72)
            proc = sim.registry.settlement_processes["core:pottery_work" if iid == clay.POT
                                                    else iid.replace("wheel_","fire_")]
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
        self.assertEqual(sim.clock.minute,t+15+kilns.LOAD)
        self.assertEqual(inv.count(iid),0)
        collect = Use(1,"kiln","collect","0")
        sim._advance_time(kilns.CYCLE-kilns.LOAD-1)
        sim.execute(collect)
        self.assertEqual(inv.count(iid),0)
        sim._advance_time(1)
        sim.execute(collect)
        sim.execute(collect)
        self.assertEqual(inv.count(iid),1)
        self.assertEqual(sim.clock.minute,t+15+kilns.CYCLE+kilns.COLLECT)
        result = next(a for a in sim.state.artifacts.values() if a.base_item==iid)
        self.assertEqual(result.quality,work.quality)
        self.assertGreater(sim.state.player_skill_xp["kiln_firing"],0)
        inv.add(clay.CLAY,2)
        sim.execute(lift)
        with mock.patch.object(clay,"crack_risk",return_value=100):
            sim.execute(fire)
        self.assertEqual(inv.count("core:ceramic_shards"),0)
        sim._advance_time(kilns.CYCLE)
        self.assertEqual(kilns.slots(sim,"kiln")[0]["stage"],"Cracked")
        sim.execute(collect)
        sim.execute(collect)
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

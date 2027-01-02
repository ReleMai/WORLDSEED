"""Walk a real workshop commission through the public command boundary."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from tests.test_dev90_workshop import street
from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import CraftCommand, SmithCommand
from worldseed.systems import smithing as shop, smith_heat as heat, workshop_start
from worldseed.systems.smith_shop import SMELTER, MOLD, FURNACE, ANVIL, TROUGH, TONGS, HAMMER, ARMOR_HAMMER


class SmithyTests(TestCase):
    def setUp(self):
        sim,self.db=prepared_engine(self)
        sim.state.player_origin="workshop"
        sim.state.player_crafting_discovery_enabled=True
        sim.entities.get(sim.player_id,Inventory).items.clear()
        street(sim)
        workshop_start.begin(sim,profession="Blacksmith")
        self.sim=sim
        self.ids={f.piece_id:f.uid for f in sim.interiors.current_plan().furniture}

    @property
    def inv(self):
        return self.sim.entities.get(self.sim.player_id,Inventory)

    @property
    def work(self):
        return self.sim.state.smith_work

    def act(self,fixture,action,item="",data=()):
        cmd=SmithCommand(self.sim.player_id,self.ids[fixture],action,item,data)
        result=self.sim.execute(cmd)
        self.assertTrue(shop.valid(self.sim.state.to_dict()),(action,result.chat_reply,self.work))
        return result.chat_reply

    def load(self):
        self.assertTrue(self.sim.registry.items[TONGS].two_handed)
        self.act(SMELTER,"smelt",data=(2,0,0,0,0,2)+(1,)*80)
        self.assertEqual(self.work["stage"],"crucible")
        self.assertEqual(self.sim.state.player_held_tool,TONGS)
        self.assertEqual(self.inv.count("core:iron_ore"),0)

    def fill_mold(self):
        for _ in range(80):
            if self.work.get("stage")!="crucible":
                break
            self.act(MOLD,"pour",data=(480,100))
        self.assertEqual(self.work.get("stage"),"mold",self.work)

    def cast(self):
        self.fill_mold()
        self.assertIn("set",self.act(MOLD,"collect"))
        self.act(MOLD,"wait")
        self.act(MOLD,"collect")
        self.assertEqual(self.inv.count("core:iron_bloom"),1)

    def fire(self):
        self.act(FURNACE,"heat","core:iron_bloom")
        self.assertIn("more time",self.act(FURNACE,"lift"))
        self.act(FURNACE,"wait")
        self.act(FURNACE,"lift")
        self.assertEqual(self.work["stage"],"carry")
        self.assertGreater(min(heat.heat(self.work,self.sim.clock.minute)),90)

    def start(self,rid="core:iron_helmet"):
        self.act(ANVIL,"place")
        msg=self.act(ANVIL,"pattern",rid)
        self.assertEqual(self.work["rid"],rid,msg)

    def test_crucible_through_save_and_reheat_final_quench(self):
        self.load()
        snap=self.sim.state.to_dict()
        self.assertEqual(validate_sim_state(snap,player_inventory=self.inv.items),[])
        for key,bad in (("shape",[0]),("heat",[105]*16),("stage","other"),("damage",100),("uid","ghost")):
            copy=deepcopy(snap)
            copy["smith_work"][key]=bad
            self.assertTrue(validate_sim_state(copy))
        self.sim,self.db=reload_engine(self,self.sim,self.db)
        self.assertEqual(self.work,snap["smith_work"])
        self.assertIn("both hands",self.sim.execute(CraftCommand(1,"core:stone_axe")).chat_reply.lower())
        self.assertIn("crucible",self.act(ANVIL,"place"))
        self.cast()
        self.fire()
        self.start()
        self.assertEqual(self.inv.count("core:hide"),0)
        self.act(ANVIL,"strike",ARMOR_HAMMER,(0,320))
        self.assertGreater(self.work["shape"][0],0)
        self.assertLess(self.work["heat"][0],self.work["heat"][5])
        self.act(ANVIL,"lift")
        self.assertIn("Shape",self.act(TROUGH,"finish"))
        self.act(TROUGH,"dip")
        self.assertTrue(self.work["dipped"])
        self.fire()
        self.act(ANVIL,"place")
        for i in range(1,16):
            self.act(ANVIL,"strike",ARMOR_HAMMER,(i,320))
        self.assertTrue(heat.formed(self.work))
        self.act(ANVIL,"lift")
        self.act(TROUGH,"finish")
        self.assertFalse(self.work)
        self.act(TROUGH,"finish")
        self.assertEqual(self.inv.count("core:iron_helmet"),1)
        self.assertEqual(self.inv.count("core:iron_bloom"),0)
        self.assertEqual(self.inv.count("core:coal"),2)

    def test_cold_blows_destroy_the_actual_stock(self):
        self.load()
        self.cast()
        self.fire()
        self.start("core:craft_smith_tongs")
        self.act(ANVIL,"lift")
        self.act(TROUGH,"dip")
        self.act(ANVIL,"place")
        self.act(ANVIL,"strike",HAMMER,(2,550))
        self.assertGreater(self.work["damage"],0)
        self.assertEqual(self.work["shape"][2],0)
        self.assertIn("fractured",self.act(ANVIL,"strike",HAMMER,(4,550)))
        self.assertFalse(self.work)
        self.assertEqual(self.inv.count("core:metal_scraps"),16)
        self.assertEqual(self.inv.count(TONGS),1)
        self.inv.add("core:iron_ore",1)
        self.act(SMELTER,"smelt",data=(1,0,0,0,0,2,0,16)+(1,)*80)
        self.assertEqual(self.inv.count("core:metal_scraps"),0)
        self.assertEqual(self.work["count"],1)
        self.assertNotIn("core:metal_scraps",self.sim.state.meal_grades.get("player",{}))

    def test_access_inputs_and_shortcuts(self):
        inv=self.inv
        for rid in ("core:iron_bloom","core:steel_billet","core:iron_sword","core:iron_helmet"):
            self.assertTrue(shop.manual(self.sim.state,self.sim.registry.recipes[rid]))
            before=dict(inv.items),self.sim.clock.minute
            self.sim.execute(CraftCommand(1,rid))
            self.assertEqual((inv.items,self.sim.clock.minute),before)
        inv.remove(TONGS,1)
        self.assertIn("tongs",self.act(SMELTER,"smelt",data=(2,0,0,0,0,2)+(1,)*80))
        self.assertEqual(inv.count("core:iron_ore"),2)
        self.assertFalse(self.sim.execute(SmithCommand(1,"fake","heat","core:iron_bloom")).work_completed)
        self.assertFalse(self.work)

    def test_strike_kernel_and_local_heating(self):
        for h in (0,44,45,99):
            for progress in (0,72,99):
                for fine in (False,True):
                    args=h,progress,87,fine,not fine,3
                    self.assertEqual(heat.strike(*args),heat.strike_reference(*args))

    def test_workstations_read_only_catalog_and_pointer_strokes(self):
        import pygame as pg
        from worldseed.ui import smithing as ui
        pg.font.init()
        ctx=SimpleNamespace(sim=self.sim,player_id=self.sim.player_id,registry=self.sim.registry)
        t=SimpleNamespace(pg=pg)
        before=self.sim.state.to_dict()
        for fixture in (FURNACE,ANVIL,MOLD,TROUGH):
            b=ui.Forge(ctx,t,self.ids[fixture])
            b.draw()
        self.assertEqual(self.sim.state.to_dict(),before)
        self.load()
        b=ui.Forge(ctx,t,self.ids[MOLD])
        b.press("pour")
        b.advance(950)
        self.assertEqual(self.work["casting"]["fill"],0)
        b.point=(114,99)
        b.advance(700)
        self.assertGreater(self.work["casting"]["fill"],0)
        b.draw()
        b.advance(4500)
        self.assertEqual(self.work["stage"],"mold")
        b.draw()
        b.release()
        b.press("wait")
        b.press("collect")
        self.fire()
        b=ui.Forge(ctx,t,self.ids[ANVIL])
        b.draw()
        b.press("place")
        before=self.sim.state.to_dict()
        indices,sheet=ui.art.dies(pg)
        self.assertEqual(set(indices),set(b.patterns))
        images={pg.image.tobytes(sheet.subsurface(i%6*112,(2*(i//6)+hot)*44,112,44),"RGBA")
                for i in indices.values() for hot in range(2)}
        self.assertEqual(len(images),2*len(indices))
        for p in b.patterns.values():
            b.press(("tab",p.tab))
            b.press(("choose",p.rid))
            b.draw()
            ui.art.model(pg,b.canvas,ui.BAR,p.rid,[82]*16,list(range(28,92,4)),True)
        self.assertEqual(self.sim.state.to_dict(),before)
        b.press(("tab","Weapons"))
        b.press(("choose","core:iron_sword"))
        b.press("pattern")
        b.draw()
        self.assertIn(("strike",7),b.buttons)
        b.press(("strike",7))
        b.advance(heat.timing("core:iron_sword",7,False))
        b.draw()
        b.release()
        self.assertEqual(self.work["shape"][7],100)

    def test_park_crucible_for_fuel_and_resume_with_tongs(self):
        self.load()
        self.inv.remove("core:coal",4)
        self.assertIn("coal",self.act(FURNACE,"heat"))
        self.act(FURNACE,"rest")
        self.assertFalse(self.sim.state.player_held_tool)
        self.inv.add("core:coal",1)
        self.act(FURNACE,"heat")
        self.assertEqual(self.sim.state.player_held_tool,TONGS)
        self.cast()

    def test_tip_needs_a_lighter_stroke_than_the_guard(self):
        timing=[heat.timing("core:iron_sword",i,False) for i in range(16)]
        self.assertGreater(max(timing)-timing[-1],190)

    def test_bronze_sword_uses_real_tin_copper_and_fittings_once(self):
        self.inv.add("core:copper_ore",2)
        self.inv.add("core:tin_ore",1)
        self.act(SMELTER,"smelt",data=(0,0,2,0,1,1)+(1,)*80)
        self.assertEqual(self.work["material"],"core:bronze")
        self.fill_mold()
        self.act(MOLD,"wait")
        self.act(MOLD,"collect")
        stock="core:bronze_ingot"
        self.assertEqual(self.inv.count(stock),1)
        self.act(FURNACE,"heat",stock)
        self.act(FURNACE,"wait")
        self.act(FURNACE,"lift")
        self.start("core:iron_sword")
        for i in range(16):
            self.act(ANVIL,"strike",HAMMER,(i,heat.timing(self.work["rid"],i,False)))
        self.act(ANVIL,"lift")
        self.fire()
        self.act(TROUGH,"finish")
        self.assertEqual(self.inv.count("core:iron_sword"),1)
        self.assertEqual(self.sim.artifacts.best_owned("core:iron_sword").material,"core:bronze")
        for iid in (stock,"core:copper_ore","core:tin_ore","core:wood","core:hide"):
            self.assertEqual(self.inv.count(iid),0)

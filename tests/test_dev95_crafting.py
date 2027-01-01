"""Regular work through the engine, pack, retained book and database."""
from __future__ import annotations

import os
import unittest
from copy import deepcopy
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tests.test_homestead_access import reload_engine
from worldseed.app import _recipe_ui_data, _inventory_ui_data
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import (CraftCommand, ComponentCraftCommand,
                                    SalvageAllCommand, WorkQueueCommand)
from worldseed.systems import craft_projects, recovery_work
from worldseed.systems.crafting import batch_recipe
from worldseed.systems.pack_load import player_load
from worldseed.systems.state import BookState, LivingWorldState
from worldseed.ui import skill_journal, skill_pages, unfinished
from worldseed.ui.pygame_terminal import PygameTerminal

RING = "core:bone_ring"
HINGE = "core:bent_door_hinge"
FIBER = "core:reclaim_plant_fiber"
CORD = "core:plant_cordage"


class WorkTests(unittest.TestCase):
    def setUp(self):
        self.sim, self.db = prepared_engine(self)
        self.sim._ensure_nearby_world = lambda *a,**kw: None
        self.inv = self.sim.entities.get(1, Inventory)
        self.inv.add("core:stone_knife", 1)
        self.sim.state.player_readied_weapon = "core:stone_knife"
        self.inv.add("core:bone", 1)

    def test_reserve_advance_only_elapsed_save_restore_and_finish_once(self):
        sim, inv = self.sim, self.inv
        start = sim.clock.minute
        xp = sim.state.player_experience
        original = player_load(sim.state, sim.registry, inv)
        def interrupt(cmd, total, advance):
            self.assertIn(RING, inv.projects)
            self.assertEqual(inv.count("core:bone"), 0)
            self.assertEqual(inv.count(RING), 0)
            advance(1)
            self.assertEqual(sim.state.player_experience, xp)
            self.assertEqual(player_load(sim.state, sim.registry, inv), original)
        sim._action_progress_callback = interrupt
        self.assertFalse(sim.execute(CraftCommand(1,RING)).work_completed)
        self.assertEqual(sim.clock.minute, start + 1)
        job = inv.projects[RING]
        self.assertEqual(job["spent"], 1)
        self.assertFalse(sim.crafting.finish_project(RING,inv,sim.clock.minute)[0])
        sim, _ = reload_engine(self, sim, self.db)
        sim._ensure_nearby_world = lambda *a,**kw: None
        inv = sim.entities.get(1, Inventory)
        self.assertEqual(inv.projects[RING], job)
        before = sim.state.to_dict()
        rows = _inventory_ui_data(sim.registry,inv,sim)
        meta = rows["items"][craft_projects.owner(RING)]
        self.assertEqual(meta["project"], RING)
        self.assertEqual(meta["iid"], RING)
        data = _recipe_ui_data(sim.registry,sim,inv,[sim.registry.recipes[RING]])["recipes"][RING]
        self.assertTrue(data["ready"])
        self.assertEqual(data["minutes"], job["total"] - 1)
        self.assertEqual(data["consumed"], {})
        self.assertEqual(sim.state.to_dict(), before)
        inv.remove("core:stone_knife", 1)
        self.assertFalse(sim.execute(CraftCommand(1,RING)).work_completed)
        self.assertEqual(inv.projects[RING]["spent"],1)
        inv.add("core:stone_knife",1)
        unfinished.resume(sim,RING)
        self.assertEqual(sim.clock.minute, start + job["total"])
        self.assertFalse(inv.projects)
        self.assertEqual(inv.count(RING),1)
        self.assertGreater(sim.state.player_experience,xp)
        self.assertFalse(sim.crafting.finish_project(RING,inv,sim.clock.minute)[0])
        self.assertEqual(inv.count(RING),1)

    def test_queue_delivers_each_completed_unit_once(self):
        seen = []
        self.sim._gathered_callback = lambda cmd, events: seen.append((cmd, events))
        self.sim.execute(WorkQueueCommand(1, "add", "craft", RING))
        self.assertFalse(seen)
        result = self.sim.execute(WorkQueueCommand(1, "step"))
        self.assertTrue(result.work_completed)
        command, (item,) = seen[0]
        self.assertIsInstance(command, CraftCommand)
        self.assertEqual(len(seen), 1)
        self.assertEqual(result.events, [item])
        self.assertEqual((item.item_id, item.amount), (RING, 1))

    def test_paused_queue_unit_finished_via_pack_is_not_repeated(self):
        sim,inv=self.sim,self.inv
        sim.execute(WorkQueueCommand(1,"add","craft",RING,2))
        sim._action_progress_callback=lambda cmd,total,advance:advance(2)
        sim.execute(WorkQueueCommand(1,"step"))
        self.assertEqual(sim.state.player_work_queue[0]["count"],2)
        sim._action_progress_callback=None
        unfinished.resume(sim,RING)
        self.assertEqual(sim.state.player_work_queue[0]["count"],1)
        self.assertEqual(inv.count(RING),1)

    def test_damage_interrupts_and_ordinary_batch_keeps_original_quantity(self):
        sim,inv=self.sim,self.inv
        inv.add("core:bone",1)
        def interrupted(cmd,total,advance):
            advance(1)
            sim._damage_serial=getattr(sim,"_damage_serial",0)+1
            self.assertFalse(advance(total-1))
        sim._action_progress_callback=interrupted
        tick=sim.execute(CraftCommand(1,RING,batches=2))
        self.assertFalse(tick.work_completed)
        self.assertEqual(inv.projects[RING]["spent"],1)
        self.assertEqual(inv.count(RING),0)
        sim._action_progress_callback=None
        self.assertTrue(sim.execute(CraftCommand(1,RING)).work_completed)
        self.assertEqual(inv.count(RING),2)
        self.assertFalse(inv.projects)

    def test_component_materials_reserved_until_station_reached_again(self):
        sim,inv=self.sim,self.inv
        sim.state.player_knowledge.append("tech:smelting")
        sim._player_station_ids=lambda:{"core:forge"}
        inv.add("core:stone",2)
        inv.add("core:hide",1)
        order=ComponentCraftCommand(1,"core:modular_sword",
                                   {"blade":"core:stone","grip":"core:wood","wrapping":"core:hide"})
        sim._action_progress_callback=lambda cmd,total,advance:advance(2)
        self.assertFalse(sim.execute(order).work_completed)
        self.assertEqual(inv.count("core:stone"),0)
        self.assertEqual(inv.count("core:crafted_sword"),0)
        sim._player_station_ids=lambda:set()
        sim._action_progress_callback=None
        self.assertFalse(sim.execute(order).work_completed)
        sim._player_station_ids=lambda:{"core:forge"}
        result = sim.execute(order)
        self.assertTrue(result.work_completed)
        self.assertEqual(inv.count("core:crafted_sword"),1)
        item, = result.events
        self.assertEqual((item.item_id, item.mark.material), ("core:crafted_sword", "core:stone"))

    def test_filter_snapshot_equipment_and_full_reward(self):
        sim,inv=self.sim,self.inv
        inv.items={"core:book":1,HINGE:2}
        inv.items["core:stone_knife"]=1
        sim.state.player_readied_weapon="core:stone_knife"
        sim.state.books["a"]=BookState("a","A","B","recipe:"+FIBER,0,"","player")
        before=sim.state.to_dict()
        order=recovery_work.plan(sim.salvaging, inv)
        self.assertEqual(order,(HINGE,HINGE))
        self.assertEqual(recovery_work.plan(sim.salvaging,inv,("core:book",HINGE)),())
        self.assertEqual(sim.state.to_dict(),before)
        self.assertFalse(sim.execute(SalvageAllCommand(1,confirmed=(HINGE,))).work_completed)
        self.assertEqual(inv.count(HINGE),2)
        start=sim.clock.minute
        tick=sim.execute(SalvageAllCommand(1,confirmed=order))
        self.assertTrue(tick.work_completed)
        self.assertEqual(inv.count("core:book"),1)
        self.assertIn("a",sim.state.books)
        self.assertEqual(inv.count(HINGE),0)
        self.assertGreaterEqual(inv.count("core:metal_scraps"),4)
        self.assertFalse(sim.state.player_salvage_session)
        self.assertGreaterEqual(sim.state.player_salvaging_xp,8)
        self.assertEqual(sim.state.salvaging_attempts,2)
        self.assertEqual(sim.clock.minute,start+20)
        self.assertFalse(validate_sim_state(sim.state.to_dict()))

    def test_legacy_recipe_references_migrate_without_changing_item_ids(self):
        sim=self.sim
        old=sim.state
        old.player_discovered_recipes=["core:cordage", "core:bark_cordage", CORD]
        old.player_work_queue=[dict(kind="craft",id="core:cordage",preference="auto",count=1)]
        old.player_read_texts=["edition:avelin|recipe:core:cordage"]
        old.books["guide"]=BookState("guide","Guide","Anon","recipe:core:cordage",0,"","player")
        raw=old.to_dict()
        raw.pop("player_unfinished_crafts")
        migrated=LivingWorldState.from_dict(deepcopy(raw))
        self.assertFalse(migrated.player_unfinished_crafts)
        self.assertEqual(set(migrated.player_discovered_recipes), {FIBER,CORD})
        self.assertEqual(migrated.player_work_queue[0]["id"],FIBER)
        self.assertEqual(migrated.books["guide"].knowledge,"recipe:"+FIBER)
        self.assertEqual(migrated.player_read_texts,["edition:avelin|recipe:"+FIBER])
        self.assertIn("core:fiber_line",sim.registry.items)
        raw["player_unfinished_crafts"]={RING:dict(spent=-1)}
        self.assertTrue(validate_sim_state(raw))
        with self.assertRaises(ValueError):
            LivingWorldState.from_dict(raw)

    def test_plant_cost_and_dynamic_cordage_paths(self):
        reg=self.sim.registry
        self.assertTrue({"core:cordage","core:bark_cordage","core:twist_prepared_fiber","core:fiber_line"}.isdisjoint(reg.recipes))
        recipe=reg.recipes[FIBER]
        solve=self.sim.crafting.resolve_inputs
        for count in (1,3,10):
            req=batch_recipe(recipe,count)
            self.assertIsNone(solve(req,Inventory({"core:brush":2*count-1})))
            self.assertEqual(solve(req,Inventory({"core:brush":2*count})),{"core:brush":2*count})
        for amounts in ({"core:fiber":1},{"core:bark":1,"core:brush":1},{"core:bark":2}):
            self.assertEqual(solve(reg.recipes[CORD],Inventory(amounts)), amounts)

    @unittest.skipUnless(PygameTerminal.available(),"requires pygame")
    def test_skill_chapter_mastery_back_and_explicit_purchase(self):
        sim=self.sim
        sim.state.player_skills["salvaging"]=1
        tab=next(t for t in skill_pages.TABS if "salvaging" in skill_pages.CHAPTERS[t])
        index=skill_pages.CHAPTERS[tab].index("salvaging")
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy"):
            term=PygameTerminal(960,720)
            term.enter()
            self.addCleanup(term.restore)
            term._reduced_motion=True
            keys=iter(["BOOK:tab:"+tab,"BOOK:row:"+str(index),"BOOK:mastery","ENTER","ESC","ESC","ESC"])
            def read():
                key=next(keys)
                if key=="BOOK:mastery":
                    self.assertIn(key,[token for _,token in term._pointer_targets])
                    self.assertFalse(sim.state.player_salvage_perks)
                return key
            term.read_key=read
            skill_journal.show(term,sim)
        self.assertEqual(sim.state.player_salvage_perks,["seam_sense"])

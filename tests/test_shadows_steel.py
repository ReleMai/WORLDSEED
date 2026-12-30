"""Lock practice, stealth openings, road supplies and full-track previews."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch,Mock

from tests import test_dev96_theft as gates
from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory
from worldseed.sim.commands import LockpickContainerCommand, LockpickDoorCommand, LockpickCellCommand, TacticalCommand
from worldseed.systems import aftermath, encounter, lockpicking as locks, outlaws, talents
from worldseed.systems.state import ContainerState, DoorSecurityState, LivingWorldState, NPCState, pos_key
from worldseed.ui import combat_result, encounter_panel, lockpicking as panel, talent_preview


class ShadowTests(TestCase):
    def setUp(self):
        sim,self.db=prepared_engine(self)
        self.sim=sim
        sim._ensure_nearby_world=lambda *args,**kw:None
        self.inv=sim.entities.get(1,Inventory)
        self.inv.add(locks.PLAIN,2)
        self.state=sim.state
        self.state.player_held_tool = locks.PLAIN
        self.state.player_hunting_stance="stalk"
        sim.visible_tiles_set.add(pos_key(10,9,0))
        self.door=DoorSecurityState("door:7","village","house",10,9,locked=True,lock_level=24)
        self.state.door_security[self.door.uid]=self.door

    def resident(self):
        npc=NPCState("npc:duelist","Ari",30,"hunter",[],10,9,0,"","",facing_dx=1)
        self.state.npcs[npc.uid]=npc
        self.sim.npcs.rebuild_spatial_index()
        return npc

    def test_menu_cancel_and_bad_sequences_leave_locks_inventory_and_time_alone(self):
        ctx=SimpleNamespace(sim=self.sim,player_id=1)
        before=self.state.to_dict()
        term=SimpleNamespace(pg=True,pause_realtime=nullcontext)
        with patch.object(panel,"play",return_value=None):
            panel.attempt(ctx,term,"door",self.door.uid)
        self.assertEqual(before,self.state.to_dict())
        for stops in ((),(True,),(-1,),(1200,),(0,)*50):
            self.sim.execute(LockpickDoorCommand(1,self.door.uid,stops))
        self.assertEqual((self.door.pick_attempts,self.sim.turn,self.inv.count(locks.PLAIN)),(0,0,2))

    def test_panel_keys_cancel_or_complete_in_reduced_motion(self):
        pg=SimpleNamespace(QUIT=0,KEYDOWN=1,MOUSEBUTTONDOWN=2,MOUSEWHEEL=3,
                           K_UP=4,K_DOWN=5,K_ESCAPE=6,K_SPACE=7,K_RETURN=8,VIDEORESIZE=9,
                           display=Mock(),BLEND_RGB_MULT=0,time=Mock(),event=Mock())
        term=SimpleNamespace(pg=pg,screen=Mock(),_reduced_motion=True)
        lock=locks.Lock(locks.PLAIN,(525,500),(12,12),1250,3,25,5,50)
        def key(code):
            return SimpleNamespace(type=pg.KEYDOWN,key=code)
        with patch.object(panel,"paint"):
            pg.time.get_ticks.side_effect=(0,500)
            pg.event.get.return_value=[key(pg.K_ESCAPE)]
            self.assertIsNone(panel.play(term,lock,"door"))
            pg.event.get.side_effect=([key(pg.K_UP),key(pg.K_SPACE)],[key(pg.K_RETURN)])
            pg.time.get_ticks.side_effect=(0,500,800,1300)
            self.assertEqual(panel.play(term,lock,"door"),(525,500))

    def test_sneak_door_success_and_persistence(self):
        lock=locks.preview(self.sim,"door",self.door.uid)
        self.assertEqual(lock,locks.preview(self.sim,"door",self.door.uid))
        self.assertEqual(panel.sweep(lock,lock.sweep_ms),1000)
        self.assertEqual(panel.sweep(lock,lock.sweep_ms*2),0)
        minute=self.sim.clock.minute
        self.sim.execute(LockpickDoorCommand(1,self.door.uid,lock.centers))
        self.assertTrue(self.door.picked)
        self.assertFalse(self.door.locked)
        self.assertEqual(self.sim.clock.minute,minute+lock.minutes)
        self.assertEqual(self.inv.count(locks.PLAIN),2)
        restored=LivingWorldState.from_dict(self.state.to_dict())
        self.assertTrue(restored.door_security[self.door.uid].picked)
        for key in ("lockpicking","stealth"):
            self.assertGreater(restored.player_skill_xp[key],0)

    def test_lost_storage_attempt_spends_time_then_new_plan_opens(self):
        c=ContainerState("chest:4",9,10,0,"npc:someone",6000,8000,locked=True,lock_level=29)
        self.state.containers[pos_key(c.x,c.y,c.z)]=c
        lock=locks.preview(self.sim,"container",c.uid)
        minute=self.sim.clock.minute
        self.sim.execute(LockpickContainerCommand(1,c.uid,(0,)*lock.strikes))
        self.assertEqual(self.sim.clock.minute,minute+lock.minutes)
        self.assertTrue(c.locked)
        self.assertEqual(c.pick_attempts,1)
        second=locks.preview(self.sim,"container",c.uid)
        self.assertNotEqual(lock.centers,second.centers)
        self.sim.execute(LockpickContainerCommand(1,c.uid,second.centers))
        self.assertTrue(c.picked)
        self.assertFalse(c.locked)
        from tests.test_homestead_access import reload_engine
        restored,_=reload_engine(self,self.sim,self.db)
        self.assertTrue(restored.property_storage.by_id(c.uid).picked)
        self.assertEqual(restored.state.player_skill_xp,self.state.player_skill_xp)

    def test_picks_progress_by_skill_or_fine_tension(self):
        self.inv.remove(locks.PLAIN,2)
        self.inv.add(locks.FINE,1)
        self.state.player_held_tool = locks.FINE
        self.assertEqual(locks.preview(self.sim,"door",self.door.uid),locks.REQUIRES)
        self.inv.add(locks.CRUDE,1)
        self.state.player_held_tool = locks.CRUDE
        crude=locks.preview(self.sim,"door",self.door.uid)
        self.state.player_skills["lockpicking"]=4
        self.state.player_held_tool = locks.FINE
        fine=locks.preview(self.sim,"door",self.door.uid)
        self.assertEqual(fine.tool,locks.FINE)
        self.assertGreater(fine.margins[0],crude.margins[0])
        self.assertGreater(fine.sweep_ms,crude.sweep_ms)
        self.assertLess(fine.breakage,crude.breakage)
        self.state.player_skills["lockpicking"]=0
        self.state.player_talent_tree["lockpicking"]=0x7fff
        self.assertEqual(locks.tool(self.state,self.inv),locks.FINE)

    def test_sneak_requires_rear_stance_and_unaware_resident(self):
        npc=self.resident()
        sim=self.sim
        self.state.player_hunting_stance="normal"
        self.assertFalse(encounter.can_ambush(sim,npc))
        self.state.player_hunting_stance="stalk"
        selection=encounter_panel.Selection(npc.uid)
        data=selection.resolve(sim)
        self.assertTrue(selection.ambush)
        cmd=encounter_panel._resolve(sim,selection,data,"sneak")
        self.assertEqual(cmd.verb,"sneak")
        npc.facing_dx=-1
        self.assertFalse(encounter.can_ambush(sim,npc))
        self.assertLess(selection.resolve(sim)[-1].damage,data[-1].damage)
        sim.execute(cmd)
        self.assertEqual(sim.turn,0)
        npc.facing_dx=1
        sim.execute(cmd)
        self.assertEqual(sim.turn,1)
        self.assertFalse(encounter.can_ambush(sim,npc))
        self.assertGreater(self.state.player_skill_xp["stealth"],0)

    def test_hand_ties_extend_one_recovery_then_expire(self):
        npc=self.resident()
        self.inv.add("core:crude_hand_ties",2)
        deadline=self.sim.clock.minute+12
        self.state.combat_recovery[npc.uid]=deadline
        self.assertIn("restrain",dict(combat_result.actions(self.sim,npc)))
        cmd=TacticalCommand(1,npc.uid,"restrain")
        self.sim.execute(cmd)
        self.sim.execute(cmd)
        self.assertEqual(self.state.combat_recovery[npc.uid],deadline+30)
        self.assertEqual(self.inv.count("core:crude_hand_ties"),1)
        self.assertTrue(aftermath.bound(self.sim,npc))
        self.assertNotIn("restrain",dict(combat_result.actions(self.sim,npc)))
        self.assertEqual(LivingWorldState.from_dict(self.state.to_dict()).npcs[npc.uid].backstory["bound_until"],str(deadline+30))

        with patch.object(self.sim,"clock",SimpleNamespace(minute=deadline+30)):
            encounter.wake(self.sim)
        self.assertNotIn("bound_until",npc.backstory)

    def test_road_kit_and_salvage(self):
        self.state.player_crafting_discovery_enabled=True
        outlaws.teach_runner(self.sim)
        for key in outlaws.ROAD_PATTERNS:
            self.assertTrue(self.sim.crafting.recipe_is_discovered("core:"+key),key)
        for item,material in (("linen_shirt","cloth"),("hide_shoe","leather"),("iron_sword","metal")):
            self.assertIn("core:"+material+"_scraps",self.sim.registry.salvage["core:"+item].yields)

    def test_full_track_preview_includes_milestones(self):
        for key in talents.SKILLS:
            for _,path in talents.branches(key):
                for title,effect,tag in path:
                    self.assertTrue(talent_preview.contribution(effect,1),title)
        self.state.player_talent_tree["lockpicking"]=1
        second=talents.tree("lockpicking")[20]
        self.assertIn("2 → 4",talent_preview.effect(self.state,second))
        for rank,total in ((1,"1"),(4,"1"),(5,"2"),(12,"3")):
            self.assertEqual(talent_preview.contribution(locks.TREE[3][1][4][1],rank),total)


class GateTests(TestCase):
    setUpClass=classmethod(gates.PropertyTests.setUpClass.__func__)
    setUp=gates.PropertyTests.setUp
    person=gates.PropertyTests.person
    at_cell=gates.PropertyTests.at_cell

    def test_cell_pick_rechecks_position_and_releases_captive_once(self):
        npc,room,visitor=self.at_cell("poacher")
        self.inv.add(locks.PLAIN,1)
        self.sim.state.player_held_tool = locks.PLAIN
        plan=locks.preview(self.sim,"cell",room.uid)
        cmd=LockpickCellCommand(1,room.uid,plan.centers)
        visitor.y+=5000
        self.sim.execute(cmd)
        self.assertIn(npc.uid,self.d["captives"])
        visitor.y-=5000
        result=self.sim.execute(cmd)
        self.assertIn("free",result.chat_reply)
        self.assertNotIn(npc.uid,self.d["captives"])
        xp=self.sim.state.player_skill_xp["lockpicking"]
        self.sim.execute(cmd)
        self.assertEqual(xp,self.sim.state.player_skill_xp["lockpicking"])

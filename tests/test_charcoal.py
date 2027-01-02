"""Persistent charcoal work, timed extraction and furnace custody."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests import test_smithing
from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import BuildCommand, CharcoalCommand, WaitCommand, SmithCommand
from worldseed.systems import charcoal as kiln, meal_quality as grades
from worldseed.systems.state import LivingWorldState, pos_key


class StackTests(TestCase):
    def setUp(self):
        sim,self.db=prepared_engine(self)
        self.sim=sim
        self.target=sim.player_pos.moved(1,0)
        self.key=pos_key(self.target.x,self.target.y,self.target.z)
        self.uid="stack:"+self.key
        inv=sim.entities.get(sim.player_id,Inventory)
        inv.add("core:clay_lump",2)
        inv.add("core:stone",1)
        inv.add(kiln.WOOD,1)
        grades.mark(sim.state,"player",kiln.WOOD,2,90)
        grades.mark(sim.state,"player",kiln.WOOD,2,50)
        sim.execute(BuildCommand(1,kiln.STACK,1,0))
        self.assertEqual(sim.state.structures[self.key].structure_id,kiln.STACK)

    def command(self,action):
        return self.sim.execute(CharcoalCommand(1,self.target,action)).chat_reply

    def test_paid_charge_roundtrip_time_and_only_one_shovelling(self):
        self.assertIn("Q70",self.command("load"))
        s=self.sim
        self.assertNotIn("player",s.state.meal_grades)
        snap=s.state.to_dict()
        self.command("load")
        self.command("shovel")
        self.assertEqual(s.state.charcoal_stacks,snap["charcoal_stacks"])
        self.assertFalse(s.building.dismantle(self.target,s.entities.get(1,Inventory))[0])
        self.sim,self.db=reload_engine(self,s,self.db)
        s=self.sim
        inv=s.entities.get(1,Inventory)
        self.assertEqual(inv.count(kiln.WOOD),0)
        s.execute(WaitCommand(1,349))
        self.assertFalse(kiln.ready(s.state,self.uid,s.clock.minute))
        s.execute(WaitCommand(1,1))
        self.assertTrue(kiln.ready(s.state,self.uid,s.clock.minute))
        self.assertIn("spade",self.command("shovel"))
        self.assertEqual(inv.count(kiln.FUEL),0)
        inv.add(kiln.SPADE,1)
        expected=kiln.quality(70,4,s.player_skill("forestry"))
        self.assertIn(f"Q{expected}",self.command("shovel"))
        self.command("shovel")
        self.assertEqual(inv.count(kiln.FUEL),3)
        self.assertEqual(grades.next_grade(s.state,"player",kiln.FUEL),expected)
        self.assertFalse(s.state.charcoal_stacks)
        self.assertEqual(validate_sim_state(s.state.to_dict(),player_inventory=inv.items),[])
        self.assertTrue(s.building.dismantle(self.target,inv)[0])

    def test_context_and_inspection_are_read_only(self):
        s=self.sim
        ctx=SimpleNamespace(sim=s,player_id=1,entities=s.entities,registry=s.registry)
        before=s.state.to_dict()
        rows,_=app._world_context_menu(ctx,None,self.target,preview=True)
        self.assertIn("charcoal:load",dict(rows))
        self.assertEqual(s.state.to_dict(),before)
        with patch.object(app,"_select",return_value="charcoal:load"):
            app._world_context_menu(ctx,None,self.target)
        before=s.state.to_dict()
        rows,_=app._world_context_menu(ctx,None,self.target,preview=True)
        self.assertIn("350 min",dict(rows)["charcoal:check"])
        self.assertEqual(s.state.to_dict(),before)

    def test_invalid_and_legacy_save(self):
        self.command("load")
        before=self.sim.state.to_dict()
        old=deepcopy(before)
        del old["charcoal_stacks"]
        self.assertFalse(LivingWorldState.from_dict(old).charcoal_stacks)
        for key,val in (("owner",""),("wood_grade",101),("started",-1),("wood_grade",False)):
            bad=deepcopy(before)
            bad["charcoal_stacks"][self.uid][key]=val
            self.assertTrue(validate_sim_state(bad))
            with self.assertRaises(ValueError):
                LivingWorldState.from_dict(bad)
        before["structures"].pop(self.key)
        self.assertFalse(kiln.valid(before))

    def test_all_inputs_affect_quality_and_kernel_matches(self):
        low=kiln.quality(40,3,2)
        for args in ((70,3,2),(40,6,2),(40,3,5)):
            self.assertGreater(kiln.quality(*args),low)
        for wood in range(0,101,5):
            for shovel in range(1,11):
                for skill in range(11):
                    args=wood,shovel,skill
                    self.assertEqual(kiln.quality(*args),kiln.reference(*args))

    def test_furnace_choice_carries_real_grade_and_discount_once(self):
        workshop=test_smithing.SmithyTests()
        self.addCleanup(workshop.doCleanups)
        workshop.setUp()
        sim=workshop.sim
        inv=workshop.inv
        inv.add("core:iron_bloom",1)
        inv.add(kiln.FUEL,2)
        grades.mark(sim.state,"player",kiln.FUEL,1,94)
        grades.mark(sim.state,"player",kiln.FUEL,1,15)
        uid=workshop.ids[test_smithing.FURNACE]
        def act(key,data=()):
            return sim.execute(SmithCommand(1,uid,key,"core:iron_bloom",data))
        act("heat",(3,))
        self.assertEqual(inv.count(kiln.FUEL),2)
        act("heat",(1,))
        self.assertEqual(sim.state.smith_work["fire_minutes"],4)
        self.assertEqual(inv.count("core:coal"),6)
        self.assertEqual(grades.next_grade(sim.state,"player",kiln.FUEL),15)
        act("wait")
        act("lift")
        act("heat",(1,))
        self.assertEqual(sim.state.smith_work["fire_minutes"],8)
        self.assertEqual(inv.count(kiln.FUEL),0)
        self.assertFalse(grades.next_grade(sim.state,"player",kiln.FUEL))
        self.assertEqual(validate_sim_state(sim.state.to_dict(),player_inventory=inv.items),[])

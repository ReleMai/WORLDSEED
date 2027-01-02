"""Blacksmith's workshop, real fixtures and station input."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase, mock

from tests import test_smithing
from tests.test_homestead_access import reload_engine
from worldseed.entities.components import Vitals
from worldseed.systems import draft, forge_impressions, moodlets, smith_cast, smithing, smelting
from worldseed.systems.smith_shop import MOLD, FURNACE, ANVIL
from worldseed.ui import smelting as ui, smithing as forge
from worldseed.ui.smith_art import sheet


class FoundryTests(TestCase):
    def setUp(self):
        import pygame as pg
        pg.font.init()
        self.case = case = test_smithing.SmithyTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.ctx = SimpleNamespace(sim=case.sim,player_id=case.sim.player_id,registry=case.sim.registry)
        self.term = SimpleNamespace(pg=pg,_local_sound=mock.Mock())
        self.body = case.sim.entities.get(case.sim.player_id,Vitals)

    def test_pump_click_lock_stamina_toggle_and_threshold(self):
        b=ui.Smelter(self.ctx,self.term)
        b.quantities=[2,0,0,0,0,2,0,0]
        b.activate("commit")
        self.term._local_sound.reset_mock()
        before=self.body.stamina
        for _ in range(8):
            b.activate("pump")
        self.assertLess(self.body.stamina,before)
        b.advance(300)
        b.activate("pump")
        self.term._local_sound.play.assert_called_once_with("bellows",.4)
        self.assertEqual(b.charge.steady,0)
        self.assertEqual(b.samples,[1,0,0])
        b.activate("vent")
        b.advance(300)
        self.assertEqual(b.samples[3:],[2,2,2])
        b.activate("vent")
        self.assertFalse(b.vent)
        self.body.stamina=0
        b.activate("pump")
        self.assertFalse(b.pending)
        b.advance(1000)
        self.assertGreater(self.body.stamina,0)
        b.activate("pump")
        self.assertTrue(b.pending)

    def test_control_scale_and_native_parity(self):
        sim=self.case.sim
        base=smelting.preview(sim,[2,0,0,0,0,2,0,0])
        pulse=[1,0,0,0,0,0]*20
        for ctrl in (0,7,17,36):
            for inputs in ([],pulse,pulse+[2]*16):
                args=(base.target,50,ctrl,inputs)
                self.assertEqual(draft.reference(*args),draft.replay(*args))
        bad=draft.assess(sim,base,pulse)
        self.assertGreater(bad.heat,bad.target+bad.window)
        self.assertGreater(bad.scale_loss,0)
        self.assertLess(bad.purity,base.purity)
        self.assertGreaterEqual(draft.assess(sim,base,pulse+[0]*10).heat,bad.heat)
        self.assertLess(draft.assess(sim,base,pulse+[2]*10).heat,bad.heat)
        self.assertRaises(ValueError,draft.replay,1580,50,5,[1,1])
        self.assertIsNone(smelting.commit(sim,(draft.MARK,2,0,0,0,0,2,0,0,*pulse))[0])
        with mock.patch.object(draft.skills,"bonus",return_value=9),mock.patch.object(draft.skills,"score",return_value=15):
            self.assertGreater(draft.assess(sim,base,pulse).window,bad.window)

    def test_tremor_gravity_and_exhaustion(self):
        for n in (50,2000,9200,10600):
            for angle in (0,45,83,104):
                for height in (60,113,199):
                    args=n,angle,height
                    self.assertEqual(smith_cast.reference(*args),smith_cast.stream(*args))
        self.assertNotEqual(smith_cast.pose(420,50,6,10),smith_cast.pose(420,50,7,10))
        self.assertEqual(smith_cast.pose(420,50,6,85),smith_cast.pose(420,50,7,85))
        self.case.load()
        self.body.stamina=0
        for _ in range(10):
            self.case.act(MOLD,"pour",data=(480,100))
        self.assertEqual(self.case.work["casting"]["fill"],0)
        self.assertGreater(self.body.stamina,0)
        self.case.act(MOLD,"pour",data=(480,100))
        self.assertGreater(self.case.work["casting"]["fill"],0)

    def test_spilled_metal_cannot_be_collected_as_a_bar(self):
        case=self.case
        case.load()
        self.assertIn("Drag",case.act(MOLD,"pour",data=(950,)))
        for _ in range(65):
            case.act(MOLD,"pour",data=(150,100))
            if not case.work:
                break
        self.assertFalse(case.work)
        self.assertEqual(case.inv.count("core:iron_bloom"),0)
        self.assertIn("short_cast",case.sim.state.mood_until)

    def test_partial_cast_roundtrip_set_reheat_and_capacity(self):
        case=self.case
        from tests.forge_inputs import stoke
        from worldseed.systems.smith_shop import SMELTER
        _,payload=stoke(case.sim,(2,0,0,0,0,2,0,0),self.term.pg)
        case.act(SMELTER,"smelt",data=payload)
        case.act(MOLD,"pour",data=(480,100))
        saved=deepcopy(case.work["casting"])
        case.sim,case.db=reload_engine(case,case.sim,case.db)
        self.assertEqual(saved,case.work["casting"])
        case.work["casting"]["ticks"]=smith_cast.COOL-1
        case.act(MOLD,"pour",data=(480,0))
        self.assertIn("Reheat",case.act(MOLD,"pour",data=(480,100)))
        case.act(FURNACE,"heat")
        self.assertEqual(saved["fill"],case.work["casting"]["fill"])
        self.assertEqual(0,case.work["casting"]["ticks"])
        case.fill_mold()
        case.act(MOLD,"wait")
        case.inv.add("core:wood",80)
        self.assertIn("heavy",case.act(MOLD,"collect"))
        self.assertEqual(case.work["stage"],"mold")
        case.inv.remove("core:wood",80)
        self.assertIn("Iron Ingot",case.act(MOLD,"collect"))
        self.assertEqual(case.inv.count("core:iron_bloom"),1)
        self.assertIn("sound_bar",case.sim.state.mood_until)
        case.fire()
        self.assertIn("hot_charge",case.sim.state.mood_until)
        self.assertTrue(smithing.valid(case.sim.state.to_dict()))

    def test_art_and_impressions(self):
        keys = [k for g in forge_impressions.GROUPS for k in g]
        self.assertEqual(len(set(keys)),20)
        for key in keys:
            moodlets.impression(self.case.sim.state,key,10)
            self.assertIn(key,self.case.sim.state.mood_until)
        pg=self.term.pg
        for name in ("steamFX","flameFX","squeeze","sparksFX"):
            atlas=sheet(pg,name)
            self.assertEqual(atlas.get_size(),(448,64))
            self.assertEqual(len({pg.image.tobytes(atlas.subsurface((64*i,0,64,64)),"RGBA") for i in range(7)}),7)

    def test_furnace_and_repair_ui(self):
        case=self.case
        case.inv.add("core:iron_sword",1)
        a=case.sim.artifacts.create("core:iron_sword","maker",case.sim.clock.minute,84,"core:iron",origin="craft")
        a.condition=34
        b=forge.Forge(self.ctx,self.term,case.ids[FURNACE])
        b.draw()
        b.press(("mode",True))
        b.draw()
        self.assertEqual(b.gear,a.uid)
        b.press("heat_gear")
        b.draw()
        b.press("wait")
        b.press("lift")
        b=forge.Forge(self.ctx,self.term,case.ids[ANVIL])
        b.draw()
        b.press("place")
        b.draw()
        self.assertIn("repair",b.buttons)
        b.press("repair")
        self.assertEqual(a.condition,100)
        self.assertIn("mended",case.sim.state.mood_until)

"""Material conservation and graded heat in virgin, mixed and reclaimed charges."""
from types import SimpleNamespace
from unittest import TestCase, mock

from tests.test_dev85_party import training_ground
from worldseed.entities.components import Inventory
from worldseed.systems import meal_quality as grades, smelting as mix
from worldseed.ui import smelting as panel

IRON,_,COPPER,_,TIN,COAL,CHARCOAL,SCRAP = mix.INPUTS
HOT = (1,)*mix.STEPS


class RecoveryTests(TestCase):
    def setUp(self):
        self.sim,*_ = training_ground(self)
        self.pack = self.sim.entities.get(self.sim.player_id,Inventory)
        for iid,qty in zip(mix.INPUTS,mix.LIMITS):
            self.pack.add(iid,qty)

    def mark(self,item,quantity,grade):
        grades.mark(self.sim.state,"player",item,quantity,grade)

    def tracked(self,recipe):
        ticks = []
        for _ in range(mix.STEPS):
            q = mix.preview(self.sim,recipe,ticks)
            self.assertFalse(q.reason,q.reason)
            ticks.append(int(q.heat<q.target-20))
        return tuple(ticks)

    def test_legacy_coal_and_ungraded_charcoal_are_equivalent(self):
        old = (2,0,0,0,0,2)
        ticks = self.tracked(old)
        q = mix.preview(self.sim,old,ticks)
        self.assertEqual(q.fuel_grade,50)
        for coal in range(3):
            recipe = (2,0,0,0,0,coal,2-coal,0)
            self.assertEqual(mix.preview(self.sim,recipe,ticks),q)
        data,msg = mix.commit(self.sim,old+ticks)
        self.assertTrue(data,msg)
        self.assertEqual(self.pack.count(COAL),10)
        self.assertEqual(self.pack.count(CHARCOAL),12)

    def test_mixed_fuel_and_recovered_metal_take_highest_available_grades_once(self):
        for item,n,rich in ((COAL,1,96),(CHARCOAL,1,64),(SCRAP,16,74)):
            self.mark(item,2,15)
            self.mark(item,n,rich)
        recipe = (1,0,0,0,0,1,1,16)
        ticks = self.tracked(recipe)
        q = mix.preview(self.sim,recipe,ticks)
        self.assertEqual((q.fuel_grade,q.grade,q.scrap_pct),(80,62,50))
        result,msg = mix.commit(self.sim,recipe+ticks)
        self.assertTrue(result,msg)
        self.assertEqual((result["quality"],result["purity"]),(q.quality,q.purity))
        for iid,limit,n in zip(mix.INPUTS,mix.LIMITS,recipe):
            self.assertEqual(self.pack.count(iid),limit-n)
        for item in (COAL,CHARCOAL,SCRAP):
            self.assertEqual(list(grades.portions(self.sim.state,"player",item,99)),[(15,2)])
        self.assertFalse(grades.validate(self.sim.state.to_dict(),self.pack.items))

    def test_high_quality_fuel_heats_faster_and_makes_a_cleaner_melt(self):
        coal = (2,0,0,0,0,2,0,0)
        wood = (2,0,0,0,0,0,2,0)
        self.mark(COAL,2,5)
        self.mark(CHARCOAL,2,95)
        hotter = mix.preview(self.sim,wood,(1,)*10)
        self.assertGreater(hotter.heat,mix.preview(self.sim,coal,(1,)*10).heat)
        rich = mix.preview(self.sim,wood,self.tracked(wood))
        lean = mix.preview(self.sim,coal,self.tracked(coal))
        self.assertGreater(rich.purity,lean.purity)
        self.assertGreater(rich.quality,lean.quality)

    def test_partial_recovery_inclusions_and_recasting_scrap_alone(self):
        virgin = (2,0,0,0,0,0,2,0)
        blend = (1,0,0,0,0,0,2,16)
        salvage = (0,0,0,0,0,0,2,32)
        ticks = self.tracked(virgin)
        a,b,c = [mix.preview(self.sim,row,ticks) for row in (virgin,blend,salvage)]
        self.assertEqual((a.scrap_pct,b.scrap_pct,c.scrap_pct),(0,50,100))
        self.assertTrue(a.purity>b.purity>c.purity)
        self.assertTrue(a.quality>b.quality>c.quality)
        self.assertGreater(32*self.sim.registry.items[SCRAP].mass_g,
                           self.sim.registry.items["core:iron_bloom"].mass_g)
        out,msg = mix.commit(self.sim,salvage+ticks)
        self.assertTrue(out,msg)
        self.assertEqual((out["item"],out["count"]),("core:iron_bloom",1))
        self.assertEqual((self.pack.count(SCRAP),self.pack.count(IRON)),(64,6))

    def test_small_clean_additions_can_enrich_lean_ore_and_fresh_metal_sets_alloy(self):
        self.mark(IRON,2,10)
        self.mark(SCRAP,8,95)
        base = (2,0,0,0,0,2,0,0)
        richer = (*base[:-1],8)
        ticks = self.tracked(base)
        self.assertGreater(mix.preview(self.sim,richer,ticks).quality,
                           mix.preview(self.sim,base,ticks).quality)
        self.assertTrue(mix.commit(self.sim,richer+ticks)[0])
        self.assertEqual(self.pack.count(SCRAP),88)
        bronze = mix.preview(self.sim,(0,0,1,0,1,1,0,16))
        self.assertEqual((bronze.name,bronze.tin,bronze.scrap_pct),("bronze",10,50))
        self.assertEqual(mix.preview(self.sim,(1,0,0,0,0,2,2,16)).name,"steel")

    def test_invalid_or_stale_charges_never_retire_grades(self):
        self.pack.remove(SCRAP,65)
        self.mark(SCRAP,31,75)
        self.mark(CHARCOAL,5,65)
        before = self.sim.state.to_dict(),dict(self.pack.items)
        for counts in ((0,0,0,0,0,0,2,32),(0,0,0,0,0,0,2,31),
                       (1,0,0,0,0,0,2,15),(1,0,0,0,0,0,2,-16),
                       (2,0,0,0,0,12,1,0),(2,0,0,0,0,2,False,0),
                       (0,0,0,0,1,0,1,16),(1,0,1,0,0,0,2,16)):
            self.assertIsNone(mix.commit(self.sim,counts+HOT)[0])
        self.assertEqual(before,(self.sim.state.to_dict(),self.pack.items))

    def test_trim_never_allows_unfueled_copper_into_native_heat_calculations(self):
        recipe = (0,0,2,0,0,0,0,0)
        with mock.patch.object(mix.workshop_perks,"rank_for",
                               side_effect=lambda state,rid,rule: 12 if rule=="trim" else 0):
            with mock.patch.object(mix,"fire") as kernel:
                self.assertIn("fuel",mix.preview(self.sim,recipe).reason)
                self.assertIsNone(mix.commit(self.sim,recipe+HOT)[0])
                kernel.assert_not_called()
            self.assertTrue(mix.preview(self.sim,(0,0,2,0,0,0,1,0),HOT).molten)
        self.assertEqual(self.pack.count(COPPER),6)

    def test_native_and_older_library_behavior(self):
        for grade in (0,27,50,66,100):
            for scrap in (0,1,50,85,100):
                args = (0,58,0,2,1,4,HOT[:22],3,grade,scrap)
                self.assertEqual(mix.fire(*args),mix.reference(*args))
        # A legacy DLL cannot safely interpret a graded charge.
        old = SimpleNamespace(ws_charge_v1=object())
        with mock.patch.object(mix.daylight,"native",return_value=old):
            with mock.patch.object(mix.daylight,"_batch",return_value=[1]*5) as batch:
                self.assertEqual(mix.fire(*args),mix.reference(*args))
                batch.assert_not_called()
                self.assertEqual(mix.fire(*args[:-2]),(1,)*5)
                batch.assert_called_once()

    def test_modal_bundle_and_single_adjustments_observe_inventory(self):
        import pygame as pg
        pg.font.init()
        t = SimpleNamespace(pg=pg,screen=pg.Surface(tuple(n+12 for n in panel.SIZE)))
        ctx = SimpleNamespace(sim=self.sim,player_id=self.sim.player_id)
        before = self.sim.state.to_dict(),dict(self.pack.items)
        b = panel.Smelter(ctx,t)
        b.draw()
        def click(key,button=1):
            x,y = b.buttons[key].center
            return pg.event.Event(pg.MOUSEBUTTONDOWN,button=button,pos=(x+6,y+6))
        load = [click((i,1)) for i in (0,5,6,7)]
        load.append(click((7,1),3))
        b.quantities = [1,0,0,0,0,1,1,17]
        b.draw()
        from tests.forge_inputs import stoke
        keys,payload=stoke(self.sim,(1,0,0,0,0,1,1,16),pg)
        light = [click((7,-1),3),click("commit")]
        events = [load,light+keys[0],*keys[1:],[click("commit")]]
        with mock.patch.object(pg.time,"Clock") as clock, mock.patch.object(pg.display,"flip"):
            clock.return_value.tick.return_value = mix.TICK
            with mock.patch.object(pg.event,"get",side_effect=events):
                self.assertEqual(panel.play(ctx,t),payload)
        self.assertEqual(before,(self.sim.state.to_dict(),self.pack.items))

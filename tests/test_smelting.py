"""Rehearsal, assay custody, live extraction and deterministic furnace charges."""
from types import SimpleNamespace
from unittest import TestCase, mock

from tests import test_blood_cargo as cargo
from tests.test_dev85_party import training_ground
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.sim.commands import GatherCommand, ReadyWeaponCommand
from worldseed.systems import meal_quality as grades, ore_quality as ore, smelting as mix, talents
from worldseed.systems.state import LivingWorldState
from worldseed.ui import smelting as ui

IRON,WASHED,COPPER,GRANULES,TIN,COAL = mix.FEED
FULL = (1,)*mix.STEPS


class MineTests(TestCase):
    def test_copper_vein_can_yield_assayed_tin_and_better_pick_selects_purer_ore(self):
        sim = cargo.HandTests.make(self,mining=True)
        actor = sim.player_id
        bag = sim.entities.get(actor,Inventory)
        for x in range(60):
            face = WorldPos(x,0,-1)
            output = {COPPER:1}
            ore.associated_tin(sim.seed,face,output)
            if TIN in output:
                break
        self.assertEqual(output,{COPPER:1,TIN:1})
        sim.entities.get(actor,Position).value = face.moved(-1,0)
        sim.world.set_terrain(sim.player_pos,"core:cave_floor")
        sim.world.set_terrain(face,"core:copper_vein")
        sim._discover(sim.player_pos)
        sim.execute(ReadyWeaponCommand(actor,"core:iron_pick"))
        rough = ore.mined_grade(sim,bag,face,TIN)
        bag.add("core:steel_pick",1)
        sim.execute(ReadyWeaponCommand(actor,"core:steel_pick"))
        rich = ore.mined_grade(sim,bag,face,TIN)
        self.assertGreater(rich,rough)
        self.assertGreater(ore.assay(None,sim.seed,face,TIN,10,0,6),rich)
        self.assertGreater(len({ore.assay(None,sim.seed,face.moved(i,0),TIN,1,0,6)
                                for i in range(15)}),3)
        sim.execute(GatherCommand(actor,1,0))
        self.assertEqual(sim.world.tile_at(face).terrain_id,"core:cave_floor")
        self.assertEqual(bag.count(TIN),1)
        self.assertEqual(grades.next_grade(sim.state,"player",TIN),rich)
        self.assertFalse(grades.validate(sim.state.to_dict(),bag.items))


class ChargeTests(TestCase):
    def setUp(self):
        self.sim,*_ = training_ground(self)
        self.bag = self.sim.entities.get(self.sim.player_id,Inventory)
        for item,amount in zip(mix.FEED,mix.LIMITS):
            self.bag.add(item,amount)

    def tracked(self,recipe):
        samples = []
        for i in range(mix.STEPS):
            q = mix.preview(self.sim,recipe,samples)
            self.assertFalse(q.reason)
            samples.append(int(q.heat<q.target-20))
        return tuple(samples)

    def test_live_heat_control_beats_overheating_and_four_metals_replay(self):
        for recipe,metal in (((2,0,0,0,0,2),"iron"),((4,0,0,0,0,8),"steel"),
                             ((0,0,1,1,0,1),"copper"),((0,0,2,0,1,1),"bronze")):
            with self.subTest(metal=metal):
                trace = self.tracked(recipe)
                melt = mix.preview(self.sim,recipe,trace)
                self.assertTrue(melt.molten)
                self.assertGreaterEqual(melt.steady,36)
                self.assertEqual(melt.name,metal)
                burnt = mix.preview(self.sim,recipe,FULL)
                self.assertGreater(melt.purity,burnt.purity)
                self.assertGreater(melt.quality,burnt.quality)
                result,msg = mix.commit(self.sim,recipe+trace)
                self.assertTrue(result,msg)
                self.assertEqual(result["material"],"core:"+metal)
                self.assertEqual(result["quality"],melt.quality)
                self.assertEqual(result["count"],2 if metal=="steel" else 1)

    def test_only_spent_portions_are_assayed_and_transferred(self):
        state = self.sim.state
        recipe = (2,0,0,0,0,2)
        for grade in (20,95,40,85):
            grades.mark(state,"player",IRON,1,grade)
        trace = self.tracked(recipe)
        q = mix.preview(self.sim,recipe,trace)
        self.assertEqual(q.grade,90)
        metal,_ = mix.commit(self.sim,recipe+trace)
        self.assertEqual(metal["purity"],q.purity)
        self.assertEqual(list(grades.portions(state,"player",IRON,6)),[(40,1),(20,1)])
        lean = mix.preview(self.sim,recipe,trace)
        self.assertEqual(lean.grade,30)
        self.assertLess(lean.purity,q.purity)
        self.assertLess(lean.quality,q.quality)
        self.assertEqual((self.bag.count(IRON),self.bag.count(COAL)),(4,10))
        self.assertFalse(grades.validate(state.to_dict(),self.bag.items))

    def test_bronze_ratio_uses_recovered_metal_and_preserves_market_batches(self):
        ideal = (0,0,2,0,1,1)
        trace = self.tracked(ideal)
        good = mix.preview(self.sim,ideal,trace)
        thick = mix.preview(self.sim,(0,0,2,0,2,1),trace)
        self.assertEqual((good.tin,thick.tin),(10,18))
        self.assertGreater(good.quality,thick.quality)
        grades.mark(self.sim.state,"player",TIN,1,100)
        self.assertEqual(mix.preview(self.sim,ideal,trace).tin,18)
        batch,msg = mix.commit(self.sim,ideal+trace)
        self.assertTrue(batch,msg)
        self.assertEqual(batch["item"],"core:bronze_ingot")
        self.assertNotIn("player",self.sim.state.meal_grades)
        metal = self.sim.metallurgy
        self.assertEqual(metal._peek_or_generic(batch["item"],"player").material,"core:bronze")
        metal.transfer_one(batch["item"],"market","player",10)
        saved = LivingWorldState.from_dict(self.sim.state.to_dict())
        self.assertEqual(next(iter(saved.metal_batches.values())).material,"core:bronze")

    def test_cold_impossible_short_and_malformed_charges_never_spend_items(self):
        iron = (2,0,0,0,0,2)
        self.bag.remove(WASHED,3)
        before = self.sim.state.to_dict(),dict(self.bag.items)
        for payload in (iron+FULL[:-1],iron+FULL+(1,),iron+(0,)*mix.STEPS,
                        iron+(-1,)*mix.STEPS,iron+(2,)*mix.STEPS,(2,0,2,0,0,3)+FULL,
                        (0,1,0,0,0,2)+FULL,(1,0,0,0,0,2)+FULL,(0,0,2,0,6,1)+FULL,
                        (2,0,0,0,-1,2)+FULL,(2,0,0,0,0,True)+FULL):
            self.assertIsNone(mix.commit(self.sim,payload)[0])
        self.assertEqual(before,(self.sim.state.to_dict(),self.bag.items))

    def test_partial_and_full_bellows_match_reference(self):
        for metal in range(4):
            for n in (0,1,39,80):
                for choice in (-1,0,1):
                    trace = tuple(choice if i%6 else 1 for i in range(n))
                    args = metal,84,17 if metal==3 else 0,5,2,9,trace,metal
                    self.assertEqual(mix.fire(*args),mix.reference(*args))

    def test_workshop_talents_still_skim_and_save_fuel_only_on_matching_charges(self):
        iron = (2,0,0,0,0,2)
        light = (2,0,0,0,0,1)
        washed = (0,1,0,0,0,1)
        trace = self.tracked(iron)
        before = mix.preview(self.sim,iron,trace)
        self.assertTrue(mix.preview(self.sim,light,trace).reason)
        slots = talents.slots("smelting")
        self.sim.state.player_talent_tree["smelting"] = sum(
            1 << slots[tag] for tag in ("1_pattern","1_trim","1_purity"))
        self.assertTrue(mix.preview(self.sim,washed,trace).reason)
        trained = mix.preview(self.sim,light,trace)
        self.assertEqual(trained.purity,before.purity+1)
        result,msg = mix.commit(self.sim,light+trace)
        self.assertTrue(result,msg)
        self.assertEqual(result["purity"],trained.purity)
        self.assertEqual(self.bag.count(COAL),11)

    def test_modal_drag_count_keys_rehearsal_and_confirm_are_observational(self):
        import pygame as pg
        pg.font.init()
        ctx = SimpleNamespace(sim=self.sim,player_id=self.sim.player_id)
        t = SimpleNamespace(pg=pg,screen=pg.Surface(tuple(n+12 for n in ui.SIZE)))
        before = self.sim.state.to_dict(),dict(self.bag.items)
        bench = ui.Smelter(ctx,t)
        bench.draw()
        def pointer(key,up=False):
            x,y = bench.buttons[key].center
            return pg.event.Event(pg.MOUSEBUTTONUP if up else pg.MOUSEBUTTONDOWN,
                                  button=1,pos=(x+6,y+6))
        drop = pg.event.Event(pg.MOUSEBUTTONUP,button=1,pos=(632,170))
        charge = [pointer(0),drop,pointer((0,1)),pointer((5,1)),pointer((5,1))]
        bench.quantities = [2,0,0,0,0,2]
        bench.draw()
        from tests.forge_inputs import stoke
        keys,payload = stoke(self.sim,(2,0,0,0,0,2,0,0),pg)
        light = [pointer("commit")]
        lift = [pointer("commit")]
        cancel = [pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE)]
        with mock.patch.object(pg.time,"Clock") as clock, mock.patch.object(pg.display,"flip"):
            clock.return_value.tick.return_value = mix.TICK
            with mock.patch.object(pg.event,"get",side_effect=[charge,light,cancel]):
                self.assertIsNone(ui.play(ctx,t))
            with mock.patch.object(pg.event,"get",side_effect=[charge,light+keys[0],*keys[1:],lift]):
                self.assertEqual(ui.play(ctx,t),payload)
        self.assertEqual(before,(self.sim.state.to_dict(),self.bag.items))

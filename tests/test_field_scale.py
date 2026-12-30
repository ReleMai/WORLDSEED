"""Funded acreage, water conservation, actual harvest trips and dairy products."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_npc_production_economy as production
from tools.blood_terrain.husbandry import husbandry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.environment import EnvironmentSystem
from worldseed.systems.farm_compounds import endow_farm, sow_first_rows
from worldseed.systems.field_cycle import grow
from worldseed.systems.food import CookingSystem
from worldseed.systems.state import (
    CropPlot, CreatureState, FactionState, LivingWorldState, SettlementState, SoilState, TradeRouteState, pos_key,
)
from worldseed.world.generator import WorldGenerator


class FieldScaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = production.NPCProductionEconomyTests
        cls.base.setUpClass()
        cls.registry = cls.base.registry

    def acreage(self, population=490, version=19, fertility=82, planted=True):
        state = LivingWorldState()
        site = SimpleNamespace(wetness=78,soil_fertility=fertility)
        town = SettlementState("s","Sunfield",0,0,0,0,population,"a","b","c",
                               founding_population=population,founding_prosperity=80)
        town.stocks = {}
        endow_farm(town,site,self.registry)
        state.settlements[town.uid] = town
        state.factions["c"] = FactionState("c","Harvest League","a")
        before = sum(town.stocks.values())
        plots, structures, owners = [], [], {}
        for index,cid in enumerate(("core:beans","core:cabbage","core:pumpkin","core:wheat")):
            uid = f"farm:{index}"
            x0 = 230 + 20 * index
            cells = [(x,y) for y in range(-10,10) for x in range(x0,x0+20)]
            p = SimpleNamespace(uid=uid,structure_ids=[uid],cells=cells,kind="farm",purpose="field",
                                crop_id=cid,fertility=fertility,wetness=site.wetness)
            plots.append(p)
            owners.update(dict.fromkeys(cells,p))
            structures.append(SimpleNamespace(uid=uid,function="farm_field",entrance=(x0,1),destroyed=False))
        skeleton = SimpleNamespace(plan=SimpleNamespace(version=version),parcels=plots,structures=structures)
        physical = SimpleNamespace(field_at=lambda p: owners.get((p.x,p.y)))
        def plant():
            sow_first_rows(state,town,skeleton,physical,self.registry)
        if planted:
            plant()
        return state,town,before,plant

    def test_new_acreage_uses_seed_and_survey_and_preserves_legacy_limit(self):
        counts = []
        for population in (15,32,90,450):
            state,town,before,plant = self.acreage(population)
            count = len(state.crops)
            counts.append(count)
            self.assertEqual(before, count + sum(town.stocks.values()))
            self.assertTrue(all(q > 0 for q in town.stocks.values()))
            self.assertEqual(len(state.soils),count)
            self.assertTrue(all(0 < s.subsoil_water <= s.subsoil_capacity for s in state.soils.values()))
            before = state.to_dict()
            plant()
            self.assertEqual(state.to_dict(),before)
        self.assertGreater(counts[-1],500)
        self.assertGreater(counts[1],200)
        self.assertEqual(counts,sorted(set(counts)))
        poor,_,_,_ = self.acreage(fertility=10)
        self.assertLess(len(poor.crops),counts[-1])
        legacy,_,_,_ = self.acreage(version=18)
        self.assertEqual(len(legacy.crops),32)
        self.assertFalse(any(s.subsoil_water for s in legacy.soils.values()))

    def test_ownership_and_seed_exhaustion_remain_binding(self):
        state,town,_,plant = self.acreage(planted=False)
        town.stocks={"core:beans_seed":3,"core:wheat_seed":50}
        town.property_owners["farm:3"]="player"
        plant()
        self.assertEqual(town.stocks,{"core:beans_seed":1,"core:wheat_seed":50})
        self.assertEqual([p.crop_id for p in state.crops.values()],["core:beans"]*2)
        raw = state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).to_dict(),raw)
        self.assertFalse(validate_sim_state(raw))
        row = next(iter(raw["soils"].values()))
        row["subsoil_water"]=row["subsoil_capacity"]+1
        self.assertTrue(any("deep water" in s for s in validate_sim_state(raw)))
        del row["subsoil_water"],row["subsoil_capacity"]
        self.assertEqual(next(iter(LivingWorldState.from_dict(raw).soils.values())).subsoil_water,0)

    def test_worked_land_keeps_depleted_soil_after_replanting(self):
        from worldseed.systems.cultivation import reap, sow
        state,_,_,_ = self.acreage(planted=False)
        pos = WorldPos(0, 0)
        field = SimpleNamespace(fertility=80, wetness=62)
        crop = self.registry.crops["core:wheat"]
        plot = sow(state, crop, pos, 0, field=field)
        soil = state.soils[pos_key(0,0,0)]
        self.assertEqual((soil.subsoil_water,soil.subsoil_capacity),(186,210))
        soil.subsoil_water = soil.root_water = soil.nitrogen = 0
        plot.mature = True
        reap(state,plot,3)
        sow(state, crop, pos, 100, field=field)
        self.assertEqual((soil.subsoil_water,soil.root_water,soil.nitrogen),(0,0,0))
        self.assertIs(soil,state.soils[pos_key(0,0,0)])

    def test_dry_down_spends_only_finite_water_and_refills_only_from_overflow(self):
        bed = CropPlot("core:wheat",0,0,0,0,moisture=35)
        soil = SoilState(0,0,0,root_water=4,subsoil_water=70,subsoil_capacity=100)
        crop = self.registry.crops[bed.crop_id]
        grow(bed,crop,soil,[0,0],True,True,2,2)
        self.assertEqual((bed.moisture,soil.root_water,soil.subsoil_water),(35,0,66))
        grow(bed,crop,soil,[0]*24,True,True,72,74)
        self.assertEqual((bed.moisture,soil.root_water,soil.subsoil_water),(0,0,0))
        bed.moisture=100
        soil.root_water=35
        grow(bed,crop,soil,[9],True,True,1,75)
        self.assertEqual(soil.subsoil_water,27)

    def test_exact_weather_across_seams_hours_and_overlapping_fronts(self):
        state,_,_,_ = self.acreage(32)
        generator = WorldGenerator(b"v19-wind",self.registry,version=9)
        env = EnvironmentSystem(state,self.registry,b"v19-wind",None,SimpleNamespace(generator=generator))
        env.field_weather.warm(state.crops.values())
        for minute, hours in ((0,1),(12*60,6),(7333,24),(1440*95+660,3)):
            rows = list(env._crop_inputs(minute,hours))
            with patch.object(env.field_weather,"available",return_value=False):
                reference = list(env._crop_inputs(minute,hours))
            self.assertEqual(rows,reference)

    @unittest.skipUnless(sys.platform=="win32" and LIBRARY.is_file(),"optional Blood DLL")
    def test_scale_120_hours_full_state_and_dry_gap_native_parity(self):
        def farm():
            state,_,_,_ = self.acreage()
            env = EnvironmentSystem(state,self.registry,b"field",None)
            env.weather.at=lambda *a: {"temp_delta":0,"rain":0}
            env._crop_temperature=lambda *a:48
            return SimpleNamespace(state=state,environment=env)
        native,python = farm(),farm()
        with terrain_worker() as client, husbandry_batches(native,client,verify=True) as stats:
            for hour in range(1,121):
                for sim in (native,python):
                    sim.environment.hourly_update(hour*60)
                self.assertEqual(native.state.crops,python.state.crops)
                self.assertEqual(native.state.soils,python.state.soils)
            self.assertGreater(sum(p.mature for p in native.state.crops.values()),250)
            for sim in (native,python):
                sim.environment.coarse_advance(7200,13200)
            self.assertEqual(native.state.to_dict(),python.state.to_dict())
        self.assertEqual(stats["errors"]+stats["fallback"],0)
        self.assertEqual(stats["verified"],stats["batches"])
        self.assertGreater(stats["crops"],36)

    def test_shortfall_orders_once_only_on_work_and_preserves_funds(self):
        f = self.base().fixture("farmer","core:field_wheat")
        f.state.trade_routes["road"]=TradeRouteState("road",f.town.uid,"other",80,1,40)
        proc = self.registry.settlement_processes[f.npc.assigned_process_id]
        before = f.town.wealth
        self.assertEqual(f.professions.farm_work_priority(f.npc,f.town,proc,minute=540),1)
        self.assertFalse(f.state.freight_orders)
        for minute in (540,580):
            tasks = f.professions.plan_work(f.npc,f.town,minute)
            self.assertEqual(tasks[0].get("reason"),"seed delivery")
        self.assertEqual(len(f.state.freight_orders),1)
        order=next(iter(f.state.freight_orders.values()))
        self.assertEqual((order.item_id,order.quantity,order.status),("core:wheat_seed",4,"open"))
        self.assertFalse(f.state.crops or f.state.activity_reservations)
        self.assertEqual(before,f.town.wealth+sum(f.town.guild_funds.values()))
        f.town.stocks["core:wheat_seed"]=4
        tasks=f.professions.plan_work(f.npc,f.town,620)
        self.assertTrue(any(t.get("action")=="commerce_buy" for t in tasks))

    def test_multiple_ripe_plants_require_separate_steps_then_one_deposit(self):
        f = self.base().fixture("farmer","core:field_wheat")
        for x,y in f.physical._skeleton.parcels[0].cells:
            f.state.crops[pos_key(x,y,0)] = CropPlot("core:wheat",x,y,0,0,mature=True)
        tasks = f.professions.plan_work(f.npc,f.town,540)
        activities = [t for t in tasks if t.get("action")=="farm_harvest"]
        self.assertEqual(len(activities),4)
        self.assertEqual(len({t["reservation_uid"] for t in activities}),4)
        f.npc.tasks=tasks
        for minute in range(540,1010,5):
            f.ai.tick_update(minute,WorldPos(0,0))
            drops=[x for x in f.state.physical_goods_transfers.values() if x.direction=="deposit"]
            if drops:
                break
        self.assertFalse(f.state.crops)
        self.assertEqual(len(drops),1)
        self.assertGreaterEqual(drops[0].items.get("core:wheat_seed",0),4)
        self.assertGreaterEqual(drops[0].items.get("core:wheat",0),12)

    def test_animal_and_cook_must_each_supply_their_inputs(self):
        for species,product,meal,station,cook in (
                ("core:cow","core:milk","core:town_milk_porridge","core:house_hearth_piece","cook"),
                ("core:chicken","core:egg","core:town_egg_corncake","core:bakery_oven_piece","baker")):
            with self.subTest(species=species):
                f = self.base().fixture("herder","core:livestock_husbandry","core:dev43_livestock_trough_piece")
                pen = f.physical._skeleton.parcels[0]
                pen.purpose, pen.cells = "animal_pen", [(2,1),(1,1)]
                pen.structure_ids, pen.livestock_species_ids = [f.npc.workplace_id],[species]
                uid = f"livestock:{f.town.uid}:{pen.uid}:{species}:0"
                animal=CreatureState(uid,species,1,1,0,21,hunger=50,domestic=True,pen_id=pen.uid,settlement_id=f.town.uid)
                f.state.creatures[uid]=animal
                f.npc.inventory["core:wheat"]=1
                for minute in range(540,840,5):
                    f.ai.tick_update(minute,WorldPos(0,0))
                    if f.home.items.get(product):
                        break
                self.assertEqual(f.home.items.pop(product,0),1)
                self.assertEqual(animal.last_product_day,0)
                self.assertEqual(animal.hunger,15)
                self.assertNotIn("core:wheat", f.npc.inventory)
                kitchen = self.base().fixture(cook,meal,station)
                proc = self.registry.settlement_processes[meal]
                self.assertEqual(proc.inputs[product],1)
                self.assertEqual(proc.inputs,self.registry.recipes[proc.recipe_id].inputs)
                kitchen.npc.inventory.update(proc.inputs)
                for minute in range(540,880,5):
                    kitchen.ai.tick_update(minute,WorldPos(0,0))
                    if kitchen.home.items.get(proc.priority_good):
                        break
                self.assertEqual(kitchen.home.items.get(proc.priority_good),1)
                self.assertNotIn(product,kitchen.npc.inventory)
                self.assertNotIn(product,kitchen.home.items)

    def test_player_can_cook_eggs_and_milk(self):
        state = LivingWorldState()
        kitchen = CookingSystem(state,self.registry,None)
        inv = Inventory({"core:clay_pot":1,"core:egg":1,"core:milk":1})
        success, _, _, uid = kitchen.cook("core:stew",["core:milk","core:egg"],inv,{"core:campfire"},True,120)
        self.assertTrue(success)
        self.assertGreater(state.prepared_meals[uid].protein,0)
        self.assertEqual(inv.items,{"core:clay_pot":1})

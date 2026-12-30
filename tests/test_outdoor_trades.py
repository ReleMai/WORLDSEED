"""Worker movement, consumable inputs and physical outputs across a shift."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests import test_npc_production_economy as production
from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32
from worldseed.systems.ecology import EcologySystem
from worldseed.systems.fishing import FishingSystem
from worldseed.systems.mining_profession import MiningProfessionSystem
from worldseed.systems.resources import FeatureView
from worldseed.systems.spatial_index import CreatureSpatialMap
from worldseed.systems.state import CreatureState, PopulationCohort, CropPlot, LivingWorldState


class OutdoorTradesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = production.NPCProductionEconomyTests
        cls.base.setUpClass()
        cls.registry = cls.base.registry

    def activity(self, f, start=540):
        tasks = f.professions.plan_work(f.npc, f.town, start)
        self.assertTrue(any(t.get("kind") == "activity" for t in tasks), tasks)
        task = next(t for t in tasks if t.get("kind") == "activity")
        row = f.state.activity_reservations[task["reservation_uid"]]
        self.assertTrue(any(t.get("exact") and t.get("physical_path") for t in tasks))
        self.assertFalse(f.professions.complete_activity(f.npc, f.town, task, start))
        f.npc.x, f.npc.y, f.npc.z = row.use_x, row.use_y, row.use_z
        self.assertEqual(f.activities.progress(row.uid, f.npc.uid, start), "active")
        end = start + row.duration_minutes
        self.assertEqual(f.activities.progress(row.uid, f.npc.uid, end), "completed")
        return task, end

    def complete_once(self, f, start=540):
        task, end = self.activity(f, start)
        self.assertTrue(f.professions.complete_activity(f.npc, f.town, task, end))
        after = f.npc.inventory.copy()
        self.assertFalse(f.professions.complete_activity(f.npc, f.town, task, end))
        self.assertEqual(f.npc.inventory, after)
        return task["action"]

    def test_farm_weeds_vermin_and_title_change_mid_walk(self):
        f = self.base().fixture("farmer", "core:field_wheat")
        f.physical.revision = 1
        bed = CropPlot("core:wheat", 8, 8, 0, 0, weeds=38, vermin=3)
        f.state.crops["8,8,0"] = bed
        self.assertEqual(self.complete_once(f), "farm_trap")
        self.assertLess(bed.vermin, 2)
        self.assertEqual(self.complete_once(f, 570), "farm_weed")
        self.assertLess(bed.weeds, 20)
        bed.mature = True
        task, end = self.activity(f, 611)
        f.town.property_owners["farm:1"] = "player"
        self.assertFalse(f.professions.complete_activity(f.npc, f.town, task, end))
        self.assertIs(f.state.crops["8,8,0"], bed)
        self.assertFalse(f.professions._field_cells(f.town))

    def test_farmer_harvest_storage_and_market_trip(self):
        f = self.base().fixture("farmer", "core:field_wheat")
        cash = f.npc.wealth + f.town.wealth
        for x, y in f.physical._skeleton.parcels[0].cells:
            f.state.crops[f"{x},{y},0"] = CropPlot("core:wheat", x, y, 0, 0, mature=True)
        carried = False
        for minute in range(540, 1050, 5):
            f.ai.tick_update(minute, WorldPos(0,0))
            carried |= bool(f.npc.inventory.get("core:wheat"))
            if f.town.stocks.get("core:wheat"):
                break
        self.assertTrue(carried)
        self.assertGreater(f.town.stocks.get("core:wheat", 0), 0)
        self.assertTrue(any(r.direction == "deposit" and r.items.get("core:wheat")
                            for r in f.state.physical_goods_transfers.values()))
        self.assertTrue(any(r.kind == "npc_output_sale" for r in f.state.market_transactions.values()))
        self.assertEqual(f.npc.wealth + f.town.wealth, cash)

    def test_shepherd_consumes_feed_and_collects_once_per_day(self):
        f = self.base().fixture("herder", "core:livestock_husbandry", "core:dev43_livestock_trough_piece")
        pen = f.physical._skeleton.parcels[0]
        pen.purpose, pen.cells = "animal_pen", [(2,1),(1,1)]
        pen.structure_ids, pen.livestock_species_ids = [f.npc.workplace_id], ["core:sheep"]
        uid = f"livestock:{f.town.uid}:{pen.uid}:core:sheep:0"
        sheep = CreatureState(uid, "core:sheep", 1,1,0,21, hunger=40, domestic=True,
                              pen_id=pen.uid, settlement_id=f.town.uid)
        f.state.creatures[uid] = sheep
        f.npc.inventory = {"core:wheat":2}
        self.complete_once(f)
        self.assertEqual(sheep.hunger, 5)
        self.assertEqual(f.npc.inventory.pop("core:sheep_wool_locks"), 1)
        self.assertEqual(LivingWorldState.from_dict(f.state.to_dict()).creatures[uid].last_product_day, 0)
        self.complete_once(f, 640)
        self.assertEqual(f.npc.inventory, {"core:wheat":1})

    def test_farmer_uses_otherwise_idle_shift_for_pen_round(self):
        f = self.base().fixture("farmer", "core:field_wheat", "core:dev43_livestock_trough_piece")
        pen = f.physical._skeleton.parcels[0]
        pen.purpose, pen.cells = "animal_pen", [(2,1),(1,1)]
        pen.structure_ids, pen.livestock_species_ids = [f.npc.workplace_id], ["core:sheep"]
        uid = f"livestock:{f.town.uid}:{pen.uid}:core:sheep:0"
        animal = CreatureState(uid, "core:sheep", 1,1,0,21, hunger=40, domestic=True,
                               pen_id=pen.uid, settlement_id=f.town.uid)
        f.state.creatures[uid] = animal
        f.home.items["core:wheat"] = 1
        for minute in range(540, 940, 5):
            f.ai.tick_update(minute, WorldPos(0,0))
            if f.home.items.get("core:sheep_wool_locks"):
                break
        self.assertEqual(animal.hunger, 5)
        self.assertEqual(f.home.items, {"core:sheep_wool_locks":1})
        self.assertFalse(f.npc.inventory.get("core:wheat"))

    def test_fisher_draws_down_local_species_without_player_credit(self):
        f = self.base().fixture("fisher", "core:fishing_catch")
        f.professions.fishing = FishingSystem(f.state, self.registry, b"fish", f.world)
        spot = SimpleNamespace(uid="test", habitat="river", temperature=15000,
                               structure="riffle", depth="shallow", productivity=90)
        f.professions.fishing.prepared_region_at = lambda pos: spot if pos == WorldPos(1,0) else None
        f.npc.inventory = {"core:fishing_spear":1}
        f.npc.equipment["hand"] = "core:fishing_spear"
        with patch.object(PCG32, "randbelow", return_value=0):
            self.complete_once(f)
        self.assertEqual(sum(f.state.fishing_pressure.values()), 2)
        self.assertEqual(sum(f.npc.inventory.get(r.item_id, 0) for r in self.registry.fish.values()), 1)
        self.assertFalse(f.town.stocks)

    def test_hunter_respects_wounds_and_cohort(self):
        f = self.base().fixture("hunter", "core:hunting")
        f.professions.ecology = EcologySystem(f.state, self.registry, b"hunt", f.world)
        rabbit = self.registry.species["core:rabbit"]
        herd = PopulationCohort("herd",0,0,rabbit.id,7)
        f.state.cohorts[herd.key] = herd
        animal = CreatureState("wild",rabbit.id,3,0,0,rabbit.max_hp, cohort_key=herd.key)
        f.state.creatures = CreatureSpatialMap({animal.uid:animal})
        animal.hp -= 1
        self.assertFalse(f.professions.plan_work(f.npc,f.town,520))
        animal.hp += 1
        with patch("worldseed.systems.outdoor_trades.hash_u64", return_value=0):
            self.complete_once(f)
        self.assertNotIn(animal.uid, f.state.creatures)
        self.assertEqual(herd.count, 6)
        self.assertEqual(f.npc.inventory, dict(rabbit.carcass))

    def test_healer_depletes_real_patch(self):
        f = self.base().fixture("healer", "core:herbalism")
        f.professions.resources.prepared_feature_at = lambda p, m: (
            FeatureView("core:yarrow_patch", "mature") if p == WorldPos(0,0) else None)
        self.complete_once(f)
        self.assertIn("0,0,0", f.state.resource_depletion)
        self.assertGreater(f.npc.inventory["core:medicinal_herb"], 0)

    def test_clay_comes_from_surface_bank_and_not_a_cave(self):
        f = self.base().fixture("miner", "core:clay_gathering")
        mine = MiningProfessionSystem(f.state,self.registry,b"clay",f.world,f.physical,f.activities,f.goods)
        self.assertFalse(mine.supports_physical_work(f.npc,f.town))
        f.professions.resources.prepared_feature_at = lambda p, m: (
            FeatureView("core:clay_bank", "mature") if p == WorldPos(0,1) else None)
        self.assertEqual(self.complete_once(f), "dig_clay")
        self.assertIn("0,1,0", f.state.resource_depletion)
        self.assertIn(f.npc.inventory["core:clay_lump"], range(1,4))

    def test_shed_and_writing_desk_processes_use_real_inputs(self):
        for role, process, station in (("farmer","core:seed_saving","core:farm_shed_piece"),
                                        ("scholar","core:parchment_making","core:scribe_desk_piece")):
            with self.subTest(process=process):
                f = self.base().fixture(role,process,station)
                work = self.registry.settlement_processes[process]
                f.npc.inventory.update(work.inputs)
                if work.knowledge:
                    self.assertFalse(f.professions.supports_physical_work(f.npc,f.town))
                    f.town.knowledge.append(work.knowledge)
                self.assertEqual(self.complete_once(f), role + "_work")
                self.assertEqual(f.npc.inventory, dict(work.outputs))

    def test_registered_orders_have_a_profession_or_cave_handler(self):
        jobs = self.base().fixture().professions
        outside = {p.id for p in self.registry.settlement_processes.values() if not jobs._supports_process(p)}
        self.assertEqual(outside, {"core:quarrying","core:iron_mining","core:coal_mining"})

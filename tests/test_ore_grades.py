"""Physical extraction, assay custody and furnace effects through live game APIs."""
from itertools import product
from types import SimpleNamespace
import sys
import unittest

from tests import test_blood_cargo as cargo, test_phase4_miners as miners
from tests import test_property_and_meals as property_tests, test_workplace_logistics as stores
from tests import test_dev70_workshops as workshops, test_blood_fleets as fleets
from tools.blood_terrain.industry import industry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.app import _inventory_ui_data
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory, Position
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import BuyCommand, CargoCommand, GatherCommand, ReadyWeaponCommand, SellCommand
from worldseed.systems import hauling, industry, meal_quality as grades, ore_quality as ore
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.economy import EconomySystem
from worldseed.systems.metallurgy import MetallurgySystem
from worldseed.systems.state import LivingWorldState, StructureInstance, pos_key
from worldseed.ui import cargo_menu, item_inspection, screens

IRON = "core:iron_ore"
COPPER = "core:copper_ore"
BLOOM = "core:iron_bloom"
INGOT = "core:copper_ingot"
DLL = sys.platform == "win32" and LIBRARY.is_file()


class OreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        miners.Phase4MinerProfessionTests.setUpClass()
        workshops.LocalLaborTests.setUpClass()
        cls.registry = miners.Phase4MinerProfessionTests.registry

    def test_assay_depends_on_face_depth_worker_and_water(self):
        face = WorldPos(13, -42, -4)
        grade = ore.assay(None, b"o", face, IRON, 4, 0)
        self.assertEqual(grade, ore.assay(None, b"o", face, IRON, 4, 0))
        self.assertLess(ore.assay(None, b"o", face, IRON, 4, 200), grade)
        self.assertGreater(ore.assay(None, b"o", face, IRON, 9, 0), grade)
        rows = [0, 30, 0, 3, 0, 0, 0, 0, 30, 12, 3, 0, 0, 0]
        result = industry.ore(2, rows)
        self.assertEqual(result[4] - result[0], 24)

    def charges(self, item, pair):
        state = LivingWorldState(player_knowledge=["tech:smelting"])
        metal = MetallurgySystem(state, self.registry, b"heat")
        work = CraftingSystem(state, self.registry, metallurgy=metal)
        ore_id = IRON if item == BLOOM else COPPER
        pack = Inventory(dict(self.registry.recipes[item].inputs))
        for quality in pair:
            grades.mark(state, "player", ore_id, 1, quality)
        return state, metal, work, pack

    def smelt(self, item, pair):
        state, metal, work, pack = self.charges(item, pair)
        ok, message, _ = work.craft(item, pack, {"core:forge"}, 40)
        self.assertTrue(ok, message)
        self.assertEqual(pack.items, {item: 1})
        self.assertFalse(state.meal_grades)
        batch, = metal.batches()
        return batch

    def test_furnace_uses_only_spent_units_for_copper_and_iron(self):
        for metal in (BLOOM, INGOT):
            with self.subTest(metal=metal):
                lean = self.smelt(metal, [15, 20])
                rich = self.smelt(metal, [98, 95])
                legacy = self.smelt(metal, [])
                mixed = self.smelt(metal, [82, 18])
                self.assertLess(lean.purity, legacy.purity)
                self.assertLess(lean.quality, legacy.quality)
                self.assertGreater(rich.purity, legacy.purity)
                self.assertGreater(rich.quality, legacy.quality)
                self.assertEqual((legacy.purity, legacy.quality), (mixed.purity, mixed.quality))
                self.assertIn("ore q50", mixed.treatments)
                self.assertIn("ore q65", self.smelt(metal, [80]).treatments)

    def test_rough_stock_follows_refining_then_reserved_project_through_reload(self):
        state, metal, work, pack = self.charges(INGOT, [79, 20])
        hammer = next(i for i in self.registry.items.values() if i.quality("hammer") and not i.equip_slot)
        pack.add(hammer.id, 1)
        if hammer.weapon_damage:
            state.player_readied_weapon = hammer.id
        else:
            state.player_held_tool = hammer.id
        ok, message, _ = work.craft("core:craft_copper_granules", pack, set(), 1)
        self.assertTrue(ok, message)
        self.assertEqual(grades.next_grade(state, "player", COPPER), 20)
        granules = "core:copper_granules"
        self.assertEqual(list(grades.portions(state, "player", granules, 2)), [(79, 2)])
        recipe = "core:craft_smelt_selected_copper_granules"
        ok, message, _ = work.craft(recipe, pack, {"core:forge"}, 2, reserve_minutes=30)
        self.assertTrue(ok, message)
        self.assertIsNone(grades.next_grade(state, "player", granules))
        self.assertEqual(grades.next_grade(state, "work:" + recipe, granules), 79)
        state = LivingWorldState.from_dict(state.to_dict())
        state.player_unfinished_crafts[recipe]["spent"] = 30
        metal = MetallurgySystem(state, self.registry, b"heat")
        work = CraftingSystem(state, self.registry, metallurgy=metal)
        ok, message, _ = work.finish_project(recipe, pack, 50)
        self.assertTrue(ok, message)
        self.assertIn("ore q79", metal.batches()[0].treatments)
        self.assertEqual(state.meal_grades, {"player": {COPPER: {"20": 1}}})

    def player_vein(self, sim):
        actor = sim.player_id
        x = next(x for x in range(64) if hash_u64(sim.seed, "ore-boulder", x, 0, -1) % 2 == 0)
        face = WorldPos(x, 0, -1)
        sim.entities.get(actor, Position).value = face.moved(-1, 0)
        sim.world.set_terrain(sim.player_pos, "core:cave_floor")
        sim.world.set_terrain(face, "core:iron_vein")
        sim._discover(sim.player_pos)
        pack = sim.entities.get(actor, Inventory)
        pack.add("core:steel_pick", 1)
        sim.execute(ReadyWeaponCommand(actor, "core:steel_pick"))
        sim.execute(GatherCommand(actor, 1, 0))
        s = sim.state
        rock, = s.cargo.values()
        q = grades.next_grade(s, "player", IRON)
        self.assertTrue(q)
        self.assertEqual(list(grades.portions(s, rock.uid, IRON, 99)), [(q, rock.items[IRON])])
        self.assertIn(f"q{q}", cargo_menu._contents(sim, rock))
        self.assertEqual(sim.world.tile_at(face).terrain_id, "core:cave_floor")
        self.assertEqual(hauling.operate(sim, CargoCommand(actor, "crush", rock.uid))[0], 0)
        p = sim.player_pos.moved(-1, 0)
        s.structures[pos_key(p.x, p.y, p.z)] = StructureInstance("core:ore_crusher", p.x, p.y, p.z)
        recovered = rock.items[IRON]+2
        sim.execute(CargoCommand(actor, "crush", rock.uid))
        self.assertEqual(pack.count(IRON), 3+recovered)
        self.assertNotIn(rock.uid, s.meal_grades)
        self.assertFalse(s.cargo)
        self.assertEqual(grades.next_grade(s, "player", IRON), min(100, q+12))
        self.assertEqual(sum(n for _, n in grades.portions(s, "player", IRON, 99)), recovered+1)
        self.assertFalse(grades.validate(s.to_dict(), pack.items))
        s.player_knowledge.append("tech:smelting")
        pack.add("core:coal", 2)
        ok, message, _ = sim.crafting.craft(BLOOM, pack, {"core:forge"}, 200)
        self.assertTrue(ok, message)
        self.assertIn(f"ore q{min(100, q+12)}", sim.metallurgy.batches()[0].treatments)
        return pack.items

    def test_player_extracts_crushes_and_smelts_the_same_ore(self):
        self.player_vein(cargo.HandTests.make(self,mining=True))

    def test_chipping_then_packing_mixed_grades_and_read_only_ui(self):
        sim = cargo.HandTests.make(self,mining=True)
        state, actor = sim.state, sim.player_id
        inv = sim.entities.get(actor, Inventory)
        hauling.bulky_yield(sim, "boulder", IRON, 3, sim.player_pos, grade=38)
        rock, = state.cargo.values()
        sim.execute(ReadyWeaponCommand(actor, "core:sledgehammer"))
        self.assertEqual(hauling.operate(sim, CargoCommand(actor, "chip", rock.uid))[0], 9)
        self.assertEqual(list(grades.portions(state, "player", IRON, 90)), [(38, 3)])
        self.assertEqual(inv.count(IRON), 5)
        grades.mark(state, "player", IRON, 2, 83)
        before = state.to_dict()
        row = _inventory_ui_data(self.registry, inv, sim)["items"][IRON]
        self.assertEqual(row["quality"], 83)
        self.assertEqual(item_inspection.grade(row)[0], "Rich")
        self.assertIn("q38", " ".join(row["detail_lines"]))
        self.assertIn("q83", screens.item_detail_screen(self.registry, sim, inv, IRON))
        self.assertIn("q83", screens.inventory_screen(self.registry, inv, sim=sim))
        self.assertEqual(before, state.to_dict())
        sim.execute(CargoCommand(actor, "build", "crate"))
        crate, = state.cargo.values()
        sim.execute(CargoCommand(actor, "pack", crate.uid, item=IRON, count=3))
        self.assertEqual(list(grades.portions(state, crate.uid, IRON, 3)), [(83, 2), (38, 1)])
        self.assertEqual(grades.validate(state.to_dict(), inv.items), [])
        restored = LivingWorldState.from_dict(state.to_dict())
        self.assertEqual(restored.meal_grades, state.meal_grades)
        sim.execute(CargoCommand(actor, "unpack", crate.uid, item=IRON, count=3))
        self.assertFalse(crate.items)
        self.assertNotIn(crate.uid, state.meal_grades)
        self.assertEqual(inv.count(IRON), 5)
        self.assertEqual(list(grades.portions(state, "player", IRON, 90)), [(83, 2), (38, 3)])

    def test_sqlite_grade_ceiling_resale_value_and_missing_holders(self):
        property_tests.PropertyTests.setUp(self)
        state = self.sim.state
        self.town.stocks[IRON] = 3
        self.town.wealth = 500
        grades.mark(state, self.town.uid, IRON, 1, 95)
        grades.mark(state, self.town.uid, IRON, 1, 27)
        self.assertEqual(grades.quote(state, self.town.uid, IRON, 3, 10), 33)
        self.sim._buy(BuyCommand(1, self.town.uid, IRON, 2))
        self.sim._sell(SellCommand(1, self.town.uid, IRON))
        self.assertEqual(grades.next_grade(state, "player", IRON), 27)
        self.assertEqual(grades.next_grade(state, self.town.uid, IRON), 95)
        def save():
            self.db.save_state(turn=1, tile_deltas={}, player_id=1, position=self.sim.player_pos,
                               inventory=self.pack.items, sim_state=state.to_dict())
            return self.db.verify()
        self.assertFalse(save())
        grades.mark(state, "player", IRON, 1, 84)
        self.assertIn("ore grade count exceeds inventory: player core:iron_ore", save())
        raw = state.to_dict()
        raw["meal_grades"]["missing"] = {IRON: {"42": 1}}
        self.assertIn("unknown ore grade holder: missing", validate_sim_state(raw))
        with self.assertRaisesRegex(ValueError, "unknown ore grade holder"):
            LivingWorldState.from_dict(raw)
        del raw["meal_grades"]
        self.assertFalse(LivingWorldState.from_dict(raw).meal_grades)

    def miner(self):
        state, town, npc, world, _, _, goods, mining = miners.Phase4MinerProfessionTests.fixture(self)
        economy = EconomySystem(state, self.registry, b"ore", stores.NullHistory())
        mining.commerce = SimpleNamespace(economy=economy, plan_surplus=lambda *a: [], after_deposit=lambda *a: None)
        return SimpleNamespace(state=state, town=town, npc=npc, world=world, goods=goods,
                               mining=mining, economy=economy)

    def deliver_ore(self, f):
        f.mining.plan_work(f.npc, f.town, 600)
        trip, = f.state.mining_trips.values()
        f.npc.x, f.npc.y, f.npc.z = trip.stand_x, trip.stand_y, trip.target_z
        self.assertTrue(f.mining.complete_extract(f.npc, trip.uid, 640))
        q = trip.metadata["ore_grade"]
        self.assertEqual(grades.next_grade(f.state, f.npc.uid, IRON), q)
        store = next(c for c in f.state.containers.values() if c.uid == trip.storage_uid)
        f.npc.x, f.npc.y, f.npc.z = store.x, store.y, store.z
        self.assertTrue(f.mining.deposit(f.npc, f.town, trip.uid, store.uid, 700))
        holder = "container:"+store.uid
        self.assertEqual(list(grades.portions(f.state, holder, IRON, 99)), [(q, trip.delivered_quantity)])
        self.assertNotIn(f.npc.uid, f.state.meal_grades)
        self.assertTrue(f.goods.withdraw(f.npc, store, 701, items={IRON: 1}))
        self.assertEqual(grades.next_grade(f.state, f.npc.uid, IRON), q)
        self.assertFalse(grades.validate(f.state.to_dict()))

    def test_named_miner_deposits_and_withdraws_at_the_ore_bin(self):
        self.deliver_ore(self.miner())

    def test_ship_cargo_grade_custody_through_storm_and_delivery(self):
        sim = fleets.market(self.registry)
        state = sim.state
        grades.mark(state, "A", IRON, 2, 87)
        grades.mark(state, "A", IRON, 4, 33)
        ship = fleets.start(sim)
        self.assertGreaterEqual(ship.goods[IRON], 6)
        self.assertEqual(list(grades.portions(state, ship.uid, IRON, 6)), [(87, 2), (33, 4)])
        self.assertNotIn("A", state.meal_grades)
        sim.storm = 55
        sim.economy.process_caravans(60)
        self.assertTrue(ship.held)
        self.assertEqual(LivingWorldState.from_dict(state.to_dict()).meal_grades, state.meal_grades)
        sim.storm = 0
        sim.economy.process_caravans(300)
        self.assertEqual(list(grades.portions(state, "C", IRON, 6)), [(87, 2), (33, 4)])
        self.assertNotIn(ship.uid, state.meal_grades)
        self.assertFalse(grades.validate(state.to_dict()))

    def test_workplace_buffer_creates_one_real_graded_metal_batch(self):
        items = {IRON: 2, "core:coal": 1}
        state, town, npc, store, econ, _, proc = stores.WorkplaceLogisticsTests.fixture(self, items=items)
        holder = "container:" + store.uid
        grades.mark(state, holder, IRON, 2, 95)
        self.assertEqual(econ._run_process(town, proc, proc.workers, 1, 1440), 1)
        self.assertFalse(state.meal_grades)
        batch, = state.metal_batches.values()
        self.assertEqual(batch.owner, holder)
        self.assertIn("ore q95", batch.treatments)
        self.assertEqual(store.items, {BLOOM: 1})
        self.assertEqual(LivingWorldState.from_dict(state.to_dict()).metal_batches, state.metal_batches)

    def test_aggregate_processing_makes_batches_only_for_the_assayed_charges(self):
        for physical in (True, False):
            stocks = {IRON: 10, "core:coal": 5}
            state, town, _, _, econ, _, proc = stores.WorkplaceLogisticsTests.fixture(self, stocks=stocks)
            state.labor_reservations.clear()
            if not physical:
                econ.attach_workplace_logistics(None)
            grades.mark(state, town.uid, IRON, 3, 90)
            self.assertEqual(econ._run_process(town, proc, proc.workers*5, 1, 1440), 5)
            self.assertEqual(town.stocks[BLOOM], 5)
            self.assertFalse(state.meal_grades)
            self.assertEqual(len(state.metal_batches), 2)
            # Three rich pieces plus one generic piece supply two heats.
            for batch in state.metal_batches.values():
                self.assertIn("ore q80", batch.treatments)
                self.assertEqual(batch.owner, town.uid)
            ore.consume_metal(state, town.uid, {BLOOM: 4})
            self.assertFalse(state.metal_batches)

    def test_named_smith_uses_real_store_ore_and_sells_the_bloom(self):
        f = workshops.LocalLaborTests().fixture("smith", "core:forge_piece")
        f.town.population = 82
        f.town.knowledge = ["tech:smelting"]
        f.home.items = {IRON: 2, "core:coal": 1}
        grades.mark(f.state, "container:"+f.home.uid, IRON, 2, 82)
        f.economy.ensure_work_assignments(f.town, 600)
        for minute in range(600, 900):
            f.ai.tick_update(minute, WorldPos(0, 0))
            if f.town.stocks.get(BLOOM):
                break
        self.assertEqual(f.town.stocks.get(BLOOM), 1)
        batch, = f.state.metal_batches.values()
        self.assertIn("ore q82", batch.treatments)
        self.assertEqual(batch.owner, f.town.uid)
        self.assertFalse(f.state.meal_grades)

    @unittest.skipUnless(DLL, "optional Blood DLL unavailable")
    def test_blood_matrix_and_full_player_and_miner_state(self):
        rows = []
        for row in product(range(5), (0, 1, 39, 40, 50, 70, 89, 90, 100), (0, 12),
                           (0, 3, 10), (0, 126, 255), (0, 70, 100), (0, 3, 12)):
            rows.extend(row)
        count = len(rows)//7
        self.assertEqual(count, 7290)
        a, b = self.miner(), self.miner()
        self.deliver_ore(a)
        first, second = cargo.HandTests.make(self,mining=True), cargo.HandTests.make(self,mining=True)
        pack = self.player_vein(first)
        with terrain_worker() as worker:
            with industry_batches(b, worker, verify=True) as stats:
                self.assertEqual(industry.ore(count, rows), b.economy.industry.ore(count, rows))
                self.deliver_ore(b)
            self.assertEqual((stats["ore"], stats["errors"], stats["fallback"]), (2, 0, 0))
            with industry_batches(second, worker, verify=True) as live:
                self.assertEqual(pack, self.player_vein(second))
            self.assertGreaterEqual(live["ore"], 3)
            self.assertEqual((live["errors"], live["fallback"]), (0, 0))
            self.assertEqual(live["verified"], live["batches"])
        self.assertEqual(a.state.to_dict(), b.state.to_dict())
        self.assertEqual(first.state.to_dict(), second.state.to_dict())

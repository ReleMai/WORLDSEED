"""Physical village expansion preserves generated plans and pays for every addition."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import test_physical_property_crime_profile as villages
from tools.audit_settlement_layouts import inspect_skeleton
from worldseed.config import DATA_DIR, SETTLEMENT_PLAN_VERSION
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.ai import NPCSystem
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.property_intrusion import PropertySecuritySystem, PropertyStorageSystem
from worldseed.systems.settlement_growth import (
    COST, CREW, MATERIALS, MAX_LOTS, develop_town, valid_development,
)
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner, lodging_capacity
from worldseed.systems.settlements import SettlementLifecycleSystem
from worldseed.systems.spatial_index import CreatureSpatialMap, SpatialObjectMap
from worldseed.systems.state import CarcassState, FactionState, LivingWorldState, SettlementState

MONTH = 30 * 1440


class PhysicalGrowthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def village(self, *, version=None):
        fixture = villages.PhysicalPropertyCrimeProfileTests()
        fixture.registry = self.registry
        state, town, physical, binder, civics, economy, history = fixture._fixture(version=version)
        physical.world.tile_at = lambda pos: SimpleNamespace(terrain=SimpleNamespace(passable=True))
        seed = physical.world.generator.world_seed
        state.factions[town.faction_id] = FactionState(town.faction_id, "River", town.culture_id)
        planner = physical.skeleton_planner
        planner.settlements = state.settlements
        state.creatures = CreatureSpatialMap(state.creatures)
        for attr in ("structures", "crops", "ground_piles", "containers", "carcasses",
                     "fires", "animal_homes", "fluids"):
            setattr(state, attr, SpatialObjectMap(getattr(state, attr)))
        sim = SimpleNamespace(
            state=state, settlement_planner=planner, settlement_physicalization=physical,
            settlement_population=binder, civics=civics, economy=economy, history=history,
            property_storage=PropertyStorageSystem(state, self.registry, seed, physical, civics),
            property_security=PropertySecuritySystem(state, self.registry, seed, physical, civics),
            households=HouseholdEconomySystem(state, seed, self.registry, economy),
            npcs=NPCSystem(state, seed, history, physical.world),
            player_pos=WorldPos(town.x, town.y, 0),
        )
        binder.reconcile_active([town])
        sim.property_storage.sync_active()
        sim.property_security.sync_active()
        sim.households.sync(town.uid)
        town.wealth = 500
        town.stocks.update({"core:wood": 80, "core:stone": 45, "core:wheat": 500})
        town.labor_pool["general"] = 20
        town.population = town.housing_capacity
        return sim, town, physical

    @staticmethod
    def totals(sim, town):
        # Newly commissioned storage can receive real market supplies.
        inventories = [town.stocks]
        inventories += [row.items for row in sim.state.containers.values()]
        inventories += [row.items for row in sim.state.ground_piles.values()]
        inventories += [npc.inventory for npc in sim.state.npcs.values()]
        return {item: sum(inv.get(item, 0) for inv in inventories)
                for item in (*MATERIALS, "core:wheat")}

    def test_prior_frontier_plan_can_build_and_retain_its_version(self):
        with patch("worldseed.systems.settlement_planner.SETTLEMENT_PLAN_VERSION", 16):
            sim, town, physical = self.village()
            self.assertEqual(16, physical.skeleton_for(town.uid).plan.version)
            self.assertTrue(develop_town(sim, town, MONTH))
            restored = LivingWorldState.from_dict(sim.state.to_dict()).settlements[town.uid]
            self.assertEqual(16, restored.development[0]["plan"]["version"])
            self.assertTrue(valid_development(restored.development, town.uid))

    def test_charter_infill_keeps_existing_plan_roads_and_version(self):
        for version in range(21, SETTLEMENT_PLAN_VERSION + 1):
            with self.subTest(version=version):
                sim, town, physical = self.village(version=version)
                self.assertTrue(develop_town(sim, town, MONTH))
                plan = physical.skeleton_for(town.uid)
                self.assertEqual(plan.plan.version, version)
                self.assertEqual([], inspect_skeleton(physical.world, self.registry, plan))
                self.assertEqual(plan.fingerprint, sim.settlement_planner.read_prepared(town.uid).fingerprint)
                row, = town.development
                self.assertEqual(row["plan"]["version"], version)
                self.assertTrue(valid_development([dict(row, base_population=1200)], town.uid))
                self.assertFalse(valid_development([dict(row, base_population=1201)], town.uid))

    def test_infill_costs_access_capacity_and_monthly_limit(self):
        sim, town, physical = self.village()
        for month in range(1, MAX_LOTS + 1):
            before = physical.skeleton_for(town.uid)
            town.population = before.plan.housing_capacity
            stocks = self.totals(sim, town)
            cash, workers = town.wealth, town.labor_pool["general"]
            self.assertTrue(develop_town(sim, town, month * MONTH))
            after = physical.skeleton_for(town.uid)
            added = after.structures[-1]
            lot = after.parcels[-1]
            self.assertEqual(added.function, "residence")
            self.assertEqual(after.plan.structure_site_ids, before.plan.structure_site_ids + [added.uid])
            self.assertEqual(after.plan.parcel_ids, before.plan.parcel_ids + [lot.uid])
            self.assertFalse(set(lot.cells).intersection(p for r in before.parcels for p in r.cells))
            self.assertIn(lot.access_road_id, after.plan.road_segment_ids)
            self.assertEqual(physical.shell_at(WorldPos(*added.entrance, 0)).uid, added.uid)
            frontage = physical.frontage_for(added.uid)
            self.assertIsNotNone(frontage)
            self.assertTrue(physical.passable(frontage, True))
            self.assertTrue(physical.cell_at(frontage).road_ids)
            rooms = [r for r in after.rooms if r.structure_plan_id == added.uid]
            beds = lodging_capacity(added, rooms)
            self.assertGreaterEqual(beds, 4)
            self.assertEqual(town.housing_capacity, before.plan.housing_capacity + beds)
            self.assertEqual(sim.state.properties[added.uid].capacity, beds)
            self.assertEqual(town.housing_capacity, sum(
                prop.capacity for prop in sim.state.properties.values() if prop.kind == "home"))
            self.assertTrue(any(c.property_id == added.uid for c in sim.state.containers.values()))
            self.assertEqual(town.buildings["residence"], sum(
                s.function == "residence" for s in after.structures))
            town.population = town.housing_capacity
            self.assertFalse(develop_town(sim, town, (month + 1) * MONTH - 1))
            self.assertEqual(town.wealth, cash - COST)
            self.assertEqual(town.labor_pool["general"], workers - CREW)
            self.assertEqual(town.unemployment, workers - CREW)
            self.assertEqual(self.totals(sim, town), {
                item: count - MATERIALS.get(item, 0) for item, count in stocks.items()})
            self.assertGreaterEqual(min(town.stocks.values()), 0)
        self.assertFalse(develop_town(sim, town, (MAX_LOTS + 1) * MONTH))
        self.assertEqual(MAX_LOTS, len(town.development))
        self.assertEqual(MAX_LOTS, sum(args[0] == "construction" for args, _ in sim.history.rows))
        self.assertTrue(valid_development(town.development))
        self.assertEqual([], inspect_skeleton(physical.world, self.registry, after))

    def test_partial_masonry_quote_and_supply_shortfall(self):
        sim, town, _ = self.village()
        town.population = town.housing_capacity - 4
        town.stocks["core:stone"] = 2
        town.stocks["core:dressed_stone"] = 1
        before = sim.state.to_dict()
        self.assertFalse(develop_town(sim, town, MONTH))
        self.assertEqual(before, sim.state.to_dict())
        town.stocks["core:dressed_stone"] = 2
        self.assertTrue(develop_town(sim, town, MONTH))
        self.assertEqual(town.stocks["core:stone"], 0)
        self.assertEqual(town.stocks["core:dressed_stone"], 0)
        self.assertEqual(town.budget["construction"], COST)
        self.assertEqual(town.budget["balance"], -COST)
        history = sim.history.rows[-1][0][1]
        self.assertIn("2 dressed stone", history)
        self.assertIn("2 stone", history)

    def test_each_property_pays_one_staggered_annual_upkeep(self):
        sim, town, _ = self.village()
        expected = sum(max(1, prop.value // 80) for prop in sim.state.properties.values()
                       if prop.condition > 0)
        paid = []
        for month in range(1, 5):
            opening = town.wealth
            sim.civics.monthly_update(month * MONTH)
            budget = town.budget
            self.assertEqual(town.wealth - opening, budget["balance"])
            self.assertEqual(budget["balance"], budget["tax_income"] + budget["rent_income"]
                             - budget["guard_wages"] - budget["maintenance"])
            self.assertLessEqual(budget["rent_income"], budget["rent_flow"])
            paid.append(budget["maintenance"])
        self.assertEqual(expected, sum(paid))
        self.assertLess(max(paid), expected)

    def test_repeat_and_occupied_lot(self):
        def first_lot(player=None):
            sim, town, physical = self.village()
            if player:
                sim.player_pos = player
            self.assertTrue(develop_town(sim, town, MONTH))
            return town.development, physical.skeleton_for(town.uid).fingerprint

        rows, fingerprint = first_lot()
        self.assertEqual((rows, fingerprint), first_lot())
        cell = rows[0]["parcels"][0]["cells"][0]
        alternative, changed = first_lot(WorldPos(*cell, 0))
        self.assertNotIn(cell, alternative[0]["parcels"][0]["cells"])
        self.assertNotEqual(fingerprint, changed)
        sim, town, _ = self.village()
        carcass = CarcassState("carcass:1", "core:deer", *cell, 0, 0)
        sim.state.carcasses[carcass.uid] = carcass
        self.assertTrue(develop_town(sim, town, MONTH))
        self.assertNotIn(cell, town.development[0]["parcels"][0]["cells"])
        self.assertIs(sim.state.carcasses[carcass.uid], carcass)

    def test_no_charge_without_need_resources_or_legal_space(self):
        sim, town, physical = self.village()
        original = physical.skeleton_for(town.uid)
        before = sim.state.to_dict()
        cases = ({"population": 11}, {"population": town.housing_capacity - 5},
                 {"wealth": 2 * COST - 1}, {"food_stress": 25}, {"labor_pool": {}},
                 {"labor_pool": {"general": CREW - 1}}, {"stocks": {}},
                 *({"stocks": {**town.stocks, item: count - 1}}
                   for item, count in MATERIALS.items()),
                 {"stocks": dict(MATERIALS)})
        with patch("worldseed.systems.settlement_growth._find_lot", side_effect=AssertionError):
            for case in cases:
                key, value = next(iter(case.items()))
                with self.subTest(key=key), patch.object(town, key, value):
                    self.assertFalse(develop_town(sim, town, MONTH))
        with patch.object(sim.settlement_planner, "_legal", return_value=False) as check:
            self.assertFalse(develop_town(sim, town, MONTH))
            self.assertGreater(check.call_count, 0)
            self.assertLessEqual(check.call_count, 24 * 49)
        with patch.object(physical, "skeleton_for", return_value=None):
            self.assertFalse(develop_town(sim, town, MONTH))
        self.assertIs(physical.skeleton_for(town.uid), original)
        self.assertEqual(before, sim.state.to_dict())

    def test_bakery_needs_repeated_shortage_and_no_working_bakery(self):
        sim, town, physical = self.village()
        town.population = town.housing_capacity - 5
        base = physical.skeleton_for(town.uid)
        ovens = [s for s in base.structures if s.function == "bakery"]
        self.assertGreaterEqual(len(ovens), 2)
        history = [[day * 1440, 12, 0] for day in range(1, 8)]
        town.market_history["core:bread"] = history
        self.assertFalse(develop_town(sim, town, MONTH))
        # Larger charter towns have several bakers. Losing the first one
        # cannot justify another oven while a different bakery still works.
        for oven in ovens[:-1]:
            oven.destroyed = True
            self.assertFalse(develop_town(sim, town, MONTH))
        ovens[-1].destroyed = True
        history[0][-1] = 3
        self.assertFalse(develop_town(sim, town, MONTH))
        history[0][-1] = 1
        with patch.object(town, "resource_specializations", []):
            self.assertFalse(develop_town(sim, town, MONTH))
        self.assertTrue(develop_town(sim, town, MONTH))
        after = physical.skeleton_for(town.uid)
        added = after.structures[-1]
        self.assertEqual(added.function, "bakery")
        self.assertTrue(added.workplace_role)
        self.assertTrue(any(p.structure_plan_id == added.uid and "bakery_oven" in p.piece_id
                            for p in after.pieces))
        self.assertTrue(physical.cell_at(physical.frontage_for(added.uid)).road_ids)
        self.assertEqual(after.plan.housing_capacity, base.plan.housing_capacity)
        self.assertGreater(after.plan.workplace_capacity[added.workplace_role],
                           base.plan.workplace_capacity.get(added.workplace_role, 0))
        self.assertEqual("workshop", sim.state.properties[added.uid].kind)
        self.assertFalse(develop_town(sim, town, 2 * MONTH))

    def test_read_reload_and_regeneration_after_rank_change(self):
        sim, town, physical = self.village()
        original = physical.skeleton_for(town.uid)
        self.assertTrue(develop_town(sim, town, MONTH))
        town.population = 300
        self.assertTrue(develop_town(sim, town, 2 * MONTH))
        grown = physical.skeleton_for(town.uid)
        restored = LivingWorldState.from_dict(json.loads(json.dumps(sim.state.to_dict())))
        before = restored.to_dict()
        for regenerate in (False, True):
            if regenerate:
                physical.world.delta_source.rows.clear()
            planner = SettlementSkeletonPlanner(physical.world)
            planner.settlements = restored.settlements
            if regenerate:
                self.assertIsNone(planner.read_prepared(town.uid))
                plan = planner.plan(physical.region_planner.plan(0, 0), town.uid, town.population,
                                    culture_id=town.culture_id, faction_id=town.faction_id)
            else:
                with patch.object(planner, "_generate", side_effect=AssertionError):
                    plan = planner.read_prepared(town.uid)
            self.assertEqual(plan.fingerprint, grown.fingerprint)
            self.assertEqual(plan.plan.structure_site_ids, grown.plan.structure_site_ids)
            self.assertEqual(planner.read_prepared(town.uid).fingerprint, grown.fingerprint)
            raw = physical.world.delta_source.rows[(town.uid, planner.version)]
            self.assertEqual(raw["fingerprint"], original.fingerprint)
            self.assertEqual(before, restored.to_dict())

    def test_roundtrip_legacy_and_malformed_deltas(self):
        sim, town, _ = self.village()
        raw = sim.state.to_dict()
        del raw["settlements"][town.uid]["development"]
        self.assertEqual([], LivingWorldState.from_dict(raw).settlements[town.uid].development)
        self.assertEqual([], validate_sim_state(raw))
        self.assertTrue(develop_town(sim, town, MONTH))
        payload = json.loads(json.dumps(sim.state.to_dict()))
        rows = payload["settlements"][town.uid]["development"]
        self.assertEqual([], validate_sim_state(payload))
        self.assertEqual(rows, LivingWorldState.from_dict(payload).settlements[town.uid].development)
        self.assertFalse(valid_development(rows, "settlement:other"))
        row = rows[0]
        self.assertFalse(valid_development([row, {**row, "minute": 2 * MONTH}]))
        for bad in (None, {}, [None], [{}], [row] * (MAX_LOTS + 1),
                    [{**row, "minute": -1}], [{**row, "structures": []}],
                    [{**row, "base_population": -5}], [{**row, "base_population": True}]):
            self.assertFalse(valid_development(bad))
        row["pieces"][0]["x"] += 1
        self.assertIn(f"invalid settlement development: {town.uid}", validate_sim_state(payload))


class DaughterSettlementTests(unittest.TestCase):
    def setUp(self):
        self.town = SettlementState(
            "settlement:0:0", "Rivermarket", 0, 0, 180, 180, 250,
            "culture:river", "religion:river", "faction:river",
            wealth=500, labor_pool={"general": 30}, unemployment=30,
            stocks={"core:wheat": 240, "core:stone": 24, "core:wood": 30, "core:wheat_seed": 15},
            law={"theft": 92}, knowledge=["craft:stoneworking"],
        )
        self.state = LivingWorldState()
        self.state.settlements[self.town.uid] = self.town
        self.state.factions[self.town.faction_id] = FactionState(
            self.town.faction_id, "River", self.town.culture_id)
        seed = b"river-frontier"
        # Exercise a real eligible month and direction without patching the RNG.
        month = next(i for i in range(1, 1000)
                     if hash_u64(seed, "found-colony", self.town.uid, i) % 100 < 12)
        self.minute = month * MONTH
        dx, dy = ((1, 0), (-1, 0), (0, 1), (0, -1))[hash_u64(
            seed, "colony-dir", self.town.uid, month) % 4]
        self.region = dx, dy
        self.child_id = f"settlement:{dx}:{dy}"
        self.state.realized_regions = ["0,0", f"{dx},{dy}"]
        self.plan = SimpleNamespace(
            settlement_present=True, settlement_anchor=(512 * dx + 170, 512 * dy + 186))
        self.read = Mock(return_value=self.plan)
        self.history = villages.NullHistory()
        self.system = SettlementLifecycleSystem(self.state, seed, self.history)
        self.system.attach_region_planner(SimpleNamespace(read_prepared=self.read))

    def unchanged(self):
        before = self.state.to_dict()
        self.system.monthly_update(self.minute)
        self.assertEqual(self.state.to_dict(), before)
        self.assertFalse(self.history.rows)

    def test_foundation_transfers_people_wealth_workers_and_supplies_once(self):
        before = dict(self.town.stocks)
        self.system.monthly_update(self.minute)
        self.read.assert_called_once_with(*self.region)
        self.assertEqual(2, len(self.state.settlements))
        child = self.state.settlements[self.child_id]
        self.assertEqual(self.plan.settlement_anchor, (child.x, child.y))
        self.assertEqual(child.population, 25)
        self.assertEqual(child.population + self.town.population, 250)
        self.assertEqual(self.town.labor_pool["general"] + 13, 30)
        self.assertEqual(self.town.unemployment, 17)
        self.assertEqual(child.wealth, 120)
        self.assertEqual(child.wealth + self.town.wealth, 500)
        self.assertEqual(child.stocks, {
            "core:wheat": 50, "core:stone": 15, "core:wood": 20, "core:wheat_seed": 10})
        for item, count in before.items():
            self.assertEqual(self.town.stocks[item] + child.stocks[item], count)
            self.assertGreaterEqual(self.town.stocks[item], 0)
        self.assertEqual(child.law, self.town.law)
        self.assertIsNot(child.law, self.town.law)
        self.assertIsNot(child.knowledge, self.town.knowledge)
        self.assertFalse(child.buildings)
        self.assertFalse(child.housing_capacity)
        self.assertFalse(self.state.npcs)
        self.assertEqual([], validate_sim_state(self.state.to_dict()))
        after = self.state.to_dict()
        self.system.monthly_update(self.minute)
        self.assertEqual(self.state.to_dict(), after)
        self.assertEqual(["foundation"], [args[0] for args, _ in self.history.rows])

    def test_crowded_village_sends_workers_and_dependents_without_minting_cargo(self):
        self.town.population = 64
        self.town.housing_capacity = 72
        self.town.stocks.update({"core:stone": 1, "core:dressed_stone": 7})
        self.town.labor_pool["general"] = 6
        self.unchanged()
        self.town.housing_capacity = 68
        with patch.dict(self.town.labor_pool, {"general": 5}):
            self.unchanged()
        self.system.monthly_update(self.minute)
        child = self.state.settlements[self.child_id]
        self.assertEqual((self.town.population, child.population), (52, 12))
        self.assertEqual(self.town.unemployment, 0)
        self.assertEqual(self.town.budget["foundation"], child.wealth)
        for item, count in (("core:dressed_stone", 7), ("core:stone", 1)):
            self.assertEqual(self.town.stocks[item], 0)
            self.assertEqual(child.stocks[item], count)

    def test_no_remote_generation_or_unprepared_foundation(self):
        with patch.object(self.state, "realized_regions", ["0,0"]):
            self.unchanged()
            self.read.assert_not_called()
        with patch.object(self.system, "develop", return_value=True):
            self.unchanged()
            self.read.assert_not_called()
        for plan in (None, SimpleNamespace(settlement_present=False),
                     SimpleNamespace(settlement_present=True, settlement_anchor=None)):
            self.read.return_value = plan
            self.unchanged()

    def test_no_departure_without_labor_or_reserves(self):
        for attr, value in (("population", 179), ("wealth", 239), ("food_stress", 25),
                            ("labor_pool", {"general": 12}), ("stocks", {})):
            with self.subTest(attr=attr), patch.object(self.town, attr, value):
                self.unchanged()
        for item, count in (("core:wheat", 174), ("core:wood", 19),
                            ("core:stone", 14), ("core:wheat_seed", 9)):
            with self.subTest(item=item), patch.dict(self.town.stocks, {item: count}):
                self.unchanged()

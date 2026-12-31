"""Street, physical crew, storage and exact-plan checks for the v21 survey."""
from contextlib import nullcontext
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

from tools.audit_settlement_layouts import inspect_skeleton, synthetic_fixture
from tools.blood_terrain.buildings import building_batches
from tools.blood_terrain.construction import construction_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems.civic_leagues import endow, founding_scale
from worldseed.systems.civics import CivicsSystem
from worldseed.systems.generation import ProceduralSocietyGenerator
from worldseed.systems.harbor_district import harbor_site
from worldseed.systems.ocean_routes import OceanRoutes
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.property_intrusion import PropertyStorageSystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.state import LivingWorldState, SettlementState
from worldseed.ui.town_accounts import town_accounts


class HarborDistrictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def site(self, founding=42, version=21, coast=True):
        world, region, uid = synthetic_fixture(self.registry, "forest", founding, version=version)
        world.tile_at = lambda pos: SimpleNamespace(terrain=SimpleNamespace(passable=True))
        if coast:
            env = world.environment_at(None)
            sea = SimpleNamespace(**{**vars(env), "open_water": True})
            world.environment_at = lambda p: sea if p.x >= 282 else env
        people = founding * founding_scale(False, version)
        state = LivingWorldState()
        town = SettlementState(uid, "Bay", 0, 0, 256, 256, people, "culture:test", "faith", "league",
                               wealth=2000, founding_population=people, founding_prosperity=72,
                               charter_faction_id="league")
        state.settlements[uid] = town
        planner = SettlementSkeletonPlanner(world)
        planner.settlements = state.settlements
        return world, region, town, state, planner

    def test_capital_population_and_food_scale_only_on_new_charters(self):
        plan = SimpleNamespace(settlement_score=75, carrying_capacity=80, route_value=70,
                               region_x=0, region_y=0)
        faction = SimpleNamespace(seat_region="0,0", prominence=85)
        towns = []
        for version in (20, 21):
            world, _, town, _, _ = self.site(version=version)
            town.stocks["core:turnip_seed"] = 5
            endow(town, plan, faction, world.generator.world_seed, ["logging"], version=version)
            towns.append(town)
        old, new = towns
        self.assertEqual(2 * old.population, new.population)
        self.assertEqual(2 * old.wealth, new.wealth)
        self.assertEqual(2 * old.stocks["core:bread"], new.stocks["core:bread"])
        self.assertEqual(10, new.stocks["core:turnip_seed"])
        self.assertLessEqual(new.population, 1200)

    @patch("worldseed.systems.harbor_district.port_approach", return_value=((282,256),(283,256)))
    def test_reversed_survey_order_and_distant_headland(self, approach):
        world, region, town, state, planner = self.site(founding=17)
        def survey(ids):
            return [planner.plan(region, uid, town.population, persist=False, refresh=True).fingerprint
                    for uid in ids]
        ids = (town.uid, "settlement:other")
        self.assertEqual(survey(ids), list(reversed(survey(reversed(ids)))))
        approach.return_value = ((312,256),(313,256))
        isolated = planner.plan(region, town.uid, town.population, persist=False, refresh=True)
        self.assertIsNone(harbor_site(isolated))
        self.assertFalse(any(s.function in {"shipyard", "dock"} for s in isolated.structures))

    def test_bigger_charters_have_houses_and_parallel_streets_without_reclassifying(self):
        for size, rank in ((17, "hamlet"), (42, "village")):
            old, new = [self.site(size, v, False) for v in (20, 21)]
            _, _, town, state, _ = new
            self.assertEqual([], town_accounts(state, town, 21))
            state.visited_settlements.append(town.uid)
            state.discovered_settlements.append(town.uid)
            before = state.to_dict()
            self.assertTrue(town_accounts(state, town, 21)[0].startswith(rank.title()))
            self.assertEqual(state.to_dict(), before)
            plans = []
            for world, region, town, _, planner in (old, new):
                skeleton = planner.plan(region, town.uid, town.population)
                self.assertEqual(rank, skeleton.plan.rank)
                self.assertIsNone(harbor_site(skeleton))
                self.assertEqual([], inspect_skeleton(world, self.registry, skeleton, True))
                plans.append(skeleton)
            a, b = plans
            self.assertGreater(len(b.structures), len(a.structures))
            self.assertGreaterEqual(b.plan.housing_capacity, new[2].population)
            lanes = {p for r in b.roads if r.width == 2 for p in r.polyline}
            self.assertGreater(sum((x+1,y) in lanes and (x,y+1) in lanes for x,y in lanes), 24)

    @patch("worldseed.systems.harbor_district.port_approach", return_value=((282,256),(283,256)))
    def test_quay_walkable_warehouse_real_staff_and_cache(self, approach):
        world, region, town, state, planner = self.site()
        physical = SettlementPhysicalizationSystem(world, self.registry,
            SimpleNamespace(plan=lambda *a, **k: region), planner)
        physical.sync([town], (0,0), radius=0)
        skeleton = physical.skeleton_for(town.uid)
        self.assertEqual([], inspect_skeleton(world, self.registry, skeleton))
        site = harbor_site(skeleton)
        self.assertIsNotNone(site)
        self.assertTrue(site.shipyard.enclosed)
        self.assertEqual(2, skeleton.plan.workplace_capacity["dock_porter"])
        self.assertEqual(1, skeleton.plan.workplace_capacity["sailor"])
        self.assertEqual(site.warehouse, physical.frontage_for(site.shipyard.uid))
        self.assertTrue(physical.passable(site.warehouse))
        self.assertTrue(physical.passable(site.pier))
        self.assertEqual(site.pier.x, 281)
        cell = physical.cell_at(site.pier)
        self.assertTrue(cell.road_ids)
        self.assertEqual("core:dock_walk_piece", cell.ground_piece_id)
        self.assertEqual(site.dock.uid, cell.structure_id)

        seed = world.generator.world_seed
        population = ProceduralSocietyGenerator(seed, self.registry)
        recruits = population.active_households(state, town, skeleton)
        state.npcs.update({n.uid: n for n in recruits})
        self.assertEqual(2000, sum(n.wealth for n in recruits) + town.wealth)
        self.assertEqual([], population.active_households(state, town, skeleton))
        SettlementPopulationBinder(state, self.registry, seed, physical).bind_settlement(town)
        for role, work, count in (("dock_porter",site.dock,2), ("sailor",site.dock,1),
                                  ("carpenter",site.shipyard,1)):
            self.assertGreaterEqual(sum(n.occupation == role and n.workplace_id == work.uid
                                        for n in recruits), count)
        civics = CivicsSystem(state, seed, None)
        civics.attach_settlement_physicalization(physical)
        storage = PropertyStorageSystem(state, self.registry, seed, physical, civics)
        storage.sync_settlement(town.uid)
        self.assertNotIn(site.dock.uid, state.properties)
        self.assertTrue(any(c.property_id == site.shipyard.uid for c in state.containers.values()))
        restored = SettlementSkeletonPlanner(world)
        restored.settlements = state.settlements
        with patch.object(restored, "_generate", side_effect=AssertionError("raw survey on cache hit")):
            rebuilt = restored.plan(region, town.uid, town.population)
        self.assertEqual(skeleton.to_dict(), rebuilt.to_dict())
        self.assertEqual(approach.call_count, 1)
        routes = OceanRoutes(world, state)
        routes.settlement_planner = SimpleNamespace(read_prepared=lambda uid: skeleton)
        self.assertTrue(routes._access(town.uid, (282,256)))
        site.dock.destroyed = True
        self.assertIsNone(harbor_site(skeleton))
        self.assertFalse(routes._access(town.uid, (282,256)))
        site.dock.destroyed = False
        self.assertTrue(routes._access(town.uid, (282,256)))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    @patch("worldseed.systems.harbor_district.port_approach", return_value=((282,256),(283,256)))
    def test_complete_blood_waterfront_plan_matches_python(self, approach):
        def build(client=None):
            _, region, town, _, planner = self.site()
            batch = building_batches(planner, client, verify=True) if client else nullcontext()
            rooms = construction_batches(planner, client, verify=True) if client else nullcontext()
            with batch as stats, rooms as checks:
                skeleton = planner.plan(region, town.uid, town.population, persist=False)
            self.assertIsNotNone(harbor_site(skeleton))
            if stats:
                self.assertEqual(stats["fallback"], 0)
                self.assertEqual(stats["verified_paths"], stats["paths"])
                self.assertGreater(stats["paths"], 0)
                self.assertGreater(checks["batches"], 0)
                self.assertEqual(checks["verified"], checks["batches"])
                self.assertEqual(checks["fallback"], 0)
            return skeleton.to_dict()

        reference = build()
        with terrain_worker() as client:
            native = build(client)
        self.assertTrue(reference == native)


if __name__ == "__main__":
    unittest.main()

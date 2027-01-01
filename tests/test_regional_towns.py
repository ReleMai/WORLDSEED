"""Settlement traditions use terrain and retain the planner's version boundary."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tests import test_rc14_region_blocks as blocks
from tools.audit_settlement_layouts import synthetic_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems import settlement_regions as regional
from worldseed.systems.generation import ProceduralSocietyGenerator
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.state import LivingWorldState, NPCState
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.region_blocks import RegionBlockPlanner


class RegionalTowns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def province(self, terrain, archetype, version=25):
        world, region, _ = synthetic_fixture(self.registry, archetype, 80, version=version)
        world.generator.regional_terrain = Mock(return_value=terrain)
        def plan(x, y, persist):
            return replace(region, region_x=x, region_y=y, uid=f"region:{x}:{y}",
                           settlement_present=(x, y)==(0, 0), carrying_capacity=85, route_value=55)
        regions = SimpleNamespace(version=version, world=world, plan=plan)
        return ProceduralSocietyGenerator(world.generator.world_seed, self.registry, regions)

    def test_v24_keeps_legacy_generation_and_herd_with_no_new_sampling(self):
        old = self.province("core:sand", "frontier", 24)
        a = old.settlement_for_cell(0, 0)
        b = self.province("core:forest", "frontier", 24).settlement_for_cell(0, 0)
        self.assertEqual(a, b)
        self.assertTrue(a[3].name.startswith("Way of "))
        world = old.region_planner.world
        old_herd = SettlementSkeletonPlanner(world, 24)._livestock_profile((256,256), ["livestock"])
        new_herd = SettlementSkeletonPlanner(world, 25)._livestock_profile((256,256), ["livestock"])
        self.assertEqual(old_herd, ["core:cow", "core:sheep", "core:donkey"])
        self.assertEqual(new_herd, ["core:sheep", "core:chicken", "core:donkey"])
        world.generator.regional_terrain.assert_not_called()

    def test_religion_uses_one_district_even_across_cultures_and_titles_use_seat(self):
        for i, (terrain, base) in enumerate((("core:sand","mining"), ("core:forest","forest"),
                                            ("core:shore","fishing"))):
            with self.subTest(terrain=terrain):
                gen = self.province(terrain, base)
                c0, c3 = gen.culture_for_region(0,0), gen.culture_for_region(3,3)
                self.assertNotEqual(c0.uid, c3.uid)
                far = gen.religion_for_region(3,3,c3.uid)
                town, _, _, faith, faction = gen.settlement_for_cell(0,0)
                self.assertEqual(faith, far)
                title, ritual, domain, animal = regional.FAITHS[i]
                self.assertIn(title, faith.name)
                self.assertIn(domain, faith.domains)
                self.assertEqual((faith.ritual, faith.sacred_animal), (ritual, animal))
                self.assertTrue(faction.name.endswith(regional.TITLES[i]))
                self.assertEqual(faction, gen.faction_for_region(1,1,c3))
                self.assertFalse(set(town.stocks) - self.registry.items.keys())

    def test_founding_substitutions_conserve_units_and_respect_resources(self):
        for style, specialties, result in (
            ("dune_court", ["mining"], {"core:barley":20, "core:copper_ore":10}),
            ("pine_march", ["logging","fishing"], {"core:pine_bough":8, "core:brook_trout":5}),
            ("reed_coast", ["fishing"], {"core:atlantic_cod":6}),
            ("reed_coast", ["farming"], {}),
        ):
            town = SimpleNamespace(stocks={"core:wheat":60,"core:iron_ore":30,"core:wood":80,"core:turnip":30})
            initial = dict(town.stocks)
            regional.local_stock(town, self.registry, style, specialties)
            self.assertEqual(sum(town.stocks.values()), sum(initial.values()))
            self.assertGreaterEqual(min(town.stocks.values()), 0)
            self.assertEqual({k:v for k,v in town.stocks.items() if k not in initial}, result)

    def test_prepared_towns_bind_market_facades_guards_and_reload_same_plan(self):
        world, db = blocks.RegionBlockTests.make_world(self)
        world.settlement_plan_version = 25
        water = HydrologyGenerator(world.generator, db)
        planner = RegionBlockPlanner(world, 25)
        society = ProceduralSocietyGenerator(planner.seed, world.registry, planner)
        for index, (rx, ry) in enumerate(((0,-2), (-4,2), (5,6))):
            with self.subTest(rx=rx, ry=ry):
                style = regional.STYLES[index]
                bounds = (rx*512, ry*512, rx*512+511, ry*512+511)
                water.prepare_world_bounds(*bounds, persist=True)
                world.generator.attach_hydrology(water)
                world.prepare_coastal_mouths(bounds)
                region = planner.plan(rx, ry, persist=True, refresh=True)
                town, *_ = society.settlement_for_cell(rx,ry)
                self.assertEqual((town.x, town.y), region.settlement_anchor)
                self.assertEqual(regional.charter(planner, region), style)
                layouts = SettlementSkeletonPlanner(world, 25)
                layouts.settlements[town.uid] = town
                plan = layouts.plan(region, town.uid, town.population, culture_id=town.culture_id,
                                    faction_id=town.faction_id, persist=True)
                self.assertEqual(plan.plan.culture_style, style)
                loaded = SettlementSkeletonPlanner(world, 25).read_prepared(town.uid)
                self.assertEqual(plan.fingerprint, loaded.fingerprint)
                self.assertEqual(loaded.plan.culture_style, style)
                physical = SettlementPhysicalizationSystem(world, world.registry, planner, layouts)
                physical._skeletons[town.uid] = loaded
                physical._index_skeleton(town.uid, loaded)
                home = next(row for row in loaded.structures if row.function=="residence")
                shell = physical.shell_for_building(home.uid)
                self.assertTrue(regional.facade_variant(shell, home).startswith(style+"|"))
                stall = next(row for row in loaded.pieces if row.piece_id=="core:market_stall_piece")
                cell = physical.cell_at(WorldPos(stall.x,stall.y))
                self.assertEqual(regional.civic_variant(cell, stall.piece_id, stall.x, stall.y), index+4)
                state = LivingWorldState()
                state.settlements[town.uid] = town
                watch = NPCState("guard", "Ren", 35, "guard", [], town.x,town.y,0,town.uid,town.faction_id)
                state.npcs[watch.uid] = watch
                binder = SettlementPopulationBinder(state, world.registry, planner.seed, physical)
                binder.bind_settlement(town, reposition_unbound=False)
                self.assertEqual(bool(watch.backstory.get("dune_mail")), style == "dune_court")
                if style == "dune_court":
                    self.assertGreater(town.stocks["core:barley"], 0)
        self.assertEqual(db.verify(), [])

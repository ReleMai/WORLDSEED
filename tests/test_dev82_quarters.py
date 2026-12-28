"""Repeatability, developed street frontage and local presentation of v14 quarters."""
from types import SimpleNamespace
import unittest

from tools.audit_settlement_layouts import inspect_skeleton, synthetic_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner


class QuartersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def plan(self, seed, pop):
        world, region, uid = synthetic_fixture(self.registry, "forest", pop, version=14, seed=seed)
        planner = SettlementSkeletonPlanner(world)
        planner.settlements[uid] = SimpleNamespace(founding_population=pop,
            founding_prosperity=85, development=[], is_capital=pop > 300)
        site = planner.plan(region, uid, pop, persist=False)
        self.assertEqual([], inspect_skeleton(world, self.registry, site))
        self.assertGreaterEqual(site.plan.housing_capacity, pop)
        return world, planner, site

    def test_equal_size_capitals_distribute_housing_and_differ_on_flat_land(self):
        shapes = set()
        market_sites = set()
        for seed in (b"valley", b"oak", b"bear"):
            world, planner, site = self.plan(seed, 465)
            walls = {(p.x,p.y) for p in site.pieces if p.role == "town_wall"}
            self.assertTrue(walls)
            xs, ys = zip(*walls)
            shapes.add((max(xs)-min(xs), max(ys)-min(ys)))
            market_sites.add(next(s.entrance for s in site.structures if s.function == "market"))
            doors = [s.entrance for s in site.structures if s.function == "residence"]
            for left in (True, False):
                for upper in (True, False):
                    self.assertGreaterEqual(sum((x<256)==left and (y<256)==upper for x,y in doors), 8)
            self.assertGreaterEqual(sum(s.function == "bakery" for s in site.structures), 2)
        self.assertEqual(len(shapes), 3)
        self.assertGreater(len(market_sites), 1)

    def test_small_frontages_vary_without_generation_order_dependency(self):
        for population in (5, 17, 44, 125):
            with self.subTest(population=population):
                def footprint(seed):
                    site = self.plan(seed, population)[2]
                    return sorted(s.entrance for s in site.structures if s.function == "residence")
                a = footprint(b"valley")
                b = footprint(b"oak")
                self.assertNotEqual(a, b)
                self.assertEqual(a, footprint(b"valley"))

    def test_gate_art_uses_the_materialized_span(self):
        world, planner, site = self.plan(b"gate", 310)
        physical = SettlementPhysicalizationSystem(world, self.registry, None, planner)
        physical._index_skeleton(site.plan.settlement_id, site)
        lanes = {(p.x, p.y) for p in site.pieces if p.role == "town_gate"}
        self.assertTrue(lanes)
        for x,y in lanes:
            span = physical.cell_at(WorldPos(x,y)).gate_span
            if (x,y-1) in lanes or (x,y+1) in lanes:
                self.assertEqual(span, 4)
            elif (x-1,y) not in lanes:
                self.assertEqual(span, 1)
            elif (x+1,y) not in lanes:
                self.assertEqual(span, 3)
            else:
                self.assertEqual(span, 2)

    def test_grazing_sight_only_admits_near_solid_faces(self):
        wall = SimpleNamespace(structure_piece_role="town_wall")
        cells = {(x,y): wall for x in range(-7, 8) for y in (-1,-2)}
        cells[1,-1] = SimpleNamespace(structure_piece_role="town_gate")
        physical = SimpleNamespace(_active_settlement_ids={"citadel"}, _cells=cells)
        observed = [(x,0,0) for x in range(-6,7)] + [(0,-1,0)]
        def faces(z):
            return set(SettlementPhysicalizationSystem.exposed_wall_faces(
                physical, WorldPos(0,0,z), 6, observed, lambda x,y: y == 0 and x != -2))
        self.assertEqual({(x,-1,0) for x in range(-5,6) if x not in (-2,0,1)}, faces(0))
        self.assertEqual(set(), faces(-1))

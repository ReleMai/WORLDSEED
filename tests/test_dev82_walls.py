"""Defended v14 settlements must close across fields, terrain and road junctions."""
from types import SimpleNamespace
from unittest import TestCase

from tools.audit_settlement_layouts import inspect_skeleton, synthetic_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems.route_planner import RegionalRoutePlan, RoutePlanner
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.state import LivingWorldState


def connected(start, cells):
    seen = {start}
    todo = [start]
    for x, y in todo:
        for q in ((x-1,y), (x+1,y), (x,y-1), (x,y+1)):
            if q in cells and q not in seen:
                todo.append(q)
                seen.add(q)
    return seen


class CurtainTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def site(self, archetype, pop, *, version=14, cliffs=False):
        world, region, uid = synthetic_fixture(self.registry, archetype, pop, version=version)
        if cliffs:
            base = world.environment_at
            def coast(pos):
                env = base(pos)
                if 278 <= pos.x <= 299:
                    return SimpleNamespace(**{**vars(env), "open_water": True})
                if pos.y < 236 and pos.x < 251:
                    return SimpleNamespace(**{**vars(env), "slope": 96})
                return env
            world.environment_at = coast
        planner = SettlementSkeletonPlanner(world)
        planner.settlements[uid] = SimpleNamespace(founding_population=pop,
            founding_prosperity=55, development=[], is_capital=pop >= 300)
        return world, planner.plan(region, uid, pop, persist=False)

    def audit_wall(self, world, site, width):
        self.assertEqual([], inspect_skeleton(world, self.registry, site))
        pieces = {(p.x, p.y): p for p in site.pieces if p.role in {"town_wall","town_gate"}}
        gates = {p for p, piece in pieces.items() if piece.role == "town_gate"}
        towers = {p for p, piece in pieces.items() if "tower" in piece.piece_id}
        wall = set(pieces)
        self.assertTrue(gates)
        self.assertEqual(wall, connected(min(wall), wall))
        roads = {p for r in site.roads for p in r.polyline}
        self.assertEqual(gates, wall & roads)
        self.assertTrue(all(self.registry.settlement_pieces[piece.piece_id].passable == (p in gates)
                            for p, piece in pieces.items()))
        for structure in site.structures:
            if structure.function != "town_wall":
                self.assertFalse(wall.intersection(structure.footprint))
        # Seal the gates and flood all eight directions, including diagonals.
        todo = [site.plan.common_cells[0]]
        seen = set(todo)
        for x, y in todo:
            self.assertLess(max(abs(x-256), abs(y-256)), 130)
            for u in range(x-1, x+2):
                for v in range(y-1, y+2):
                    if (u,v) not in wall and (u,v) not in seen:
                        seen.add((u,v))
                        todo.append((u,v))
        # Every mouth is straight, flanked by towers, with an open road on
        # the inside and outside of every lane.
        while gates:
            span = connected(min(gates), gates)
            self.assertEqual(width, len(span))
            gates -= span
            x, y = min(span)
            dx, dy = (1,0) if (x+1,y) in span else (0,1)
            self.assertIn((x-dx, y-dy), towers)
            self.assertIn((x+width*dx, y+width*dy), towers)
            for u,v in span:
                sides = {(u-dy,v+dx), (u+dy,v-dx)}
                self.assertLessEqual(sides, roads)
                self.assertEqual(len(sides & seen), 1)

    def test_farm_approaches_do_not_cut_the_wall(self):
        world, site = self.site("agrarian", 110)
        self.audit_wall(world, site, 2)
        self.assertLessEqual({"farm_field", "animal_pen", "barn"},
                             {s.function for s in site.structures})
        self.assertIn("core:town_tower_wood", {p.piece_id for p in site.pieces})

    def test_capital_and_v13_rebuild_in_either_order(self):
        world, site = self.site("frontier", 520)
        self.audit_wall(world, site, 3)
        self.assertIn("core:town_tower_stone", {p.piece_id for p in site.pieces})
        _, old = self.site("mining", 110, version=13)
        self.assertEqual("b3248c1b288bfe442f6af5f823cf76c2b34ebce7", old.fingerprint)
        self.assertEqual(site.fingerprint, self.site("frontier", 520)[1].fingerprint)

    def test_cliff_and_open_water_recess_the_ring(self):
        world, site = self.site("fishing", 110, cliffs=True)
        self.audit_wall(world, site, 2)
        for p in site.pieces:
            if p.role in {"town_wall","town_gate"}:
                self.assertLess(p.x, 278)
                self.assertFalse(p.y < 236 and p.x < 251)

    def test_unbuildable_ring_preserves_original_route_instead_of_fragments(self):
        from worldseed.systems.settlement_walls import survey
        from worldseed.world.regional_plan import RoadSegmentPlan

        design = SimpleNamespace(center=(20,20), extents=(14,14), bounds=(0,0,40,40),
            fortified=True, city=False, profile="bastion",
            plan=SimpleNamespace(common_cells=[(20,20)]),
            planner=SimpleNamespace(_legal=lambda x,y: 19 <= y <= 21))
        road = RoadSegmentPlan("lane", route_id="east",
                                polyline=[(x,20) for x in range(20,40)])
        roads, cells = [road], set(road.polyline)
        self.assertEqual({}, survey(design, roads, cells, set()))
        self.assertFalse(design.wall or design.gates or design.towers)
        self.assertEqual(roads, [road])
        self.assertEqual(cells, {(x,20) for x in range(20,40)})

    def test_regional_road_diverts_through_designated_gate(self):
        world, _, _ = synthetic_fixture(self.registry, "mining", 110, version=14)
        router = RoutePlanner(world, LivingWorldState(), None, version=4)
        route = RegionalRoutePlan("road", 4, "A", "B", [(-1,0), (0,0), (1,0)],
            portals=[dict(to_cell=[0,32]), dict(from_cell=[32,32])])
        router._active_plans[route.uid] = route
        site = SimpleNamespace(plan=SimpleNamespace(version=14, anchor_x=16, anchor_y=32),
            pieces=[SimpleNamespace(x=16, y=y,
                role="town_gate" if y in (35, 36) else "town_wall") for y in range(20,46)])
        free, _ = router.materialize_region((0,0), {})
        self.assertIn((16,32), free[0].polyline)
        guarded, _ = router.materialize_region((0,0), {"town":site})
        self.assertIn((16,35), guarded[0].polyline)
        self.assertNotIn((16,32), guarded[0].polyline)

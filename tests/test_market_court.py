"""Versioned market circulation, shore siting and physical stall access."""
from types import SimpleNamespace as Row
import unittest

from tools.audit_settlement_layouts import inspect_skeleton, synthetic_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems import market_court as court
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.settlement_streets import _neighbors


class MarketCourtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_charter_circuit_stalls_and_access_are_reproducible(self):
        def build(version):
            world, region, uid = synthetic_fixture(self.registry, 'agrarian', 110, version=version)
            plan = SettlementSkeletonPlanner(world).plan(region, uid, 110)
            self.assertEqual([], inspect_skeleton(world, self.registry, plan, True))
            return plan

        first = build(23)
        old = build(22)
        self.assertEqual(old.plan.version, 22)
        self.assertFalse(any(len(r.polyline)>16 and r.polyline[0]==r.polyline[-1] for r in old.roads))
        self.assertEqual(first.fingerprint, build(23).fingerprint)
        roads = {p for road in first.roads for p in road.polyline}
        ring, = [r.polyline for r in first.roads if len(r.polyline)>16 and r.polyline[0]==r.polyline[-1]]
        self.assertEqual(len(ring)-1, len(set(ring)))
        self.assertTrue(all(court.distance(a,b)==1 for a,b in zip(ring,ring[1:])))
        seen, queue = {ring[0]}, [ring[0]]
        for p in queue:
            for q in _neighbors(p):
                if q in roads and q not in seen:
                    queue.append(q)
                    seen.add(q)
        self.assertEqual(roads, seen)
        booths = [s for s in first.structures if s.building_form=='street_stall']
        self.assertEqual(12, len(booths))
        self.assertGreaterEqual(sum(s.entrance in ring for s in booths), 6)
        for stall in booths:
            self.assertIn(stall.entrance, seen)
            self.assertTrue(roads.isdisjoint(stall.footprint))
            counter, = [p for p in first.pieces if p.uid in stall.piece_ids]
            self.assertEqual(2, court.distance(stall.entrance,(counter.x,counter.y)))
            self.assertTrue(set(_neighbors(stall.entrance)) & set(_neighbors((counter.x,counter.y)))
                            & set(stall.footprint))

    def test_elbow_joins_disconnected_lanes_without_stepping_into_water(self):
        d = Row(plan=Row(gateway_cells=[(-1,0),(4,2)], uid='v'), wall=set(), paved=False)
        road = {(-1,0),(0,0),(3,2),(4,2)}
        dry = {(1,0),(2,0),(3,0),(3,1)}
        segments = []
        court._links(d, segments, road, (dry-{(3,1)}).__contains__)
        self.assertFalse(segments)
        court._links(d, segments, road, dry.__contains__)
        self.assertEqual(segments[0].polyline, [(0,0),(1,0),(2,0),(3,0),(3,1),(3,2)])

    def test_quay_or_low_risk_bank_and_narrow_waterfront_fallback(self):
        def sample(x,y):
            return Row(open_water=y>2, flood_risk=88 if x<0 else 10, slope=5)
        d = Row(center=(0,0), bounds=(-20,-20,20,20), wall=set(), urban=True,
                long_axis_x=True, planner=Row(_env=sample))
        street = {(i,0) for i in range(-12,13)}
        self.assertEqual(court._bank(d,street,[]), (0,0))
        self.assertEqual(court._bank(d,street,[Row(purpose='dock',cells=[(12,2)])]), (12,2))
        center, loop = court._court(d,street,lambda p: not sample(*p).open_water,[(12,2)])
        self.assertIn(center,street)
        self.assertFalse(loop)
        self.assertTrue(court._stalls(Row(exchange=center,wall=set(),plan=Row(rank='village')),street,
                                      set(street),lambda p: not sample(*p).open_water,set()))

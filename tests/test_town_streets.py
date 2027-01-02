"""Town approach and street geometry regressions."""
from types import SimpleNamespace as Row
from unittest import TestCase

from tools.audit_settlement_layouts import inspect_skeleton, synthetic_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.road_motion import sample
from worldseed.presentation.worldspace import WorldFoot
from worldseed.systems.route_planner import RoutePlanner
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.state import LivingWorldState


class TownStreets(TestCase):
    def test_v26_market_remains_public_and_each_building_has_one_door(self):
        registry = ContentRegistry.load(DATA_DIR)
        def survey():
            world, region, town = synthetic_fixture(registry,'agrarian',110,version=26)
            plan = SettlementSkeletonPlanner(world).plan(region,town,110)
            self.assertEqual([],inspect_skeleton(world,registry,plan,True))
            return plan
        plan = survey()
        self.assertEqual(plan.fingerprint,survey().fingerprint)
        ring, = [r.polyline for r in plan.roads if len(r.polyline)>16 and r.polyline[0]==r.polyline[-1]]
        xs,ys = zip(*ring)
        stalls = {p for s in plan.structures if s.building_form=="street_stall" for p in s.footprint}
        self.assertTrue(stalls)
        for s in plan.structures:
            if not s.enclosed:
                continue
            self.assertEqual([(p.x,p.y) for p in plan.pieces
                              if p.role=="entrance" and p.structure_plan_id==s.uid],[s.entrance])
            for x,y in s.footprint:
                self.assertFalse(min(xs)<=x<=max(xs) and min(ys)<=y<=max(ys))
                self.assertTrue(stalls.isdisjoint(((x,y),(x-1,y),(x+1,y),(x,y+1),(x,y-1))))

    def test_town_bridge_runs_between_stable_dry_banks(self):
        world = Row(generator=Row(world_seed=b'crossing'),delta_source=None)
        planner = RoutePlanner(world,LivingWorldState(),None)
        path = [(x,3) for x in range(30)]
        world.environment_at = lambda p: Row(open_water=4<=p.x<=12,slope=8)
        def spans(ends):
            return planner._physical_crossings("road",(0,0),path,[],town_ends=ends)
        bridge, = spans((True,False))
        self.assertEqual(bridge.kind,"bridge")
        self.assertEqual(bridge.cells,path[4:13])
        self.assertEqual((bridge.landing_a,bridge.landing_b),(path[3],path[13]))
        self.assertEqual(bridge.uid,spans((False,True))[0].uid)
        self.assertEqual(spans((False,False))[0].kind,"ferry")
        world.environment_at = lambda p: Row(open_water=4<=p.x<=25,slope=8)
        self.assertEqual(spans((True,True))[0].kind,"ferry")

    def test_multi_cell_progress_follows_a_visible_bend(self):
        uid = "actor:caravan:west:ox:0"
        before = {uid:Row(foot=WorldFoot(.5,.5),at=0.)}
        after = {uid:(WorldFoot(1.5,1.5),Row(travel_seconds=1.5,past=((1,0),(0,0))))}
        snap = Row(current_cells={(0,0,0),(1,0,0),(1,1,0)})
        trip = sample({},before,after,snap,1.5)[uid]
        self.assertEqual(trip.offset(1.5),(-1.,-1.))
        self.assertEqual(trip.offset(2.25),(0.,-1.))
        self.assertEqual(trip.offset(3.),(0.,0.))
        snap.current_cells.remove((1,0,0))
        self.assertFalse(sample({},before,after,snap,1.5))

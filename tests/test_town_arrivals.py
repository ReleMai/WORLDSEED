"""First arrival uses the finished neighborhood, including its walkable exits."""
from types import SimpleNamespace as Row
from unittest import TestCase
from unittest.mock import Mock, patch

from worldseed.core.coords import WorldPos, split_world
from worldseed.systems import town_arrivals
from worldseed.systems.workshop_start import NoFrontage


class TownArrivalTests(TestCase):
    def setUp(self):
        uid = "settlement:1:3"
        self.center = WorldPos(930, 1698)
        self.outside = WorldPos(688, 1797)
        self.town = Row(uid=uid, x=930, y=1698, region_x=1, region_y=3,
                        is_capital=False, founding_population=45)
        self.inn = Row(uid="inn", function="inn", entrance=(930,1697), enclosed=True, destroyed=False)
        self.skeleton = Row(structures=[self.inn])
        self.state = Row(player_origin="village", settlements={uid:self.town}, interior_actors={})
        self.roads = {self.center.moved(x,0) for x in range(-3,4)}
        self.blocked = set()
        self.prepared = {split_world(self.outside)[0]}
        self.world = Row(settlement_plan_version=22, cache=Row(peek=lambda key: True if key in self.prepared else None),
                         generator=Row(hydrology=Mock()), prepare_coastal_mouths=Mock(),
                         warm_region=Mock(side_effect=self.warm))
        self.physical = Row(active_settlement_ids=[uid], market_points={uid:self.center},
                            skeleton_for=lambda _: self.skeleton, frontage_for=lambda _: self.center,
                            passable=lambda p: p not in self.blocked,
                            cell_at=lambda p: Row(road_ids=("street",),settlement_id=uid)
                                              if p in self.roads else None)
        self.sim = Row(state=self.state, world=self.world, resources=Mock(),
                       settlement_physicalization=self.physical,
                       _prepared_shell_landing=lambda p: split_world(p)[0] in self.prepared)
        self.sweep = self.enterContext(patch("worldseed.systems.foot_collision.sweep",return_value=1.))

    def warm(self, center, radius):
        self.prepared.update(split_world(center.moved(x,y))[0]
                             for x in (-12,0,12) for y in (-12,0,12))

    def test_cold_final_street_replaces_provisional_gate_once(self):
        first = town_arrivals.landing(self.sim,self.outside)
        self.assertIn(first,self.roads)
        self.assertNotEqual(first,self.center)  # don't occupy the tavern threshold
        self.assertEqual(first,town_arrivals.landing(self.sim,self.outside))
        self.world.warm_region.assert_called_once()
        self.world.generator.hydrology.prepare_world_bounds.assert_called_once()
        self.sim.resources.pre_generate.assert_called_once()

    def test_skip_resident_and_inaccessible_road(self):
        self.blocked.add(self.center.moved(-1,0))
        self.sim.npcs = Row(nearby_npcs=lambda p,r: [Row(uid="guard")] if p==self.center.moved(1,0) else [])
        self.assertEqual(town_arrivals.landing(self.sim,self.outside),self.center.moved(-3,0))

    def test_founder_approaches_from_beyond_a_real_gate(self):
        self.world.settlement_plan_version = 26
        self.skeleton.plan = Row(anchor_x=self.center.x-10,anchor_y=self.center.y)
        self.physical.watch_posts = {self.town.uid:[self.center]}
        self.physical.board_at = lambda p:None
        cell = self.physical.cell_at
        self.physical.cell_at = lambda p: (Row(structure_piece_role="town_gate",gate_span=4)
                                          if p==self.center else cell(p))
        self.assertEqual(town_arrivals.landing(self.sim,self.outside),self.center.moved(3,0))
        self.blocked.add(self.center.moved(3,0))
        self.assertEqual(town_arrivals.landing(self.sim,self.outside),self.center.moved(2,0))
        self.physical.watch_posts.clear()
        self.skeleton.plan.gateway_cells = [(self.center.x-3,self.center.y)]
        self.assertEqual(town_arrivals.landing(self.sim,self.outside),self.center.moved(-3,0))

    def test_dead_end_or_missing_inn_retries_instead_of_spawning_outside(self):
        self.sweep.side_effect = lambda sim,x,y,dx,dy,z: float(dx==1)
        with self.assertRaises(NoFrontage):
            town_arrivals.landing(self.sim,self.outside)
        self.sweep.side_effect = None
        self.inn.destroyed = True
        with self.assertRaises(NoFrontage):
            town_arrivals.landing(self.sim,self.outside)

    def test_other_region_and_capital_never_substitute_for_village(self):
        for region,capital in ((0,False),(1,True)):
            self.town.region_x, self.town.is_capital = region,capital
            with self.assertRaises(NoFrontage):
                town_arrivals.landing(self.sim,self.outside)
        self.world.warm_region.assert_not_called()

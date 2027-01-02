"""The captain, crew and freight share one placed and interactable train."""
from dataclasses import replace
from types import SimpleNamespace as Box
import unittest
from unittest.mock import patch

try:
    import pygame as pg
except ImportError:
    pg = None

from worldseed.core.coords import WorldPos
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.caravan_art import caravan_surface, leader_portrait, member, party
from worldseed.systems.caravan_trade import caravan_at, visible_caravans
from worldseed.systems.state import pos_key


class CaravanStagingTests(unittest.TestCase):
    def setUp(self):
        from worldseed.systems.caravan_routes import RoadTrace
        self.trail = ((0,1),(1,1),(2,1),(3,1),(4,1),(5,1))
        trace = RoadTrace('region', (*reversed(self.trail), (0,0), (0,-1), (0,-2)))
        route = Box(uid='trade:a', physical_route_id='road', waypoints=('region',))
        cargo = Box(uid='caravan:7',leader='Bryn Flint',goods={'core:hide':5},capacity=20,
                    origin='A',destination='B',wealth=20,guards=2,porters=1,wagons=1,returning=False,
                    depart_minute=120,held_minutes=0,arrive_minute=750,route_id=route.uid)
        trip = (cargo,0,0,0,-1,self.trail,False)
        self.enterContext(patch('worldseed.systems.caravan_trade.local_trains',return_value=(trip,)))
        ground = Box(terrain=Box(tags=(),passable=True))
        vacant = lambda _:None
        self.sim = Box(player_pos=WorldPos(0,3,0),clock=Box(minute=145),
                       state=Box(interior_actors={},settlements={},freight_orders={},creatures=Box(near_rect=lambda *_:()),
                                 trade_routes={route.uid:route}),
                       resources=Box(prepared_feature_at=lambda *_:None),
                       settlement_physicalization=Box(shell_at=vacant,cell_at=vacant,piece_def_at=vacant,caravan_roads={'road':trace},
                                                      passable=lambda _:True,board_at=lambda p:p==WorldPos(-1,1,0)),
                       building=Box(roof_at=vacant,structure_at=vacant),
                       world=Box(prepared_tile_at=lambda p:ground),
                       npcs=Box(indexed_npcs_in_rect=lambda *_:()))
        self.visible = {(x,y,0) for x in range(-2,8) for y in range(-2,5)}
        self.sim.visible_tiles_set = {pos_key(*pt) for pt in self.visible}

    def test_interaction_uses_visible_shoulder_at_a_market_bend(self):
        view, = visible_caravans(self.sim)
        self.assertTrue(view.stopped)
        self.assertEqual(view.leader_spot,(0,2))
        self.assertTrue(view.near)
        actors = list(party(view,self.visible))
        self.assertEqual(len({a.foot.cell for a in actors}),len(actors))
        self.assertEqual(actors[0].foot.cell,(0,2,0))
        self.assertEqual(actors[0].look.pose,Pose(0,1))
        self.assertEqual(actors[1].look.pose,actors[2].look.pose)
        self.assertEqual(actors[1].look.pose,Pose(-1,0))
        for actor in actors:
            self.assertEqual(caravan_at(self.sim,WorldPos(*actor.foot.cell)).uid,view.uid)
            self.assertTrue(actor.uid.startswith(view.uid+':'))
        self.sim.clock.minute = 350
        moving, = visible_caravans(self.sim)
        self.assertFalse(moving.stopped or moving.near or moving.crew_spots)
        self.assertIsNone(caravan_at(self.sim,WorldPos(0,2,0)))
        self.assertEqual([a.uid for a in actors],[a.uid for a in party(moving,self.visible)])

    def test_prepared_sight_and_solid_obstacles_constrain_every_stop(self):
        self.sim.visible_tiles_set = {pos_key(x,y,0) for x,y in ((0,0),*self.trail)}
        view, = visible_caravans(self.sim)
        self.assertFalse(view.leader_spot or view.crew_spots)
        self.sim.visible_tiles_set.add(pos_key(0,2,0))
        self.sim.resources.prepared_feature_at = lambda *_:Box(stage='mature')
        self.assertFalse(visible_caravans(self.sim)[0].leader_spot)
        self.sim.resources.prepared_feature_at = lambda *_:None
        self.sim.npcs.indexed_npcs_in_rect = lambda *_:(Box(uid='present',alive=True,x=0,y=2),)
        self.assertFalse(visible_caravans(self.sim)[0].leader_spot)

    def test_diagonal_pose_never_changes_contact_cell(self):
        self.sim.clock.minute = 350
        moving, = visible_caravans(self.sim)
        for dx,dy in ((1,-1),(-1,-1),(-1,1),(1,1)):
            road = tuple((-dx*i,-dy*i) for i in range(1,7))
            view = replace(moving,dx=dx,dy=dy,trail=road)
            admitted = {(x,y,0) for x,y in ((0,0),*road)}
            team = list(party(view,admitted))
            self.assertEqual(team[0].foot.cell,(0,0,0))
            self.assertTrue(all(actor.foot.cell in admitted for actor in team))

    @unittest.skipUnless(pg,'pygame required')
    def test_livery_and_face_follow_named_captain_across_shipments(self):
        view, = visible_caravans(self.sim)
        returning = replace(view,uid='caravan:900',returning=True)
        self.assertEqual(member(view,'leader'),member(returning,'leader'))
        first = leader_portrait(pg,view)
        self.assertIs(first,leader_portrait(pg,returning))
        self.assertEqual(first.get_size(),(128,128))
        other = leader_portrait(pg,replace(view,leader='Tomas Hill'))
        self.assertNotEqual(pg.image.tobytes(first,'RGB'),pg.image.tobytes(other,'RGB'))
        self.assertEqual(len({member(view,k).color for k in ('guard','leader','wagon','ox','porter')}),1)

    @unittest.skipUnless(pg,'pygame required')
    def test_open_loading_bays_show_a_change_in_all_eight_directions(self):
        view, = visible_caravans(self.sim)
        for dx,dy in ((1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1),(0,1),(1,1)):
            pose=Pose(dx,dy)
            full = caravan_surface(pg,member(view,'wagon',pose=pose))
            empty = caravan_surface(pg,member(replace(view,goods=()),'wagon',pose=pose))
            self.assertNotEqual(pg.image.tobytes(full,'RGBA'),pg.image.tobytes(empty,'RGBA'))
            self.assertGreater(full.get_bounding_rect().top,0)
            ox = caravan_surface(pg,member(view,'ox',pose=pose))
            self.assertGreater(ox.get_bounding_rect().top,0)

"""Shared physical edges and collision for the settlement playtest."""
from types import SimpleNamespace as Box
from unittest import TestCase

import pygame as pg

from worldseed.core.coords import WorldPos
from worldseed.presentation import surface_margins as edges
from worldseed.presentation.yard_art import rail_mask
from worldseed.systems.foot_collision import ACTOR_FOOT_RADIUS, footprint
from worldseed.systems.physicalization import SettlementPhysicalizationSystem as Surface


class SurfaceMargins(TestCase):
    def test_cardinal_and_diagonal_posts(self):
        fence = {(1,1,0)}
        self.assertEqual(rail_mask((0,0,0),fence.__contains__),128)
        fence.add((1,0,0))
        self.assertEqual(rail_mask((0,0,0),fence.__contains__),2)
        fence.add((0,1,0))
        self.assertEqual(rail_mask((0,0,0),fence.__contains__),10)

    def test_shared_road_surface_protects_crossing(self):
        stone = 'core:cobble_road_piece'
        lane = 'core:dirt_lane_piece'
        old = Box(ground_piece_id=stone,road_ids=('route',),crossing_id='')
        self.assertEqual(Surface._lay_surface(old,lane),stone)
        old.ground_piece_id = lane
        self.assertEqual(Surface._lay_surface(old,stone),stone)
        old.crossing_id = 'ferry'
        old.ground_piece_id = ''
        self.assertEqual(Surface._lay_surface(old,stone),'')

    def test_fields_and_paving_both_ends(self):
        for mask,point in ((edges.EAST,(63,32)),(edges.WEST,(0,32)),
                           (edges.NORTH,(32,0)),(edges.SOUTH,(32,63))):
            self.assertLess(edges.bed(pg,0).get_at(point).a,100)
            self.assertGreater(edges.bed(pg,mask).get_at(point).a,245)
            self.assertGreater(edges.approach(pg,mask).get_at(point).a,245)
            self.assertEqual(edges.approach(pg,mask).get_at((32,32)).a,0)

    def test_box_and_cottage_footprints(self):
        pos=WorldPos(0,0,0)
        sim=Box(settlement_physicalization=Box(),
                building=Box(container_at=lambda p:Box(source_id='core:wood_storage_box')))
        self.assertEqual(footprint(sim,pos),(.17,.53,.83,.94))
        shell=Box(footprint=((0,0),(1,0)),building_form='chamfered_cottage',
                  entrances=((1,0),),entrance=(1,0))
        sim.settlement_physicalization.shell_at=lambda p:shell
        radius=ACTOR_FOOT_RADIUS
        self.assertEqual(footprint(sim,pos),(radius,radius,1.,1.-radius))
        self.assertEqual(footprint(sim,pos.moved(1,0)),(0.,0.,1.,1.))

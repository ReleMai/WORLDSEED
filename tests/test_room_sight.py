"""Geometric indoor visibility follows partitions and openings on both renderers."""
from types import SimpleNamespace
from unittest import TestCase, skipUnless

from worldseed.systems.interior_state import InteriorPlan, InteriorRect
from worldseed.systems.interior_visibility import (
    MAX_MEMORY_CELLS, remember_floor_rects, visible_floor_rects, visible_grid_cells)
from worldseed.ui.interior_view import InteriorCamera, pointer_object, pointer_units
from worldseed.ui.pygame_terminal import PygameTerminal


def contains(patches, x, y):
    return any(a <= x < c and b <= y < d for a,b,c,d in patches)


class RoomSightTests(TestCase):
    def test_open_hall_preserves_distant_corners_at_every_position(self):
        plan = InteriorPlan("hall","house","door",0,0,0,32000,32000)
        for x, y, light in ((1000,1000,0), (15740,23000,65000), (30550,29000,47000)):
            with self.subTest(position=(x,y)):
                patches = visible_floor_rects(plan,x,y,660,light)
                for a in (250,31750):
                    for b in (250,31750):
                        self.assertTrue(contains(patches,a,b))
                self.assertEqual(len(visible_grid_cells(plan,x,y,660,light)),MAX_MEMORY_CELLS)
        self.assertFalse(plan.explored_cells)

    def test_door_sight_changes_when_crossing_a_jamb_and_closes_on_partition(self):
        plan = InteriorPlan("hall","house","door",0,0,0,20000,12000,
            walls=[InteriorRect(6000,0,100,5000),InteriorRect(6000,7000,100,5000)])
        centre = visible_floor_rects(plan,3000,6000,600,44000)
        self.assertTrue(contains(centre,18300,6000))
        self.assertFalse(contains(centre,7200,2500))
        remember_floor_rects(plan,centre)
        before = plan.to_dict()
        side = visible_floor_rects(plan,3000,2500,600,44000)
        self.assertFalse(contains(side,18300,6000))
        self.assertTrue(contains(side,9500,10100))
        self.assertEqual(plan.to_dict(),before)
        plan.walls.append(InteriorRect(6000,5000,100,2000))
        blocked = visible_floor_rects(plan,3000,6000,600,44000)
        self.assertTrue(all(c<=6000 for a,b,c,d in blocked))

    def test_gpu_floor_pointer_cannot_reveal_a_hidden_room(self):
        scene=SimpleNamespace(tiles=[SimpleNamespace(bounds=(0,0,3000,5000))])
        ctx=dict(camera=InteriorCamera(0,0,.05,0,0),scene=scene,
                 used=SimpleNamespace(collidepoint=lambda p: True),
                 plan=SimpleNamespace(width=10000,height=5000))
        term=SimpleNamespace(_interior_context=ctx)
        self.assertEqual(pointer_units(term,(100,100)),(2000,2000))
        self.assertIsNone(pointer_units(term,(350,100)))


@skipUnless(PygameTerminal.available(), "requires pygame-ce")
class SoftwareSightTests(TestCase):
    def test_room_name_and_props_are_excluded_behind_a_partition(self):
        from tests.test_interior_presentation import InteriorPresentationTests
        case = InteriorPresentationTests()
        case.setUp()
        self.addCleanup(case.tearDown)
        case.plan.walls = [InteriorRect(7900,0,200,case.plan.height)]
        case.furniture.x = 9400
        case.render()
        ctx = case.term._interior_context
        point = ctx['camera'].to_screen(10000,4500)
        self.assertTrue(ctx['used'].collidepoint(point))
        self.assertIsNone(pointer_units(case.term,point))
        self.assertIsNone(pointer_object(case.term,point))
        self.assertNotIn("Common room", [row['text'] for row in ctx['label_regions']])
        self.assertNotIn(case.furniture.uid, [row['uid'] for row in ctx['object_regions']])
        case.plan.walls.clear()
        case.render()
        self.assertIsNotNone(pointer_units(case.term,point))
        self.assertIn(case.furniture.uid, [row['uid'] for row in case.term._interior_context['object_regions']])

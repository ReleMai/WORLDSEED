"""Regression cases for congested doorways and raised world art."""
from types import SimpleNamespace
import unittest

from worldseed.core.coords import WorldPos
from worldseed.systems.ai import NPCSystem
from worldseed.systems.foot_collision import sweep
from worldseed.systems.state import LivingWorldState, NPCState


class StreetMovement(unittest.TestCase):
    def queue(self):
        state = LivingWorldState()
        queue = [NPCState(str(x), "Ada", 29, "farmer", [], x, 0, 0, "town", "") for x in range(3)]
        queue[1].tasks = [dict(kind="work", reservation_uid="workshop")]
        state.npcs.update({n.uid: n for n in queue})
        ai = NPCSystem(state, b"street", None)
        ai._walk_cost = lambda n,p,m,wet=False: int(p.y == 0 and 0 <= p.x <= 3)
        return ai, queue

    def test_crowded_doorway_steps_aside_without_losing_reserved_work(self):
        ai, queue = self.queue()
        self.assertTrue(ai.step_aside(WorldPos(0,0,0),10))
        self.assertEqual([n.x for n in queue], [1,2,3])
        move, work = queue[1].tasks
        self.assertEqual((move['kind'],move['x'],move['y']), ('move',1,0))
        self.assertEqual(work['reservation_uid'], 'workshop')
        self.assertFalse(ai.nearby_npcs(WorldPos(0,0,0),0))

    def test_queue_cannot_push_a_speaker_or_cross_a_wall(self):
        ai, queue = self.queue()
        ai.interiors = SimpleNamespace(sim=SimpleNamespace(
            _conversation_target=lambda uid,notify: ai.state.npcs[uid], combat_active=lambda:False))
        ai.speaker_uid = queue[2].uid
        self.assertTrue(ai.speaking(queue[2]))
        self.assertFalse(ai.step_aside(WorldPos(0,0,0),10))
        self.assertEqual([n.x for n in queue], [0,1,2])

    def test_slide_behind_parapet_without_crossing_its_base(self):
        wall = SimpleNamespace(structure_piece_id="core:town_rampart")
        sim = SimpleNamespace(
            building=SimpleNamespace(passable=lambda p,ground: p.y != 0),
            settlement_physicalization=SimpleNamespace(
                shell_at=lambda p: None, cell_at=lambda p: wall if p.y == 0 else None),
            world=SimpleNamespace(settlement_plan_version=14),
            state=LivingWorldState())
        self.assertEqual(sweep(sim, .5,.02, 2.,0.,0), 1.)
        self.assertAlmostEqual(sweep(sim, .5,.02, 0.,1.,0), .06, places=4)
        self.assertAlmostEqual(sweep(sim, .5,-.5, 0.,2.,0), .29, places=4)

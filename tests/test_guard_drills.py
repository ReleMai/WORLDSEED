"""Exercise the training posture and XP against the same real cardinal position."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

from worldseed.core.coords import WorldPos
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.work_motion import npc_posture
from worldseed.systems import walking, town_arrivals


class DrillTests(TestCase):
    def test_side_approach_then_swing_and_complete_only_at_the_dummy(self):
        dummy = WorldPos(18,12,0)
        guard = NS(uid="guard",settlement_id="town",x=18,y=8,z=0,
                   tasks=[dict(kind="perform",action="guard")])
        physical = NS(drill_posts={"town":(dummy,)},piece_def_at=lambda p:NS(id="core:training_dummy"),
                      cell_at=lambda p:NS(structure_piece_role="",fixture_piece_id="",crossing_id="",
                                          road_ids=() if p.y!=12 else ("road",)))
        sim = NS(settlement_physicalization=physical,nearby_npcs=lambda *_:(),
                 movement_passable=lambda actor,p,minute:p!=dummy,professions=NS(_gain_xp=Mock()))
        town_arrivals.finish_drill(sim,guard,600)
        sim.professions._gain_xp.assert_not_called()
        point = walking.stand_near(sim,guard,dummy,600)
        self.assertEqual((point.x,point.y),(17,12))
        guard.x,guard.y = point.x,point.y
        self.assertEqual(npc_posture(sim,guard,Pose(),"",600),Pose(1,0,"training_swing"))
        town_arrivals.finish_drill(sim,guard,660)
        sim.professions._gain_xp.assert_called_once_with(guard,"melee",3)
        guard.z = -1
        town_arrivals.finish_drill(sim,guard,720)
        self.assertEqual(sim.professions._gain_xp.call_count,1)
        sim.movement_passable = lambda *_:False
        self.assertNotEqual(walking.stand_near(sim,guard,dummy,720),dummy)

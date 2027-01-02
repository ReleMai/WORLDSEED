"""Live heat belongs to the physical station. Smoke only consumes a visible snapshot."""
from dataclasses import replace
from types import SimpleNamespace as Box
from unittest import TestCase, mock

from tests import test_smithing, test_kilns
from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation import workshop_smoke as smoke
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.systems import illumination, kilns
from worldseed.systems.smith_shop import FURNACE, SMELTER
from worldseed.systems.state import LivingWorldState
from worldseed.systems.workshop_fire import burning, DRAFT_MINUTES


def lights(sim):
    return {s.uid for s in illumination.indoor_sources(sim.interiors.current_plan(), sim)}


class WorkshopFireTests(TestCase):
    def test_melt_save_pour_heat_and_lift(self):
        case = test_smithing.SmithyTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        sim = case.sim
        furnace, pot = case.ids[FURNACE], case.ids[SMELTER]
        self.assertFalse(lights(sim) & {pot, furnace})
        case.load()
        self.assertEqual(lights(sim) & {pot, furnace}, {pot})
        now = sim.clock.minute
        snap = sim.state.to_dict()
        restored = LivingWorldState.from_dict(snap)
        self.assertTrue(burning(restored, now, pot, SMELTER))
        self.assertFalse(burning(restored, now + DRAFT_MINUTES, pot, SMELTER))
        self.assertFalse(burning(restored, now, "other:smelter", SMELTER))
        snap["smith_work"]["hot_uid"] = 7
        self.assertTrue(validate_sim_state(snap))
        del snap["smith_work"]["hot_uid"]
        self.assertFalse(validate_sim_state(snap))
        self.assertFalse(burning(LivingWorldState.from_dict(snap), now, pot, SMELTER))
        case.cast()
        self.assertNotIn(pot, lights(sim))
        case.act(FURNACE, "heat", "core:iron_bloom")
        self.assertIn(furnace, lights(sim))
        case.act(FURNACE, "wait")
        self.assertIn(furnace, lights(sim))
        case.act(FURNACE, "lift")
        self.assertNotIn(furnace, lights(sim))

    def test_kiln_waits_for_last_hot_shelf(self):
        sim, *_ = test_kilns.training_ground(self)
        test_kilns.workshop(sim)
        self.assertNotIn("kiln", lights(sim))
        test_kilns.load_piece(sim)
        test_kilns.load_piece(sim)
        first, last = sim.state.kiln_loads["kiln"][:2]
        self.assertGreater(last["start"], first["start"])
        sim.clock.minute = first["start"] + kilns.FIRING
        self.assertIn("kiln", lights(sim))
        sim.clock.minute = last["start"] + kilns.FIRING
        self.assertNotIn("kiln", lights(sim))
        self.assertIsNone(last["cracked"])

    def test_only_a_present_working_npc_lights_the_station(self):
        sim, *_ = test_kilns.training_ground(self)
        test_kilns.workshop(sim)
        plan = sim.interiors.current_plan()
        worker = Box(alive=True, tasks=[dict(reservation_uid="shift")])
        row = Box(actor_uid="worker", target_uid="kiln", metadata={"space_id":plan.uid},
                  status="reserved", started_minute=sim.clock.minute, duration_minutes=8, expires_minute=-1)
        sim.state.npcs["worker"] = worker
        sim.state.activity_reservations["shift"] = row
        with mock.patch.object(sim.interiors,"actors_in_space",return_value=[("worker",None)]):
            self.assertNotIn("kiln", lights(sim))
            row.status = "active"
            self.assertIn("kiln", lights(sim))
            worker.alive = False
            self.assertNotIn("kiln", lights(sim))
            worker.alive = True
            sim.clock.minute += 8
            self.assertNotIn("kiln", lights(sim))

    def test_smoke_uses_live_clips_and_bounded_frames(self):
        cell = (3,5,0)
        snap = Box(camera=Box(scale=40), current_cells={cell},
                   fires=[Box(cell=cell,vent="pile",embers=True)])
        box = (100,160,140,200)
        cmd = SpriteCommand("object:pile","coal",1,bytes(4),1,1,box,(box,))
        self.assertFalse(smoke.vents(snap,[replace(cmd,remembered=True)]))
        sources = smoke.vents(snap,[cmd])
        self.assertEqual(sources[0][2],(box,))
        first, later = [], []
        smoke.append_smoke(first,sources,0)
        smoke.append_smoke(later,sources,.5)
        self.assertNotEqual(first[0].rgba,later[0].rgba)
        self.assertEqual(len(first[0].rgba),4*smoke.WIDTH*smoke.HEIGHT)
        self.assertLess(first[0].opacity, .7)
        snap.current_cells.clear()
        self.assertFalse(smoke.vents(snap,[cmd]))
        art = ("hearth",1,bytes([240,112,8,255,35,42,51,255,255,252,204,255]),3,1)
        cold = smoke.cold_source(art)
        self.assertNotEqual(cold[0],art[0])
        self.assertLess(cold[2][0],100)
        self.assertEqual(cold[2][3:8],art[2][3:8])
        self.assertLess(cold[2][8],100)

"""Resident nutrition batches must preserve the per-NPC decision and mutation order."""
from array import array
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import Mock
import sys
import ctypes as ct

from tests.test_blood_society import _session
from tools.blood_terrain.society import society_batches
from tools.blood_terrain.worker import LIBRARY, RESIDENT_WINDOW, terrain_worker, _resident_hours
from worldseed.systems import npc_metabolism
from worldseed.systems.state import NPCState


def village(count):
    sim = _session()
    actors = sim.state.npcs
    actors.clear()
    for i in range(count):
        uid = 'n'+str(i)
        npc = NPCState(uid, 'Villager', 34, 'smith' if i%2 else 'merchant', [], i, 0, 0, 't', 'f')
        actors[uid] = npc
        npc.thirst, npc.rest = i%101, (i*13)%101
        npc.work_assignment_day, npc.work_hours_today = 0, i%12
        if i%3:
            npc.tasks = [dict(kind='move')]
        if i%4:
            body = npc_metabolism.body_for(npc)
            body.update(stomach_ml=80+i, digest_calories=15*i, digest_protein=i%30,
                        effort=i%100, energy=15*i)
    return sim


def advance(sim, minute, *, change=False):
    actors = sim.state.npcs
    households = SimpleNamespace(manages_meals=lambda npc: True)
    seen = []
    for npc in npc_metabolism.hourly_residents(actors.values(), households, minute):
        if change and not seen:
            # Earlier actors can share food or water before a later NPC takes a turn.
            npc_metabolism.drink(actors['n3'],12)
        npc_metabolism.advance_hour(npc, minute)
        seen.append(npc.uid)
    return seen


class ResidentTransportTests(TestCase):
    def test_missing_or_corrupt_reply_replays_each_actor_once(self):
        for broken in (TimeoutError(), (array('i',[0]*23*7),0)):
            expected, sim = village(7), village(7)
            order = advance(expected,60)
            client = Mock()
            client.simulation.side_effect=[broken]
            with society_batches(sim,client) as stats:
                self.assertEqual(advance(sim,60),order)
            self.assertEqual(client.simulation.call_count,1)
            self.assertEqual(stats['errors'],1)
            self.assertEqual(expected.state.to_dict(),sim.state.to_dict())

    def test_bad_shape_rejected_before_native_call(self):
        fn, trap = Mock(), Mock()
        params = (ct.c_int32*5)(0,2,1,0,2)
        with self.assertRaises(ValueError):
            _resident_hours(fn, trap, params, (ct.c_int32*45)(), (ct.c_int32*46)())
        fn.assert_not_called()
        trap.assert_not_called()


@skipUnless(sys.platform == 'win32' and LIBRARY.is_file(), 'optional Blood terrain DLL unavailable')
class ResidentBatchTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = cls.enterClassContext(terrain_worker())

    def test_two_windows_and_repeated_hours_keep_the_exact_python_result(self):
        expected, sim = village(RESIDENT_WINDOW+5), village(RESIDENT_WINDOW+5)
        minutes = (60,120,120,420)
        order = [advance(expected,m) for m in minutes]
        with society_batches(sim,self.worker,verify=True) as stats:
            self.assertEqual([advance(sim,m) for m in minutes],order)
        self.assertEqual(sim.state.to_dict(),expected.state.to_dict())
        self.assertEqual(stats['residents'],6)
        self.assertEqual((stats['verified'],stats['errors'],stats['fallback']),(6,0,0))

    def test_changed_inputs_use_a_fresh_row_without_double_charging(self):
        expected, sim = village(7), village(7)
        advance(expected,120,change=True)
        with society_batches(sim,self.worker,verify=True) as stats:
            advance(sim,120,change=True)
        self.assertEqual(stats['residents'],2)
        self.assertEqual(sim.state.to_dict(),expected.state.to_dict())

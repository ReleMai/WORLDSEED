"""An NPC's timetable, observed work and carried cargo have distinct owners."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from tests import test_interior_engine as indoor
from tests.test_ui_rc2 import _fake_term
from tools.reference_scene_fixtures import build_fixture
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems.interior_state import InteriorActor, InteriorRect
from worldseed.systems.state import ActivityReservationState, NPCState
from worldseed.ui.interior_inspection import interior_look_screen
from worldseed.ui.npc_activity import current_activity
from worldseed.ui.screens import npc_detail_screen


class ObservedWorkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        fixture = build_fixture('camp', self.registry, Path(folder), width=640, height=480, zoom=28)
        self.addCleanup(fixture.close)
        self.sim = sim = fixture.sim
        self.ctx = SimpleNamespace(sim=sim, entities=sim.entities, player_id=sim.player_id,
                                   registry=self.registry)
        self.target = pos = sim.player_pos.moved(1,0)
        self.worker = worker = NPCState('npc:ada', 'Ada', 28, 'farmer', [], pos.x,pos.y,pos.z,'','')
        sim.state.npcs[worker.uid] = worker
        sim.npcs._index_npc(worker)
        sim.state.introduced_npcs = sim.state.discovered_npcs = [worker.uid]
        sim.state.clock_minute = sim.clock.minute = 1443
        self.reservation = row = ActivityReservationState(
            'private:slot', worker.uid, '', 'work', 'harvest', 'private:affordance',
            'private:plot', 'farm', pos.x,pos.y,pos.z,pos.x,pos.y,pos.z,
            1420, 12, status='active', started_minute=1438, expires_minute=1600)
        sim.state.activity_reservations[row.uid] = row
        worker.tasks = [dict(kind='activity', action='farm_harvest', crop_id='core:wheat',
                             reservation_uid=row.uid)]

    def test_active_harvest_crosses_midnight_and_keeps_schedule_separate(self):
        sim, npc = self.sim, self.worker
        before = sim.state.to_dict()
        profile = app._npc_profile_data(sim,npc,'overview')
        self.assertEqual(profile['summary']['activity'], 'Harvesting')
        self.assertIn(('Crop','Wheat'), profile['tabs']['overview'])
        self.assertIn(('Progress','7 min left'), profile['tabs']['overview'])
        self.assertIn('Sleep', profile['summary']['schedule'])
        page = npc_detail_screen(sim,npc.uid,width=38)
        self.assertIn('7 min left', page)
        self.assertNotIn('private:', page)
        self.assertTrue(all(len(line)<=38 for line in page.splitlines()))
        with patch.object(app, '_select', return_value=None) as popup:
            app._world_context_menu(self.ctx, _fake_term([]), self.target)
        self.assertEqual(popup.call_args.kwargs['subtitle'], 'Harvesting · Wheat · 7 min left')
        self.assertEqual(before, sim.state.to_dict())

    def test_reserved_cancelled_expired_or_foreign_work_never_shows_progress(self):
        row = self.reservation
        for status, owner, expiry in (('reserved',self.worker.uid,1600),
                                      ('cancelled',self.worker.uid,1600),
                                      ('active','stranger',1600), ('active',self.worker.uid,1442)):
            row.status, row.actor_uid, row.expires_minute = status,owner,expiry
            self.assertFalse(current_activity(self.sim,self.worker).rows)

    def test_crafting_displays_product_without_leaking_inputs_or_completing_it(self):
        self.worker.tasks[0].update(action='baker_work', crop_id='', process_id='core:bread_baking',
                                    on_complete='profession_process', inputs={'private:flour':3})
        before = self.sim.state.to_dict()
        activity = current_activity(self.sim,self.worker)
        self.assertIn(('Making',self.registry.items['core:bread'].name), activity.rows)
        self.assertNotIn('private', activity.brief)
        self.assertEqual(before, self.sim.state.to_dict())

    def test_requests_are_not_cargo_and_old_goals_do_not_fake_current_work(self):
        npc = self.worker
        npc.inventory = {'core:wood':2}
        npc.tasks = [dict(kind='move',commerce_task=True),
                     dict(kind='perform',action='commerce_sell',items={'core:wood':8,'core:stone':5})]
        self.assertEqual(current_activity(self.sim,npc).rows,
                         (('Carrying',self.registry.items['core:wood'].name+' ×2'),))
        npc.tasks[1]['action']='commerce_buy'
        self.assertFalse(current_activity(self.sim,npc).rows)
        npc.tasks=[dict(kind='social',target='private:friend',started_minute=1439,complete_minute=1454)]
        self.assertEqual(current_activity(self.sim,npc).brief,'Talking · 11 min left')
        npc.tasks=[]
        self.assertEqual(current_activity(self.sim,npc).brief, 'Idle')

    def test_secondhand_identity_and_past_sight_do_not_show_live_work(self):
        self.sim.state.introduced_npcs=[]
        self.assertEqual(current_activity(self.sim,self.worker).brief,'Unknown')
        self.assertNotIn('Harvesting',npc_detail_screen(self.sim,self.worker.uid))
        self.sim.state.introduced_npcs=[self.worker.uid]
        self.sim._visible_tile_set=set()
        self.assertEqual(current_activity(self.sim,self.worker).brief,'Out of sight')
        self.assertNotIn('Harvesting',npc_detail_screen(self.sim,self.worker.uid))


class IndoorObservationTests(unittest.TestCase):
    prepared_simulation = indoor.InteriorEngineTests.prepared_simulation

    def test_observe_household_routine_through_indoor_look_and_context_only_in_sight(self):
        sim,plan = self.prepared_simulation()
        viewer = sim.interiors.player_presence()
        npc = NPCState('npc:ada','Ada',28,'farmer',[],0,0,0,'','')
        sim.state.npcs[npc.uid] = npc
        sim.state.introduced_npcs = sim.state.discovered_npcs = [npc.uid]
        actor = InteriorActor(plan.uid,viewer.x+500,viewer.y,action='resting')
        sim.interiors._put_actor(npc.uid,actor)
        ctx = SimpleNamespace(sim=sim,player_id=sim.player_id)
        for visible in (True,False):
            if not visible:
                plan.walls.append(InteriorRect(viewer.x+240,viewer.y-300,20,600))
            before = sim.state.to_dict()
            page = interior_look_screen(sim,sim.registry,width=42)
            self.assertEqual('Ada · Resting' in page,visible)
            self.assertTrue(all(len(line)<=42 for line in page.splitlines()))
            with patch.object(app,'_select',return_value=None) as popup:
                app._interior_context_menu(ctx,_fake_term([]),actor.x,actor.y)
            self.assertEqual('Ada · Resting' in str(popup.call_args.args[2]),visible)
            if visible:
                labels = [key for key, _ in popup.call_args.args[2]]
                inspect = labels.index('inspect_npc:' + npc.uid)
                term = _fake_term([f'UI_SELECT:{inspect}', 'UI_SELECT:0', 'ESC', 'ESC'], size=(55, 18))
                app._interior_context_menu(ctx,term,actor.x,actor.y)
                self.assertFalse(term.keys)
                self.assertIn('Current activity: Resting', '\n'.join(term.frames))
            self.assertEqual(before,sim.state.to_dict())

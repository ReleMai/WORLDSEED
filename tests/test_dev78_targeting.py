"""Current sight and stable identity are required after every live menu wait."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
from unittest import TestCase
from unittest.mock import patch

from tests.test_ui_rc2 import _fake_term
from tools.reference_scene_fixtures import build_fixture
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.sim.commands import AimCommand, RangedAttackCommand
from worldseed.systems.state import CreatureState, NPCState, RoofState, pos_key
from worldseed.ui.combat_range import melee_overlay, ranged_overlay, visible_animals


class LiveTargetTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        fixture = build_fixture('camp',self.registry,Path(folder),width=640,height=480,zoom=28)
        self.addCleanup(fixture.close)
        self.sim = sim = fixture.sim
        self.ctx = SimpleNamespace(sim=sim,player_id=sim.player_id,entities=sim.entities,registry=self.registry)
        self.target = p = sim.player_pos.moved(1,0)
        self.key = pos_key(p.x,p.y,p.z)
        self.animal = CreatureState('first','core:wolf',p.x,p.y,p.z,9)
        sim.state.creatures['first'] = self.animal
        sim.entities.get(sim.player_id,Inventory).add('core:short_bow',1)
        sim.state.player_readied_weapon = 'core:short_bow'
        self.term = _fake_term([])

    def test_world_context_rejects_hidden_motion_even_when_old_cell_still_visible(self):
        for action in ('observe_animal','attack_animal','aim_animal','shoot_animal'):
            def move(_term,_title,rows,**kwargs):
                self.assertIn(action,dict(rows))
                self.animal.x += 1
                self.sim.visible_tiles_set.discard(pos_key(self.animal.x,self.animal.y,0))
                return action
            self.animal.x = self.target.x
            with self.subTest(action=action), patch.object(app,'_select',side_effect=move), \
                    patch.object(self.sim,'execute') as command:
                message = app._world_context_menu(self.ctx,self.term,self.target)
                self.assertIn(self.key,self.sim.visible_tiles_set)
                self.assertIn('no longer visible',message)
                command.assert_not_called()

    def test_world_context_rejects_a_removed_npc_even_at_the_same_position(self):
        p = self.target
        npc = NPCState('traveler','Maren',30,'farmer',[],p.x,p.y,p.z,'','')
        self.sim.state.npcs[npc.uid] = npc
        self.sim.npcs._index_npc(npc)
        def remove(_term,_title,rows,**kwargs):
            self.assertIn('talk_npc',dict(rows))
            del self.sim.state.npcs[npc.uid]
            return 'talk_npc'
        with patch.object(app,'_select',side_effect=remove),patch.object(app,'_talk_action') as talk:
            self.assertIn('out of view',app._world_context_menu(self.ctx,self.term,p))
            talk.assert_not_called()

    def test_follow_moving_speaker_without_changing_who_was_clicked(self):
        sim = self.sim
        sim.state.creatures.pop('first')
        p = self.target.moved(1,0)
        npc = NPCState('traveler','Maren',30,'farmer',[],p.x,p.y,p.z,'','')
        sim.state.npcs[npc.uid] = npc
        sim.npcs._index_npc(npc)
        sim.visible_tiles_set.add(pos_key(p.x,p.y,p.z))

        def walk(world, actor, pos, *, budget, target_moved):
            self.assertEqual(pos, p)
            self.assertFalse(target_moved())
            npc.x -= 1
            sim.npcs._index_npc(npc)
            self.assertTrue(target_moved())
            return 1,''

        with patch.object(app,'_select',return_value='talk_npc'), \
                patch.object(app,'_prepare_player_walk',return_value=True), \
                patch('worldseed.ui.auto_pickup.walk_to_visible_target',side_effect=walk) as approach, \
                patch.object(app,'_talk_action') as talk:
            app._world_context_menu(self.ctx,self.term,p)
            approach.assert_called_once()
            talk.assert_called_once_with(self.ctx,self.term,npc.uid)

    def test_fresh_context_uses_the_selected_uid_once(self):
        with patch.object(app,'_select',return_value='shoot_animal'),patch.object(self.sim,'execute') as command:
            app._world_context_menu(self.ctx,self.term,self.target)
        command.assert_called_once_with(RangedAttackCommand(self.sim.player_id,'first'))

    def test_hunting_melee_and_shield_cannot_switch_to_a_replacement_during_input(self):
        sim = self.sim
        def replace():
            del sim.state.creatures['first']
            p = self.target
            sim.state.creatures['second'] = CreatureState('second','core:wolf',p.x,p.y,0,9)
            return '\r'
        for route,weapon in ((app._hunt_action,'core:short_bow'),(app._melee_attack_action,''),
                             (app._shield_bash_action,'')):
            sim.state.creatures.pop('second',None)
            sim.state.creatures['first']=self.animal
            sim.state.player_readied_weapon=weapon
            with self.subTest(route=route), patch.object(app,'_present_game_frame'), \
                    patch.object(sim.combat,'equipped_shield',return_value=SimpleNamespace(name='Shield')), \
                    patch.object(self.term,'read_key',side_effect=replace),patch.object(sim,'execute') as command:
                self.assertIn('no longer visible',route(self.ctx,self.term))
                command.assert_not_called()

    def test_steady_does_not_follow_target_under_fog(self):
        sim = self.sim
        def hide(cmd):
            self.assertIsInstance(cmd,AimCommand)
            self.animal.x += 1
            sim.visible_tiles_set.discard(pos_key(self.animal.x,self.animal.y,0))
        with patch.object(app,'_present_game_frame') as draw,patch.object(sim,'execute',side_effect=hide) as command:
            app._hunt_action(self.ctx,_fake_term(['t','ESC']),self.target)
        command.assert_called_once()
        self.assertEqual(draw.call_args.args[4],self.target)
        self.assertIn('No animal',draw.call_args.args[3])

    def test_known_but_unseen_or_covered_animals_never_supply_cursor_targets(self):
        sim,p = self.sim,self.target
        self.assertTrue(visible_animals(sim,p))
        sim.state.roofs[self.key]=RoofState('core:roof',p.x,p.y,0)
        self.assertFalse(visible_animals(sim,p))
        del sim.state.roofs[self.key]
        sim.visible_tiles_set.discard(self.key)
        self.assertIn(self.key,sim.discovered_tiles_set)
        with patch.object(sim.state.creatures,'values',side_effect=AssertionError('world scan')):
            self.assertFalse(visible_animals(sim,p))
            for overlay in (ranged_overlay(sim,self.registry.items['core:short_bow'],p),
                            melee_overlay(sim,None,p)):
                self.assertFalse(any((c['x'],c['y'])==(p.x,p.y) for c in overlay['cells']))

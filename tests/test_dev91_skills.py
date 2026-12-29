"""Practice has a cost. Looking at a journal has none."""
from copy import deepcopy
import os
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import npc_at, prepared_engine
from tests.test_homestead_access import reload_engine
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import CraftCommand, PracticeSkillCommand
from worldseed.sim.work_duration import player_recipe_minutes
from worldseed.systems import skills, fighting
from worldseed.systems.skill_catalog import SKILLS, SPECIALTIES, ATTRIBUTES
from worldseed.systems.state import LivingWorldState
from worldseed.ui import skill_journal as journal
from worldseed.ui.session import NavigationStack, RouteState


class SkillTrainingTests(unittest.TestCase):
    def test_real_crafting_trains_the_trade_and_technique_once(self):
        sim,_ = prepared_engine(self)
        inv = sim.entities.get(sim.player_id,Inventory)
        sim.state.player_crafting_discovery_enabled = True
        sim.crafting.record_recipe('core:stone_flake')
        with patch.object(sim,'_advance_time'),patch.object(sim,'_post_action'):
            sim.execute(CraftCommand(sim.player_id,'core:stone_flake',batches=2))
            self.assertEqual(inv.count('core:stone_flake'),4)
            self.assertEqual(inv.count('core:stone'),0)
            self.assertEqual(sim.state.player_skill_checks,{'knapping':1,'crafting':1})
            self.assertGreaterEqual(skills.points(sim.state,'knapping'),8)
            sim.execute(CraftCommand(sim.player_id,'core:stone_flake'))
            self.assertEqual(sim.state.player_skill_checks,{'knapping':1,'crafting':1})

    def test_social_gamble_uses_the_roll_and_one_shared_daily_attempt(self):
        from worldseed.systems.conversation import _personal
        sim,_ = prepared_engine(self)
        npc = npc_at('neighbor',(9,10,0))
        _,_,success = skills.check(sim,'lying',12,npc.uid)
        _personal(sim,npc,'bluff')
        first = npc.relationships['player']['trust']
        self.assertEqual(first,3 if success else -4)
        _personal(sim,npc,'flatter')
        self.assertEqual(npc.relationships['player']['trust'],first)
        self.assertEqual(sim.state.player_skill_checks,{'lying':1})

    def test_catalog_links_real_recipes_and_attributes(self):
        sim,_ = prepared_engine(self)
        old = set(sim.state.player_skills)|set(skills.LEGACY)|{'cooking','smithing'}
        self.assertGreater(len(set(SKILLS)-old),100)
        self.assertGreaterEqual(len(ATTRIBUTES),10)
        self.assertEqual(set(ATTRIBUTES),{s.attribute for s in SKILLS.values()})
        self.assertEqual(set(sim.registry.recipes),set(SPECIALTIES))
        self.assertTrue(all(s.action and s.title for s in SKILLS.values()))
        self.assertEqual(len(SKILLS),sum(len(journal.rows_for(sim,g)) for g in journal.GROUPS))

    def test_drill_is_paid_success_or_rejected_without_progress(self):
        sim,_ = prepared_engine(self)
        vitals = sim.entities.get(sim.player_id,Vitals)
        vitals.stamina = 6
        cmd = PracticeSkillCommand(sim.player_id,'knives')
        with patch.object(sim,'_advance_time') as advance,patch.object(sim,'_post_action'):
            sim.execute(cmd)
            advance.assert_called_once_with(30)
            self.assertEqual(vitals.stamina,0)
            self.assertGreaterEqual(sim.state.player_skill_xp['knives'],5)
            sim.execute(cmd)
            vitals.stamina = 100
            sim.execute(PracticeSkillCommand(sim.player_id,'not_a_skill'))
            sim.state.player_skills['knives'] = 2
            sim.execute(cmd)
            with patch.object(sim,'combat_active',return_value=True):
                sim.execute(PracticeSkillCommand(sim.player_id,'swords'))
            advance.assert_called_once_with(30)
            self.assertEqual(sim.state.player_skill_checks,{'knives':1})
            self.assertEqual(vitals.stamina,100)

    def test_apprenticeship_unlocks_patterns_and_improves_work(self):
        sim,db = prepared_engine(self)
        state = sim.state
        state.player_crafting_discovery_enabled = True
        recipe = sim.registry.recipes['core:wood_storage_box']
        untrained = player_recipe_minutes(sim,recipe,0,0)
        with patch.object(sim,'_player_station_ids',return_value=set()):
            sim._craft(CraftCommand(sim.player_id,recipe.id))
        self.assertFalse(state.player_skill_log)
        state.player_attribute_xp['creativity'] = 4
        for _ in range(26):
            skills.finish_recipe(sim,recipe,3)
        self.assertGreaterEqual(state.player_skills['carpentry'],4)
        self.assertIn(recipe.id,state.player_discovered_recipes)
        self.assertIn(recipe.id,state.player_unseen_recipes)
        self.assertGreater(state.player_attributes['creativity'],5)
        self.assertLess(player_recipe_minutes(sim,recipe,0,0),untrained)
        self.assertEqual(len(state.player_skill_log),skills.HISTORY)
        restored,_ = reload_engine(self,sim,db)
        for key in ('player_skill_log','player_skill_xp','player_skills','player_attributes',
                    'player_attribute_xp','player_skill_checks'):
            self.assertEqual(getattr(restored.state,key),getattr(state,key))
        self.assertEqual(skills.check(restored,'carpentry',16),skills.check(sim,'carpentry',16))

    def test_legacy_defaults_and_bad_data(self):
        raw = LivingWorldState().to_dict()
        raw['player_attributes'] = {'intellect':7}
        raw['player_skills'] = {'fishing':3}
        raw['player_fishing_xp'] = 8
        for name in ('player_skill_xp','player_skill_checks','player_attribute_xp','player_skill_log'):
            raw.pop(name)
        state = LivingWorldState.from_dict(raw)
        self.assertEqual(state.player_attributes['intellect'],7)
        self.assertEqual(state.player_attributes['memory'],5)
        self.assertEqual(state.player_skills['fishing'],3)
        self.assertEqual(skills.points(state,'fishing'),8)
        self.assertEqual(skills.validate(raw),[])
        for name,value in [('player_skill_log',[{'die':23}]),('player_skill_xp',{'stealth':-1}),
                           ('player_attribute_xp',{'focus':True}),('player_skill_checks',{'invented':4})]:
            self.assertTrue(any('skill' in error or 'attribute' in error for error in
                                validate_sim_state({**raw,name:value})))

    def test_weapon_and_language_training_affect_matching_actions(self):
        sim,_ = prepared_engine(self)
        blade = sim.registry.items['core:iron_sword']
        axe = sim.registry.items['core:stone_axe']
        before = skills.language_bonus(sim)
        for _ in range(6):
            fighting.train(sim,blade,False,'Precise',True)
            skills.practice(sim,'linguistics',5)
        self.assertGreater(skills.language_bonus(sim),before)
        self.assertGreater(fighting.training_bonus(sim,blade,False,'Normal'),0)
        self.assertEqual(fighting.training_bonus(sim,axe,False,'Normal'),0)
        self.assertGreater(fighting.training_bonus(sim,axe,False,'Precise'),0)

    def test_journal_mouse_keys_navigation_and_explicit_confirmation(self):
        try:
            from worldseed.ui.pygame_terminal import PygameTerminal
            import pygame
        except ImportError:
            self.skipTest('Pygame unavailable')
        sim,_ = prepared_engine(self)
        nav = NavigationStack(RouteState('parent','Parent',selected=2,scroll=3))
        before = deepcopy(sim.state.to_dict())
        with patch.dict(os.environ,{'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}):
            term = PygameTerminal(800,500)
            term.enter()
            try:
                with patch.object(term,'read_key',side_effect=['BOOK:tab:Crafting','DOWN','ENTER','RIGHT',
                        'LEFT','BOOK:drill','ESC','PGDN','BOOK:later','ESC','ESC']):
                    journal.show(term,sim,nav)
                self.assertEqual(nav.depth,1)
                self.assertEqual((nav.current.selected,nav.current.scroll),(2,3))
                self.assertEqual(before,sim.state.to_dict())
                with patch.object(term,'read_key',side_effect=['BOOK:tab:Combat','BOOK:row:3',
                        'BOOK:drill','ENTER','ESC','ESC']),patch.object(sim,'_advance_time'),patch.object(sim,'_post_action'):
                    journal.show(term,sim,nav)
                self.assertEqual(sim.state.player_skill_checks,{'swords':1})
            finally:
                term.restore()

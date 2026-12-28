"""Field windows and player choices exercised without building a new world."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.sim.commands import LessonCommand
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.mentoring import lessons, teach
from worldseed.systems.state import LivingWorldState, NPCState
from worldseed.ui import startup_options as options, temperature
from worldseed.ui.character_sheet import part_report, diet_history


class FieldLessons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.npc = NPCState('test:vera', 'Vera', 39, 'merchant', [], 1, 1, 0, 'town', 'council')
        uid = self.npc.uid
        state = LivingWorldState(npcs={uid:self.npc}, discovered_npcs=[uid], introduced_npcs=[uid])
        state.player_crafting_discovery_enabled = True
        self.sim = SimpleNamespace(state=state, player_id=1, clock=SimpleNamespace(minute=910),
                                   registry=self.registry, crafting=CraftingSystem(state, self.registry),
                                   _conversation_target=lambda n,notify:state.npcs.get(n))

    def study(self, topic):
        return teach(self.sim, LessonCommand(1, self.npc.uid, topic))

    def test_practice_requires_contact_and_remembers_day_and_reply(self):
        sim = self.sim
        before = sim.state.to_dict()
        self.assertIn('skill:trading', [p.key for p in lessons(sim,self.npc)[0]])
        with patch.object(sim,'_conversation_target',return_value=None):
            self.assertEqual(self.study('skill:trading')[1],0)
        self.assertEqual(sim.state.to_dict(),before)
        reply,cost = self.study('skill:trading')
        self.assertEqual(cost,15)
        saved = LivingWorldState.from_dict(sim.state.to_dict())
        self.assertEqual(saved.player_skills['trading'],1)
        self.assertEqual(saved.conversation_notes[-1]['reply'],reply)
        self.assertEqual(saved.npcs[self.npc.uid].relationships['player']['lesson_day'],0)
        self.assertIn('today',self.study('skill:trading')[0])
        self.assertEqual(sim.state.player_skills['trading'],1)

    def test_knowledge_has_prerequisites_and_teachers_may_decline(self):
        self.npc.occupation = 'miner'
        self.npc.knowledge = ['tech:steelmaking']
        self.sim.state.player_knowledge = []
        self.assertEqual(self.study('lore:tech:steelmaking')[1],0)
        self.npc.traits = ['suspicious']
        self.assertEqual(self.study('lore:tech:mining')[1],0)
        self.npc.relationships['player'] = {'trust':8}
        self.assertEqual(self.study('lore:tech:mining')[1],20)
        self.assertEqual(self.sim.state.player_knowledge,['tech:mining'])

    def test_worker_demonstration_unlocks_registered_pattern_without_a_product(self):
        self.npc.relationships['player'] = {'trust':12}
        for job in sorted({p.occupation for p in self.registry.settlement_processes.values()}):
            self.npc.occupation = job
            options_ = [p.key for p in lessons(self.sim,self.npc)[0] if p.key.startswith('recipe:')]
            if options_:
                break
        self.assertTrue(options_)
        recipe = options_[0].split(':',1)[1]
        self.assertFalse(self.sim.crafting.recipe_is_discovered(recipe))
        self.assertEqual(self.study(options_[0])[1],25)
        self.assertTrue(self.sim.crafting.recipe_is_discovered(recipe))
        self.assertIn(recipe, self.sim.state.player_unseen_recipes)
        self.assertEqual(self.study(options_[0])[1],0)


class FieldWindows(unittest.TestCase):
    def test_health_filters_sites_and_reflows_meal_records_without_writes(self):
        state = LivingWorldState()
        state.player_diet_history = [dict(name='Fish',minute=10,calories=192,protein=28,groups={'protein':16})]
        state.player_body_parts['left_arm'] = 71
        sim = SimpleNamespace(state=state,clock=SimpleNamespace(minute=80))
        before = state.to_dict()
        self.assertIn('71/100',part_report(state,'left_arm'))
        self.assertNotIn('71/100',part_report(state,'right_arm'))
        self.assertIn('Protein 28g',diet_history(sim))
        self.assertIn('1 h 10 min',diet_history(sim))
        self.assertEqual(before,state.to_dict())

    def test_temperature_round_trip_preserves_other_options(self):
        self.addCleanup(temperature.set_unit,'Celsius')
        term = SimpleNamespace(_reduced_motion=False)
        with TemporaryDirectory() as path, patch.object(options,'OPTIONS_PATH',Path(path)/'display.json'):
            options.OPTIONS_PATH.write_text('{"zoom":40, "other":12}',encoding='utf8')
            options.load_options(term)
            self.assertEqual(temperature.display_temperature(10),'10°C')
            options.change_option(term,'temperature',1)
            options.load_options(term)
            self.assertEqual(temperature.display_temperature(10),'50°F')
            self.assertEqual(term._tile_px,40)
            self.assertIn('other',options.OPTIONS_PATH.read_text())

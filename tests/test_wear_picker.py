"""Choose a side from the pack before committing an equipment command."""
from copy import deepcopy
from unittest import TestCase

from tests.test_homestead_safety import prepared_engine
from tests.test_meal_ui import Keys
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.sim.commands import EquipCommand
from worldseed.ui.health_menu import choose_health_action
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.stock_browser import matches
from worldseed.ui.wear_picker import choose_wear


class WearPicker(TestCase):
    def setUp(self):
        sim, db = prepared_engine(self)
        self.sim = sim
        sim._ensure_nearby_world = lambda *a, **kw: None
        self.ctx = app.GameContext(db, sim.registry, sim.world, sim.entities, sim, sim.player_id)
        self.bag = sim.entities.get(sim.player_id, Inventory)
        self.bag.items.clear()
        sim.state.player_equipment.clear()

    def test_picker_defaults_to_free_side_and_cancels_without_wearing(self):
        sim = self.sim
        glove = sim.registry.items['core:leather_glove']
        self.bag.add(glove.id, 1)
        sim.state.player_equipment['left_hand'] = glove.id
        before = deepcopy(sim.state.to_dict()), dict(self.bag.items), sim.turn
        term = Keys('ESC', size=(36, 12))
        self.assertIsNone(choose_wear(sim, term, glove))
        self.assertIn('Left hand', term.frames[0])
        self.assertIn('Right hand', term.frames[0])
        self.assertTrue(all(len(s) <= 36 for s in term.frames[0].splitlines()))
        self.assertLessEqual(len(term.frames[0].splitlines()), 12)
        self.assertEqual(choose_wear(sim, Keys('\r'), glove), EquipCommand(sim.player_id, glove.id, 'right_hand'))
        self.assertEqual(before, (sim.state.to_dict(), self.bag.items, sim.turn))
        for side in ('right hand', 'left hand'):
            self.assertTrue(matches(glove, side))

    def test_pair_replacement_warning_and_terminal_gear_choice(self):
        sim = self.sim
        sim.state.player_equipment['hands'] = 'core:riveted_work_gloves'
        self.bag.add('core:leather_glove', 1)
        term = Keys('5', '1', '2')
        result = choose_health_action(self.ctx, term)
        self.assertEqual(result, EquipCommand(sim.player_id, 'core:leather_glove', 'right_hand'))
        self.assertIn('Remove pair', term.frames[-1])
        self.assertEqual(sim.state.player_equipment, {'hands': 'core:riveted_work_gloves'})
        mitts = sim.registry.items['core:wool_lined_mitts']
        self.assertEqual(choose_wear(sim, Keys(), mitts), EquipCommand(sim.player_id, mitts.id))

    def test_terminal_pack_can_choose_the_right_foot_first(self):
        self.bag.add('core:hide_shoe', 2)
        app._inventory_menu(self.ctx, Keys('2', '1', '3', '2'))
        self.assertEqual(self.sim.state.player_equipment, {'right_foot': 'core:hide_shoe'})
        self.assertEqual(self.bag.count('core:hide_shoe'), 1)
        self.assertTrue(matches(self.sim.registry.items['core:walking_boot'], 'right foot'))

    def test_graphical_pack_offers_both_pointer_targets(self):
        self.bag.add('core:walking_boot', 2)
        term = PygameTerminal(640, 480)
        term.enter()
        self.addCleanup(term.restore)
        actions = iter(('UI_ACTION:use', 'UI_SELECT:1', 'ESC'))

        def read():
            token = next(actions)
            if token == 'UI_SELECT:1':
                for target in ('UI_SELECT:0', 'UI_SELECT:1'):
                    rect = next(rect for rect, key in term._pointer_targets if key == target)
                    self.assertTrue(term.screen.get_rect().contains(rect))
                    self.assertEqual(term._hit_token(rect.center), target)
            return token

        term.read_key = read
        app._inventory_menu(self.ctx, term)
        self.assertEqual(self.sim.state.player_equipment, {'right_foot': 'core:walking_boot'})
        self.assertEqual(self.bag.count('core:walking_boot'), 1)

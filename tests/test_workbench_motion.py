"""Discovery feedback runs on UI frames, never on its own input or game clock."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory
from worldseed.sim.commands import DiscoveryPotCommand
from worldseed.ui.pointer import WindowCloseRequested
from worldseed.ui.pygame_terminal import PygameTerminal


@unittest.skipUnless(PygameTerminal.available(), 'requires pygame-ce')
class WorkbenchMotionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            'SDL_VIDEODRIVER': 'dummy', 'SDL_AUDIODRIVER': 'dummy',
            'WORLDSEED_REDUCED_MOTION': '0',
        }))
        self.term = PygameTerminal(900, 620)
        self.term.enter()
        self.addCleanup(self.term.restore)
        self.pg = self.term.pg
        self.pg.event.clear()
        self.term._set_input_mode('ui')
        self.term._current_presentation = 'discovery_pot'
        self.slots = [self.pg.Rect(60 + 42 * i, 80, 40, 44) for i in range(5)]
        self.result = self.pg.Rect(90, 290, 44, 44)

    def paint(self, now):
        with patch.object(self.pg.time, 'get_ticks', return_value=now):
            self.term._paint_discovery_motion(self.slots, self.result)

    def reveal(self):
        self.term.animate_discovery_pot(('core:brush',) * 2, 'Plant cordage')
        self.paint(100)

    def test_live_experiment_charges_same_ticks_as_terminal_without_consuming_input(self):
        outcomes = []
        for graphical in (False, True):
            sim, _ = prepared_engine(self)
            sim.state.player_crafting_discovery_enabled = True
            inventory = sim.entities.get(sim.player_id, Inventory)
            if graphical:
                sim._action_progress_callback = lambda command, total, advance: (
                    self.term.present_timed_action(command, total, advance,
                                                   lambda: self.fail('unexpected progress redraw')))
                self.pg.event.post(self.pg.event.Event(self.pg.KEYDOWN, key=self.pg.K_ESCAPE, unicode=''))
            with (patch.object(sim, '_ensure_nearby_world'),
                  patch.object(sim.npcs, 'tick_update', wraps=sim.npcs.tick_update) as ticks):
                sim.execute(DiscoveryPotCommand(sim.player_id, ('core:stone',)))
            self.assertEqual(sim.state.player_discovered_recipes,['core:craft_sift_crushed_stone','core:sling_stone','core:stone_flake'])
            self.assertTrue(ticks.called)
            outcomes.append((sim.clock.minute, sim.turn, inventory.items, sim.state.player_crafting_log,
                             [call.args[0] for call in ticks.call_args_list]))
        self.assertEqual(outcomes[1], outcomes[0])
        self.assertTrue(self.pg.event.peek(self.pg.KEYDOWN))
        self.assertEqual(self.term.read_key(), 'ESC')

    def test_first_recipe_keyboard_shortcut_interrupts_reveal_without_extra_commands(self):
        from worldseed.app import _crafting_menu_graphical

        sim, _ = prepared_engine(self)
        sim.state.player_crafting_discovery_enabled = True
        inventory = sim.entities.get(sim.player_id, Inventory)
        inventory.items = {'core:brush': 6}
        ctx = SimpleNamespace(sim=sim, entities=sim.entities, player_id=sim.player_id, registry=sim.registry)
        pg = self.pg
        for key, character, repeat in [
            (pg.K_RETURN, '\r', False), (pg.K_RETURN, '\r', True), (pg.K_RETURN, '\r', False),
            (pg.K_c, 'c', False), (pg.K_v, 'v', False), (pg.K_c, 'c', True),
            (pg.K_ESCAPE, '', False), (pg.K_ESCAPE, '', False),
        ]:
            pg.event.post(pg.event.Event(pg.KEYDOWN, key=key, unicode=character, repeat=repeat))
        with (patch.object(sim, '_ensure_nearby_world'),
              patch.object(sim, 'execute', wraps=sim.execute) as commands,
              patch.object(self.term, 'present_feature_menu', wraps=self.term.present_feature_menu) as frames,
              patch.object(pg.event, 'wait', side_effect=AssertionError('input exhausted'))):
            _crafting_menu_graphical(ctx, self.term, initial_tab='discovery')
        self.assertEqual(commands.call_count, 1)
        self.assertEqual(sim.state.player_discovered_recipes, ['core:plant_cordage'])
        self.assertEqual(inventory.count('core:brush'), 6)
        self.assertEqual(inventory.count('core:plant_cordage'), 0)
        self.assertEqual([call.args[0] for call in frames.call_args_list][-3:],
                         ['discovery_pot', 'crafting_unified', 'discovery_pot'])
        self.assertIsNone(self.term._discovery_motion)

    def test_slot_origins_updated_geometry_completion_and_no_blocking(self):
        with (patch.object(self.pg.time, 'wait', side_effect=AssertionError('blocking wait')),
              patch.object(self.pg.display, 'flip', side_effect=AssertionError('nested present')),
              patch.object(self.term, '_panel_item_icon') as icon):
            self.reveal()
            self.assertEqual([call.args[1].center for call in icon.call_args_list],
                             [slot.center for slot in self.slots[:2]])
            self.slots[1].move_ip(50, 0)
            self.paint(152)
            self.assertTrue(self.slots[0].left < icon.call_args.args[1].centerx < self.slots[1].centerx)
            self.result.move_ip(50, 0)
            with patch.object(self.pg.draw, 'rect') as draw:
                self.paint(330)
                self.assertEqual(draw.call_args.args[2].center, self.result.center)
            self.paint(360)
            self.assertIsNone(self.term._discovery_motion)
            self.assertEqual(icon.call_count, 4)

    def test_placement_is_replaced_by_latest_input_and_can_be_instant(self):
        self.term.animate_discovery_placement('core:brush', 0)
        self.paint(0)
        self.term.animate_discovery_placement('core:stone', 1)
        self.paint(80)
        self.assertEqual(self.term._discovery_motion.placement, 1)
        self.paint(200)
        self.assertIsNone(self.term._discovery_motion)
        self.term.animate_discovery_placement('core:stone', 0)
        self.term._ui_target(self.slots[0], 'UI_ACTION:remove_slot:0')
        self.pg.event.post(self.pg.event.Event(self.pg.MOUSEBUTTONDOWN, button=3, pos=self.slots[0].center))
        self.assertEqual(self.term.read_key(), 'UI_ACTION:remove_slot:0')
        self.assertIsNone(self.term._discovery_motion)
        with patch.dict(os.environ, {'WORLDSEED_REDUCED_MOTION': '1'}):
            instant = PygameTerminal()
            instant.animate_discovery_placement('core:stone', 0)
            instant.animate_discovery_pot(('core:stone',), 'Stone flake')
            self.assertIsNone(instant._discovery_motion)

    def test_idle_frame_only_returns_redraw_and_queued_input_wins(self):
        self.reveal()
        pg = self.pg
        with (patch.object(pg.time, 'get_ticks', return_value=116),
              patch.object(pg.event, 'wait', side_effect=AssertionError('frame already due'))):
            self.assertEqual(self.term.read_key(), 'UI_REDRAW')
            self.term._ui_target(self.result, 'UI_ACTION:view_recipe')
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=self.result.center))
            pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_ESCAPE, unicode=''))
            self.assertEqual(self.term.read_key(), 'UI_ACTION:view_recipe')
            self.assertEqual(self.term.read_key(), 'ESC')
            self.assertIsNone(self.term._discovery_motion)

    def test_reveal_interrupted_by_escape_focus_resize_or_close(self):
        pg = self.pg
        for event, expected in [
            (pg.event.Event(pg.KEYDOWN, key=pg.K_ESCAPE, unicode=''), 'ESC'),
            (pg.event.Event(pg.WINDOWFOCUSLOST), 'UI_REDRAW'),
            (pg.event.Event(pg.VIDEORESIZE, w=940, h=660), 'RESIZE'),
        ]:
            self.reveal()
            pg.event.post(event)
            self.assertEqual(self.term.read_key(), expected)
            self.assertIsNone(self.term._discovery_motion)
        pg.event.clear()
        self.reveal()
        pg.event.post(pg.event.Event(pg.QUIT))
        with self.assertRaises(WindowCloseRequested):
            self.term.read_key()
        self.assertIsNone(self.term._discovery_motion)

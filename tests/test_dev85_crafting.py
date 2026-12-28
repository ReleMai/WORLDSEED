"""Single samples, field work timing and the live carried-stack strip."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation.work_motion import command_gesture
from worldseed.sim.commands import CraftCommand
from worldseed.sim.work_duration import player_design_minutes, player_recipe_minutes
from worldseed.systems.crafting import CraftingSystem, assembly_minutes
from worldseed.systems.state import LivingWorldState
from worldseed.ui.field_style import pack_summary
from worldseed.ui.discovery import discovery_data
from worldseed.ui.pygame_terminal import PygameTerminal


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState(player_crafting_discovery_enabled=True)
        self.system = CraftingSystem(self.state, self.registry)

    def test_one_sample_learns_every_local_match_and_only_clues_for_other_workshops(self):
        inv = Inventory({'core:bone': 2})
        def trial(station):
            ok, message, _ = self.system.combine_in_pot(('core:bone',),inv,b'bone',station_id=station)
            self.assertTrue(ok, message)
        trial('')
        self.assertEqual(self.state.player_discovered_recipes,['core:bone_ring'])
        known = {'core:bone_awl', 'core:bone_needle', 'core:bone_meal'}
        hints = {r['recipe_id'] for r in self.state.player_crafting_hints}
        self.assertEqual(hints, known | {'core:craft_crush_clean_bone'})
        sim = SimpleNamespace(state=self.state,crafting=self.system)
        notes = discovery_data(sim, self.registry, inv, (), set(), '')
        self.assertEqual(len(notes['known_hints']), 2)
        self.assertEqual(inv.count('core:bone'), 1)
        trial('core:workbench')
        self.assertEqual(set(self.state.player_discovered_recipes), known | {'core:bone_ring'})
        self.assertEqual(len(self.state.player_crafting_log), 2)
        self.assertEqual(inv.count('core:bone'), 0)
        self.assertEqual(sum(inv.items.values()), 2)
        restored = LivingWorldState.from_dict(self.state.to_dict())
        log = restored.player_crafting_log[-1]
        self.assertEqual(set(log['also_learned']) | {log['recipe_id']}, known)
        self.assertNotIn('invalid crafting discovery history entry', validate_sim_state(restored.to_dict()))
        log['also_learned'].append(log['recipe_id'])
        self.assertIn('invalid crafting discovery history entry', validate_sim_state(restored.to_dict()))

    def test_hand_binding_and_station_work_use_different_cycles_and_shorter_quotes(self):
        sim = SimpleNamespace()
        for rid,action,minutes in [('core:bone_needle','craft',24), ('core:bone_ring','handcraft',15)]:
            gesture = command_gesture(CraftCommand(1,rid),registry=self.registry)
            self.assertEqual(gesture.action, action)
            self.assertEqual(player_recipe_minutes(sim, self.registry.recipes[rid], 0, 0), minutes)
        self.assertEqual(assembly_minutes(100), 42)
        self.assertEqual(player_design_minutes(sim,50), 30)

    @unittest.skipUnless(PygameTerminal.available(), 'requires pygame')
    def test_backpack_refresh_scroll_and_collapse(self):
        with patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy'):
            term = PygameTerminal(960,720)
            term.enter()
            self.addCleanup(term.restore)
            pg = term.pg
            keys = list(self.registry.items)[:15]
            inv = Inventory(dict.fromkeys(keys,1))
            sim = SimpleNamespace(state=self.state, registry=self.registry, player_id=1,
                                  entities=SimpleNamespace(try_get=lambda *_:inv))
            before = self.state.to_dict()
            def show(height):
                term._draw_chrome('WORLDSEED // LOCAL')
                pack_summary(term, pg.Rect(90,90,270,height), sim)
                return [r for r,token in term._pointer_targets if token=='i']
            self.assertEqual(len(show(250)),15)
            inv.add(keys[-1],2)
            self.assertEqual(len(show(250)),15)
            self.assertIn('3 carried',term._hud_tooltips[-1][2])
            self.assertEqual(len(show(90)),6)
            zoom = term._tile_px
            term._last_mouse = term._pack_view[0].center
            pg.event.clear()
            pg.event.post(pg.event.Event(pg.MOUSEWHEEL, x=0, y=-2))
            pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_ESCAPE, unicode='', mod=0))
            self.assertEqual(term.read_key(),'UI_REDRAW')
            self.assertEqual(term._tile_px,zoom)
            self.assertEqual(len(show(90)),3)
            self.assertEqual(term._pack_offset,2)
            inv.items.clear()
            self.assertEqual(show(90),[])
            self.assertIsNone(term._pack_view)
            self.assertEqual(term._pack_offset,0)
            self.assertEqual(self.state.to_dict(),before)

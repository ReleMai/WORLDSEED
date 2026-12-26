"""Build quotes, direction selection and cancellation share one plan."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tests.test_ui_rc2 import _fake_term
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.sim.commands import BuildCommand


class ConstructionNavigationTests(unittest.TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        self.pid = self.sim.player_id
        self.inv = self.sim.entities.get(self.pid, Inventory)
        self.inv.items.clear()
        # Keep two authored plans in the same category. Start on the second one.
        reg = self.sim.registry
        group = app._structure_group(reg.structures['core:campfire'])
        plans = sorted((s for s in reg.structures.values() if 'natural_only' not in s.tags
                        and s.cost and app._structure_group(s) == group), key=lambda s: s.name)[:2]
        self.plan = plans[1]
        registry = SimpleNamespace(items=reg.items, structures={s.id: s for s in plans})
        self.ctx = SimpleNamespace(sim=self.sim, entities=self.sim.entities, player_id=self.pid, registry=registry)

    def test_insufficient_materials_show_details_without_offering_placement(self):
        before = deepcopy(self.sim.state.to_dict())
        term = _fake_term(['1', 'DOWN', '\r', '\r', 'END', 'ESC', 'ESC', 'ESC', 'ESC'], (48, 14))
        with patch.object(self.sim, 'execute') as execute:
            self.assertEqual(app._building_menu(self.ctx, term, legacy_only=True), app.UI_BACK)
            execute.assert_not_called()
        self.assertIn('Needs', term.frames[3])
        self.assertNotIn('Choose build site', '\n'.join(term.frames))
        self.assertIn('Materials', '\n'.join(term.frames))
        self.assertEqual(term.frames[3], term.frames[6])
        self.assertEqual(term.frames[2], term.frames[7])
        self.assertEqual(before, self.sim.state.to_dict())
        for frame in term.frames:
            self.assertLessEqual(len(frame.splitlines()), 14, frame)
            self.assertLessEqual(max(map(len, frame.splitlines())), 48)

    def test_escape_from_site_keeps_plan_and_one_confirmation_matches_actual_cost(self):
        self.inv.items.update(self.plan.cost)
        minutes = self.sim.construction_minutes(self.plan)
        start = self.sim.clock.minute
        term = _fake_term(['UI_SELECT:0', 'UI_SELECT:1', '\r', 'ESC', '\r', 'UI_SELECT:1'])
        with patch.object(self.sim, 'execute', wraps=self.sim.execute) as execute:
            app._building_menu(self.ctx, term, legacy_only=True)
            execute.assert_called_once_with(BuildCommand(self.pid, self.plan.id, 1, 0))
        self.assertEqual(term.frames[2], term.frames[4])
        self.assertIn(f'{minutes} min', term.frames[2])
        self.assertEqual(self.sim.clock.minute, start + minutes)
        self.assertFalse(self.inv.items)
        self.assertEqual(term._realtime_pause_depth, 0)

    def test_pack_store_key_without_storage_is_free_and_explained(self):
        self.ctx.registry = self.sim.registry
        self.inv.add('core:wood', 1)
        term = _fake_term(['e', 'ESC'])
        term.mouse_ui = True
        term.present_feature_menu = lambda *a, **kw: term.frames.append(kw['subtitle'])
        with patch.object(self.sim, 'execute') as execute:
            app._inventory_menu(self.ctx, term)
            execute.assert_not_called()
        self.assertIn('No storage nearby', term.frames[-1])

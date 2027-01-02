"""Consolidated salvage panel navigation and observational rendering checks."""
import copy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry, SalvageDef
from worldseed.entities.components import Inventory
from worldseed.sim.commands import SalvageCommand, MoveCommand, SalvageActionCommand, StartSalvageCommand, StartSalvageGameCommand
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.salvaging import SalvagingSystem
from worldseed.systems.state import LivingWorldState
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.salvage_panel import SalvagePanelMixin, run_salvage_panel, salvage_panel_data
from worldseed.ui.widgets import MenuRow


class SalvagePanelControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def make(self, copies=2):
        reg = copy.copy(self.registry)
        reg.salvage = {'core:wood': SalvageDef('test:wood', 'core:wood', 8, 1,
                                             {'core:bark': (1, 3)}, method='carve',
                                             description='Dry grain marks the clean cuts.')}
        state = LivingWorldState(player_crafting_discovery_enabled=True)
        inv = Inventory({'core:wood': copies})
        system = SalvagingSystem(state, reg)
        commands = []
        sim = SimpleNamespace(state=state, salvaging=system, crafting=CraftingSystem(state, reg),
                              log=[], player_skill=lambda key: state.player_skills.get(key, 0))
        def execute(command):
            commands.append(command)
            if isinstance(command, (StartSalvageCommand,StartSalvageGameCommand)):
                begin=system.begin_game if isinstance(command,StartSalvageGameCommand) else system.begin
                ok, message, _ = begin(command.item_id, inv, b'salvage-panel')
            elif isinstance(command, SalvageActionCommand):
                ok, message, _ = system.act(command.choice_id, inv, b'salvage-panel')
            elif isinstance(command, SalvageCommand):
                from worldseed.systems.recovery_work import recover
                ok,message,_=recover(system,command.item_id,inv,b'salvage-panel',0,finish=command.finish)
            elif isinstance(command, MoveCommand):
                ok, message = True, 'Moved while retaining salvage.'
            else:
                raise AssertionError(type(command))
            self.assertTrue(ok, message)
            sim.log.append(SimpleNamespace(message=message))
        sim.execute = execute
        ctx = SimpleNamespace(sim=sim, registry=reg, player_id=1,
                              entities=SimpleNamespace(get=lambda actor, kind: inv))
        return ctx, state, inv, commands

    def term(self, read):
        class Term:
            mouse_ui = True
            _floating_panel_stack = [True]
            def __init__(self): self.frames = []; self.page_starts = []
            def size(self): return 100, 35
            def menu_page_size(self, presentation): return 6
            def menu_grid_columns(self, presentation): return 2
            def present_feature_menu(self, presentation, title, rows, selected, **kwargs):
                self.frames.append((presentation, rows, selected, kwargs['data']))
                self.page_starts.append(kwargs['page_start'])
            def read_key(self): return read(self)
            def present(self, text): pass
        return Term()

    def test_preview_escape_does_not_reserve_or_mutate(self):
        ctx, state, inv, commands = self.make()
        before = state.to_dict(), dict(inv.items)
        term = self.term(lambda term: 'ESC')
        self.assertEqual(run_salvage_panel(ctx, term), '__UI_BACK__')
        self.assertEqual((state.to_dict(), inv.items), before)
        self.assertEqual(commands, [])
        self.assertIn('previews', term.frames[0][3])
        self.assertEqual({frame[0] for frame in term.frames}, {'salvaging_unified'})

    def test_old_projects_finish_in_one_action_even_after_last_source_is_reserved(self):
        for start in (StartSalvageCommand,StartSalvageGameCommand):
            ctx, state, inv, commands = self.make(1)
            ctx.sim.execute(start(1,'core:wood'))
            keys=iter(['b','ESC'])
            run_salvage_panel(ctx,self.term(lambda _:next(keys)))
            self.assertEqual(len(commands),2)
            self.assertEqual(state.salvaging_attempts,1)
            self.assertEqual(len(state.player_salvage_log),1)
            self.assertFalse(state.player_salvage_session)
            self.assertGreater(inv.count('core:bark'),0)

    def test_single_click_and_keyboard_both_recover_at_full_rate(self):
        ctx,state,inv,commands=self.make()
        keys=iter(['UI_ACTION:salvage:begin','b','ESC'])
        term=self.term(lambda _:next(keys))
        run_salvage_panel(ctx,term)
        self.assertEqual(len(commands),2)
        self.assertTrue(all(isinstance(c,SalvageCommand) for c in commands))
        self.assertEqual(len(state.player_salvage_log),2)
        self.assertEqual(sum(row['xp_gained'] for row in state.player_salvage_log),state.player_salvaging_xp)
        self.assertGreaterEqual(state.player_salvaging_xp,8)
        self.assertFalse(state.player_salvage_session)
        self.assertEqual(inv.count('core:wood'),0)
        self.assertGreaterEqual(inv.count('core:bark'),2)
        self.assertEqual({frame[0] for frame in term.frames},{'salvaging_unified'})

    def test_bulk_and_filter_escape_pop_one_level_without_consuming(self):
        ctx,state,inv,commands=self.make()
        for key in ('f','g'):
            keys=iter([key,'ESC','ESC'])
            term=self.term(lambda _:next(keys))
            run_salvage_panel(ctx,term)
            self.assertEqual(term.frames[-1][0],'salvaging_unified')
            self.assertEqual(inv.count('core:wood'),2)
            self.assertFalse(commands)

    def test_cancel_search_pops_one_route_and_preserves_grid_selection_and_scroll(self):
        ctx, state, inv, commands = self.make()
        ctx.registry.salvage = dict(self.registry.salvage)
        for iid in list(ctx.registry.salvage)[:10]:
            inv.add(iid, 2)
        before = state.to_dict(), dict(inv.items)
        keys = iter(['END', 'UI_ACTION:search', 'ESC', 'ESC'])
        term = self.term(lambda term: next(keys))
        run_salvage_panel(ctx, term)
        self.assertEqual(term.page_starts[-2], term.page_starts[-1])
        self.assertGreater(term.page_starts[-1], 0)
        self.assertEqual(term.frames[-2][2], term.frames[-1][2])
        self.assertEqual(term.frames[-2][3]['selected_key'], term.frames[-1][3]['selected_key'])
        self.assertEqual((state.to_dict(), inv.items), before)
        self.assertEqual(commands, [])

    def test_tabs_and_world_movement_keep_navigation_and_salvage_authority(self):
        ctx, state, inv, commands = self.make()
        keys = iter(['w', 'UI_ACTION:tab:recipes'])
        term = self.term(lambda term: next(keys))
        self.assertEqual(run_salvage_panel(ctx, term), 'UI_ACTION:tab:recipes')
        self.assertEqual(len(commands), 1)
        self.assertIsInstance(commands[0], MoveCommand)
        self.assertFalse(state.player_salvage_session)
        self.assertEqual(inv.count('core:wood'), 2)

    def test_read_model_does_not_disclose_unknown_recipe_uses(self):
        ctx, state, inv, commands = self.make()
        before = state.to_dict(), dict(inv.items)
        data = salvage_panel_data(ctx, inv)
        parts = data['previews']['core:wood']['guaranteed']
        self.assertTrue(all(not part['uses'] for part in parts))
        self.assertEqual((state.to_dict(), inv.items), before)
        self.assertEqual(commands, [])


@unittest.skipUnless(PygameTerminal.available(), 'requires pygame-ce')
class SalvagePanelRenderingTests(unittest.TestCase):
    def setUp(self):
        # The mixin can also be checked before app/terminal wiring is applied.
        terminal_type = PygameTerminal if issubclass(PygameTerminal, SalvagePanelMixin) else type('SalvageTestTerminal', (PygameTerminal, SalvagePanelMixin), {})
        self.term = terminal_type(1280, 800)
        self.term.enter()
        self.term.pg.event.clear()
        self.registry = ContentRegistry.load(DATA_DIR)

    def tearDown(self): self.term.restore()

    def data(self):
        state = LivingWorldState()
        inv = Inventory({iid: 3 for iid in list(self.registry.salvage)[:36]})
        sim = SimpleNamespace(state=state, salvaging=SalvagingSystem(state, self.registry),
                              crafting=CraftingSystem(state, self.registry), player_skill=lambda key: 0)
        ctx = SimpleNamespace(sim=sim, registry=self.registry)
        data = salvage_panel_data(ctx, inv)
        return ctx, inv, data

    def test_minimum_and_standard_grid_capacity_and_controls_fit_panel(self):
        _, _, data = self.data()
        for size in ((740, 500), (900, 620)):
            with self.subTest(size=size):
                self.term._floating_panels['crafting'] = {'x': 16, 'y': 16, 'w': size[0], 'h': size[1]}
                capacity = self.term._salvage_browser_geometry()['capacity']
                rows = [MenuRow(iid, row['name']) for iid, row in data['items'].items()][:capacity]
                self.term._present_salvaging_unified('SALVAGING', rows, 0, data=data, total=len(data['items']))
                targets = self.term._pointer_targets
                bounds = self.term.pg.Rect(16, 16, *size)
                self.assertEqual(len([token for _, token in targets if token.startswith('UI_SELECT:')]), capacity)
                self.assertTrue(all(bounds.contains(rect) for rect, _ in targets))
                self.assertIn('UI_ACTION:salvage:begin', {token for _, token in targets})
                self.assertIn('UI_ACTION:open_inventory', {token for _, token in targets})
                self.assertEqual({key.split(':')[-1] for _, key in targets if key.startswith('UI_ACTION:tab:')},
                                 {'recipes','workshops','discovery','salvaging'})

    def test_hover_and_material_wheel_keep_action_selection_stable(self):
        _, _, data = self.data()
        self.term._floating_panels['crafting'] = {'x': 16, 'y': 16, 'w': 740, 'h': 500}
        capacity = self.term.menu_page_size('salvaging_unified')
        rows = [MenuRow(iid, row['name']) for iid, row in data['items'].items()][:capacity]
        data['selected_key'] = rows[0].key
        self.term.present_feature_menu('salvaging_unified', 'SALVAGING', rows, 0, data=data, total=len(data['items']))
        second = next(rect for rect, token in self.term._pointer_targets if token == 'UI_SELECT:1')
        pg = self.term.pg
        pg.event.clear()
        pg.event.post(pg.event.Event(pg.MOUSEMOTION, pos=second.center, rel=(1, 0), buttons=(0, 0, 0)))
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_ESCAPE, unicode=''))
        self.assertEqual(self.term.read_key(), 'UI_REDRAW')
        self.assertEqual(self.term._panel_detail_view[0], 'salvage:' + rows[0].key)
        key, detail, maximum = self.term._panel_detail_view
        self.assertGreater(maximum, 0)
        self.term._last_mouse = detail.center
        pg.event.clear()
        pg.event.post(pg.event.Event(pg.MOUSEWHEEL, y=-1, x=0))
        self.assertEqual(self.term.read_key(), 'UI_REDRAW')
        self.assertGreater(self.term._panel_detail_states[key], 0)
        self.assertEqual(data['selected_key'], rows[0].key)

    def test_bulk_and_filter_click_targets_replace_tabletop_and_perks(self):
        ctx,inv,data=self.data()
        self.term._floating_panels['crafting']={'x':16,'y':16,'w':740,'h':500}
        iid=next(iter(data['items']))
        rows=[MenuRow(iid,data['items'][iid]['name'])]
        before=copy.deepcopy(data)
        self.term._present_salvaging_unified('SALVAGING',rows,0,data=data)
        actions={k:r for r,k in self.term._pointer_targets if k.startswith("UI_ACTION:salvage:")}
        self.assertIn("UI_ACTION:salvage:all",actions)
        groups = {k:r for r,k in self.term._pointer_targets if k.startswith("UI_ACTION:keepgroup:")}
        self.assertEqual({k.split(":")[-1] for k in groups}, {"Books","Gear","Weapons","Tools","Other"})
        actions.update(groups)
        self.assertNotIn("UI_ACTION:salvage:perks",actions)
        self.assertFalse(any("act:" in k for k in actions))
        for key,rect in actions.items():
            self.assertTrue(self.term.pg.Rect(16,16,740,500).contains(rect))
            self.assertEqual(self.term._hit_token(rect.center),key)
        self.assertEqual(data,before)

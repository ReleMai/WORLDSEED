"""Real keyboard and pointer routes for the open journal and construction catalogue."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine, npc_at
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.sim.commands import BuildCommand, TillCommand
from worldseed.ui.book_spread import draw_reader
from worldseed.ui.build_catalog import catalogue, PREFIX
from worldseed.ui.build_draw import image_path
from worldseed.ui.lore_entries import reading_list
from worldseed.ui.lore_journal import open_journal
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.session import NavigationStack, RouteState


@unittest.skipUnless(PygameTerminal.available(), 'pygame-ce optional')
class IllustratedMenus(unittest.TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        self.ctx = SimpleNamespace(sim=self.sim, entities=self.sim.entities, registry=self.sim.registry,
                                   player_id=self.sim.player_id)
        self.inv = self.sim.entities.get(self.sim.player_id, Inventory)
        self.enterContext(patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy'))
        self.t = PygameTerminal(640, 480)
        self.t.enter()
        self.addCleanup(self.t.restore)
        self.nav = NavigationStack(RouteState('world', 'World', 2, 1))

    def actions(self, commands):
        t = self.t
        steps = iter(commands)
        def read():
            token = next(steps)
            controls = {target: rect for rect, target in t._pointer_targets}
            for r, key in t._pointer_targets:
                self.assertTrue(t.screen.get_rect().contains(r), (key, r))
            if token.startswith(('BOOK:', 'UI_ACTION:')):
                self.assertIn(token, controls)
                self.assertEqual(t._hit_token(controls[token].center), token)
            return token
        t.read_key = read
        return steps

    def test_more_opens_every_report_in_the_binding_and_retains_parent(self):
        before = deepcopy(self.sim.state.to_dict())
        parent = self.nav.snapshot()
        def sequence():
            for tab in ('Magic', 'Knowledge', 'Records', 'Chronicle'):
                if tab == 'Knowledge':
                    yield 'BOOK:tab:World'
                yield 'BOOK:tab:' + tab
                yield 'END'
                selection = self.nav.snapshot()
                yield 'BOOK:report'
                self.assertEqual(self.nav.current.route_id, 'journal-page')
                self.assertEqual(self.t._floating_panel_id, 'lore_book')
                self.assertFalse(any(k.startswith('UI_WINDOW') for _, k in self.t._pointer_targets))
                self.assertIn('BOOK:return', {k for _, k in self.t._pointer_targets})
                yield 'ESC'
                self.assertEqual(self.nav.snapshot(), selection)
            yield 'ESC'
        steps = self.actions(sequence())
        with patch.object(app, '_stack_view', side_effect=AssertionError('popup')):
            open_journal(self.t, self.sim, self.nav, ctx=self.ctx)
        self.assertIsNone(next(steps, None))
        self.assertEqual(parent, self.nav.snapshot())
        self.assertEqual(before, self.sim.state.to_dict())

    def test_world_index_people_profile_and_only_real_page_turns_make_sound(self):
        from worldseed.systems import npc_progression, talents
        state = self.sim.state
        npc = state.npcs['known'] = npc_at('known', (7, 7, 0))
        npc.occupation = 'smith'
        state.npcs['hidden'] = npc_at('hidden', (8, 7, 0))
        state.discovered_npcs.append('known')
        before = deepcopy(state.to_dict())
        visible = [row for row in reading_list(self.sim)['People'] if row.key.startswith('person:')]
        self.assertEqual([row.key for row in visible], ['person:known'])
        # A name alone no longer reveals a person's private skills or talents.
        self.assertEqual(visible[0].kind, 'Known by name')
        self.assertNotIn('Level ' + str(npc_progression.level(npc)), visible[0].kind)
        self.assertNotIn('Blacksmithing', visible[0].text)
        for node in npc_progression.talents(npc):
            self.assertNotIn(talents.lookup(node).title, visible[0].text)
        self.assertEqual(before, state.to_dict())
        state.introduced_npcs.append(npc.uid)
        npc.backstory["answer_work"] = "Village smith"
        before = deepcopy(state.to_dict())
        self.assertIn("Village smith", reading_list(self.sim)['People'][0].kind)
        def sequence():
            yield 'BOOK:tab:World'
            yield 'BOOK:tab:People'
            yield 'UI_REDRAW'
            yield 'BOOK:tab:People'
            yield 'BOOK:tab:Personal'
            yield 'BOOK:tab:World'
            self.assertEqual(self.nav.current.payload['tab'], 'People')
            yield 'ESC'
        steps = self.actions(sequence())
        with patch('worldseed.ui.lore_journal.turn') as sound:
            open_journal(self.t, self.sim, self.nav, ctx=self.ctx)
        self.assertEqual(sound.call_count, 5)
        self.assertIsNone(next(steps, None))
        self.assertEqual(before, state.to_dict())

    def test_ledger_categories_known_record_full_page_back_one_level(self):
        state = self.sim.state
        state.npcs['known'] = npc_at('known', (7, 7, 0))
        state.npcs['hidden'] = npc_at('hidden', (8, 7, 0))
        state.discovered_npcs.append('known')
        before = deepcopy(state.to_dict())
        def sequence():
            yield 'BOOK:tab:World'
            yield 'BOOK:tab:Ledger'
            yield 'BOOK:report'
            self.assertEqual(self.nav.current.route_id, 'journal-ledger:categories')
            yield 'BOOK:row:0'
            yield 'BOOK:report'
            self.assertEqual(self.nav.current.route_id, 'journal-ledger:people')
            self.assertEqual(sum(k.startswith('BOOK:row:') for _, k in self.t._pointer_targets), 1)
            yield 'BOOK:report'
            for route in ('journal-page', 'journal-ledger:people', 'journal-ledger:categories', 'journal'):
                self.assertEqual(self.nav.current.route_id, route)
                yield 'ESC'
        steps = self.actions(sequence())
        with patch.object(app, '_world_ledger', side_effect=AssertionError('detached ledger')):
            open_journal(self.t, self.sim, self.nav, ctx=self.ctx)
        self.assertIsNone(next(steps, None))
        self.assertEqual(before, state.to_dict())

    def test_read_manuscript_reflows_and_keeps_last_passage(self):
        text = '\n'.join('Story '+str(i)+' of the fox and a crow.' for i in range(180))
        self.sim.state.player_read_texts = ['story:a']
        library = {'story:a':dict(title='Forest',author='Wanderer',text=text),
                   'story:b':dict(title='Unseen',author='Unknown',text='Hidden')}
        with patch('worldseed.systems.reading.anthology', return_value=library):
            rows = [e for e in reading_list(self.sim)['Lore'] if e.key.startswith('read:')]
        self.assertEqual([e.title for e in rows], ['Forest'])
        last = draw_reader(self.t, rows[0].title, rows[0].text)
        self.assertGreater(last, 1)
        draw_reader(self.t, rows[0].title, rows[0].text, last)
        self.assertEqual(' '.join(s for leaf in self.t._reading_leaves for _,s,_ in leaf), ' '.join(text.split()))
        self.assertIn('BOOK:earlier', {k for _,k in self.t._pointer_targets})
        self.assertNotIn('BOOK:later', {k for _,k in self.t._pointer_targets})
        self.t._resize(1280, 800)
        self.assertLess(draw_reader(self.t, rows[0].title, rows[0].text, last), last)
        spread = 'Story\n[[leaf]]\nRecipe'
        draw_reader(self.t, 'Volume', spread, leaf_breaks=True)
        self.assertEqual([lines[0][1] for lines in self.t._reading_leaves], ['Story', 'Recipe'])
        draw_reader(self.t, 'Note', spread)
        self.assertEqual(self.t._reading_leaves[0][1][1], '[[leaf]]')

    def test_every_plan_has_art_and_cancelling_preview_is_observational(self):
        groups = catalogue(self.sim.registry)
        keys = [plan.key for plan in groups['All']]
        self.assertEqual(len(set(keys)), len(keys))
        expected = {s.id for s in self.sim.registry.structures.values() if 'natural_only' not in s.tags}
        self.assertEqual(expected, {k for k in keys if k.startswith('core:')})
        self.assertEqual(len(groups['Homes']), 10)
        for plan in groups['All']:
            self.assertTrue(image_path(self.t, plan).is_file(), plan.key)
        before = deepcopy(self.sim.state.to_dict())
        steps = self.actions(('END', 'HOME', 'UI_ACTION:cabin_other', 'ESC',
                              PREFIX+'tab:Workshop', PREFIX+'next', 'ESC',
                              PREFIX+'tab:Homes', PREFIX+'pick:1', PREFIX+'place', 'ESC', 'ESC', 'ESC'))
        with patch.object(self.sim, 'execute') as execute:
            app._building_menu(self.ctx, self.t)
            execute.assert_not_called()
        self.assertIsNone(next(steps, None))
        self.assertEqual(before, self.sim.state.to_dict())

    def test_till_uses_normal_command_and_revalidates_carried_tool(self):
        def sequence():
            yield PREFIX+'tab:Farm'
            self.assertNotIn(PREFIX+'place', {k for _,k in self.t._pointer_targets})
            self.inv.add('core:crude_hoe', 1)
            self.sim.state.player_held_tool = "core:crude_hoe"
            yield 'UI_REDRAW'
            yield PREFIX+'place'
        steps = self.actions(sequence())
        with patch.object(self.sim, 'execute', wraps=self.sim.execute) as execute:
            app._building_menu(self.ctx, self.t)
            execute.assert_called_once_with(TillCommand(self.sim.player_id))
        self.assertIsNone(next(steps, None))
        self.assertEqual(self.sim.world.tile_at(self.sim.player_pos).terrain_id, 'core:tilled_soil')

    def test_placing_once_after_cancel_consumes_quoted_materials_and_time(self):
        plan = catalogue(self.sim.registry)['Structures'][0]
        self.inv.items = dict(plan.cost)
        before = self.sim.clock.minute
        minutes = self.sim.construction_minutes(self.sim.registry.structures[plan.key])
        steps = self.actions(('UI_ACTION:cabin_other', PREFIX+'place', 'ESC', PREFIX+'place',
                              PREFIX+'site:East'))
        with patch.object(self.sim, 'execute', wraps=self.sim.execute) as execute:
            app._building_menu(self.ctx, self.t)
            execute.assert_called_once_with(BuildCommand(self.sim.player_id, plan.key, 1, 0))
        self.assertIsNone(next(steps, None))
        self.assertEqual(self.sim.clock.minute, before+minutes)
        self.assertFalse(self.inv.items)

    def test_real_mouse_hit_opens_selected_port_module_on_designer(self):
        t = self.t
        t._resize(1280, 800)
        read = t.read_key
        rows = catalogue(self.ctx.registry)['Port']
        index = next(i for i,row in enumerate(rows) if row.key=='core:port_net')
        actions = iter((PREFIX+'tab:Port', PREFIX+'pick:'+str(index), PREFIX+'place',
                        'UI_ACTION:home:add:1:0', 'UI_ACTION:home:place'))
        def pointer():
            token = next(actions)
            hits = [r for r,key in t._pointer_targets if key==token]
            self.assertTrue(hits, token)
            t.pg.event.clear()
            t.pg.event.post(t.pg.event.Event(t.pg.MOUSEBUTTONDOWN, pos=hits[0].center, button=1))
            answer = read()
            self.assertEqual(answer, token)
            return answer
        before = deepcopy(self.sim.state.to_dict())
        t.read_key = pointer
        app._building_menu(self.ctx, t)
        self.assertIsNone(next(actions, None))
        self.assertEqual(t._homestead_placement['rooms'], ((1, 0, 'net'),))
        self.assertEqual(before, self.sim.state.to_dict())

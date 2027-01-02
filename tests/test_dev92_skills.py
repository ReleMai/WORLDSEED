"""Player records are two independent, pointer-accessible destinations."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.systems import progression
from worldseed.systems.skill_catalog import ATTRIBUTES, SKILLS
from worldseed.ui import attribute_sheet, skill_binding, skill_journal as journal, skill_pages
from worldseed.ui.router import HUD_BUTTONS, classify_key
from worldseed.ui.session import NavigationStack, RouteState


class SkillPagesTests(unittest.TestCase):
    def setUp(self):
        try:
            import pygame
            from worldseed.ui.pygame_terminal import PygameTerminal
        except ImportError:
            self.skipTest('Pygame unavailable')
        env=patch.dict(os.environ,{'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'})
        env.start()
        self.addCleanup(env.stop)
        self.term=PygameTerminal(960,600)
        self.term.enter()
        self.addCleanup(self.term.restore)
        self.sim,_=prepared_engine(self)
        self.parent=RouteState('parent','Player',2,3)
        self.nav=NavigationStack(self.parent)

    def test_disjoint_destinations_and_real_plate_assets(self):
        ctx=SimpleNamespace(sim=self.sim,registry=self.sim.registry,player_id=self.sim.player_id)
        for name,module in (('Skills',journal),('Attributes',attribute_sheet)):
            key=classify_key(dict(HUD_BUTTONS)[name])
            self.assertEqual(key.value,name.lower())
            with patch.object(module,'show') as show:
                self.assertEqual(app._handle_menu(ctx,self.term,key.value),app.UI_BACK)
                show.assert_called_once_with(self.term,self.sim)
        for value in set(skill_pages.PLATES.values())|set(skill_pages.TOOLS.values()):
            ref=self.term._visuals.ref('items','core:'+value)
            self.assertTrue(self.term._visuals.resolve(ref).is_file(),value)

    def test_console_enters_each_text_view_then_returns_one_level(self):
        keys=iter(['1','4','1','1','ESC','ESC','ESC','5','1','ESC','ESC','ESC','ESC'])
        frames=[]
        term=SimpleNamespace(size=lambda:(96,29),present=frames.append,read_key=lambda:next(keys))
        before=deepcopy(self.sim.state.to_dict())
        app._world_console(SimpleNamespace(sim=self.sim),term)
        self.assertIn('attributes',' '.join(frames).lower())
        self.assertIn('rank gains',' '.join(frames).lower())
        self.assertNotIn('practice for 30',' '.join(frames).lower())
        self.assertIn('training check',' '.join(frames).lower())
        self.assertEqual(before,self.sim.state.to_dict())

    def test_two_facing_indices_reach_every_chapter_even_on_a_small_screen(self):
        t=self.term
        before=deepcopy(self.sim.state.to_dict())
        for size in ((640,480),(1600,900)):
            t.screen=t.pg.Surface(size)
            t._floating_backdrop=None
            keys=[]
            for tab in skill_pages.TABS:
                index=RouteState('skills','Skills',payload={'tab':tab,'saved':{}})
                for page in range(10):
                    rows=journal.draw(t,self.sim,index)
                    labels=set()
                    for rect,token in t._pointer_targets:
                        self.assertNotEqual(token, 'BOOK:drill')
                        self.assertTrue(t.screen.get_rect().contains(rect))
                        self.assertEqual(t._hit_token(rect.center),token)
                        if token.startswith('BOOK:row:'):
                            keys.append(rows[int(token.split(':')[-1])])
                        if token.startswith('BOOK:tab:'):
                            labels.add(token[9:])
                    self.assertEqual(labels,{'Attributes',*skill_pages.TABS})
                    if page+1>=index.payload['count']:
                        break
                    journal._index_input(t,self.nav,index,'BOOK:next',rows)
                    index.payload.pop('turn',None)
            self.assertCountEqual(keys,SKILLS.keys())
        self.assertEqual(before,self.sim.state.to_dict())

    def test_jump_turn_and_restore_index_selection(self):
        t=self.term
        before=deepcopy(self.sim.state.to_dict())
        choices=iter(['BOOK:tab:Crafting','BOOK:row:1','BOOK:next','BOOK:drill','ENTER','ESC',
                      'RIGHT','ESC','BOOK:words','ESC','BOOK:log','ESC','ESC'])
        visited=[]
        def choose():
            route=self.nav.current
            visited.append((route.route_id,route.selected,route.payload['tab']))
            return next(choices)
        with patch.object(t,'read_key',side_effect=choose):
            journal.show(t,self.sim,self.nav)
        self.assertEqual(visited[2],('skill-chapter',1,'Crafting'))
        self.assertEqual(visited[5],('talent-tree',0,'Crafting'))
        self.assertEqual(visited[6],('skill-chapter',2,'Crafting'))
        self.assertEqual(visited[8],('skills',3,'Crafting'))
        self.assertEqual(visited[9][0],'skill-appendix')
        self.assertEqual(visited[11][0],'skill-appendix')
        self.assertIs(self.nav.current,self.parent)
        self.assertEqual((self.parent.selected,self.parent.scroll),(2,3))
        self.assertEqual(before,self.sim.state.to_dict())
        self.assertFalse(t._folio_next_frame)

    def test_attributes_and_combat_use_multiple_leaves_both_ways(self):
        from unittest.mock import Mock
        term = self.term
        term._reduced_motion = False
        term._local_sound = Mock()
        with patch.object(term,"read_key",side_effect=["BOOK:tab:Attributes","BOOK:tab:Combat","BOOK:close"]):
            journal.show(term,self.sim,self.nav)
        self.assertEqual(["unfold","paper","turns","turns"],
                         [c.args[0] for c in term._local_sound.play.call_args_list])

    def test_real_pointer_turn_and_keyboard_return_use_the_same_routes(self):
        term=self.term
        pg=term.pg
        term._reduced_motion=True
        read=term.read_key
        actions=iter(('BOOK:tab:Crafting','BOOK:row:1','BOOK:next','BOOK:tab:Attributes','ESC','ESC','BOOK:close'))
        visits=[]
        def input_event():
            expected=next(actions)
            visits.append((self.nav.current.route_id,self.nav.current.selected))
            pg.event.clear()
            if expected=='ESC':
                event=pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode='')
            else:
                hit=next(rect for rect,key in term._pointer_targets if key==expected)
                event=pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=hit.center)
            pg.event.post(event)
            self.assertEqual(read(),expected)
            return expected
        with patch.object(term,'read_key',side_effect=input_event):
            journal.show(term,self.sim,self.nav)
        self.assertEqual(visits[-5:],[('skill-chapter',1),('skill-chapter',2),('attributes',0),
                                      ('skill-chapter',2),('skills',2)])
        self.assertIs(self.nav.current,self.parent)

    def test_talent_pages_all_targets_narrow_wide_and_no_side_effects(self):
        term=self.term
        progression.award(self.sim,500)
        snapshot=deepcopy(self.sim.state.to_dict())
        for size in ((640,480),(1280,720)):
            term.screen=term.pg.Surface(size)
            term._floating_backdrop=None
            visited=set()
            for i in range(20):
                route=RouteState('talent-tree','Talents',selected=i,
                                 payload={'tab':'Crafting','skill':'smithing'})
                journal.draw(term,self.sim,route)
                for rect,key in term._pointer_targets:
                    self.assertTrue(term.screen.get_rect().contains(rect))
                    self.assertEqual(term._hit_token(rect.center),key)
                    if key.startswith('BOOK:rank:'):
                        visited.add(int(key.split(':')[-1]))
            self.assertEqual(visited,set(range(240)))
        self.assertEqual(snapshot,self.sim.state.to_dict())

    def test_mouse_wheel_moves_only_chart_and_reaches_all_branches(self):
        from worldseed.ui import talent_page
        t=self.term
        route=RouteState('talent-tree','Talents',payload={'tab':'Crafting','skill':'smithing'})
        seen=set()
        for dy in (1,1,1,1,-1,-1,-1,-1,-1,-1,-1,-1):
            rows=journal.draw(t,self.sim,route)
            seen.update(int(key.split(':')[-1]) for rect,key in t._pointer_targets if key.startswith('BOOK:node:'))
            t.pg.event.clear()
            t.pg.event.post(t.pg.event.Event(t.pg.MOUSEWHEEL,y=dy,x=0))
            key=t.read_key()
            self.assertEqual(key,'PGUP' if dy>0 else 'PGDN')
            talent_page.handle(self.sim,self.nav,route,key,rows)
        self.assertEqual(seen,set(range(20)))
        self.assertEqual(route.selected,0)
        self.assertEqual(route.payload['pan'],route.payload['limit'])
        self.assertFalse(self.sim.state.player_talent_tree)

    def test_linked_purchases_and_keyboard_back_preserve_parent(self):
        t=self.term
        progression.award(self.sim,500)
        choices=iter(['UI_REDRAW','RESIZE','BOOK:row:0','BOOK:talents','BOOK:node:2',
                      'BOOK:requires','BOOK:learn','RIGHT','ENTER','PGDN','ESC','ESC','ESC'])
        def choose():
            key=next(choices)
            if key.startswith('BOOK:'):
                hit=next(rect for rect,k in t._pointer_targets if k==key)
                self.assertEqual(t._hit_token(hit.center),key)
            return key
        with patch.object(t,'read_key',side_effect=choose),patch.object(journal,'turn') as turn:
            journal.show(t,self.sim,self.nav)
        self.assertEqual(turn.call_count,5)
        self.assertEqual(self.sim.state.player_talent_tree,{skill_pages.CHAPTERS['Combat'][0]:3})
        with patch.object(t,'read_key',side_effect=['ATTR_ADD:6','ATTR_SUB:6','ATTR_ADD:6','DOWN','ENTER','ATTR_APPLY','ESC']):
            attribute_sheet.show(t,self.sim,self.nav)
        self.assertEqual(self.sim.state.player_attribute_spending,{attribute_sheet.KEYS[i]:1 for i in (6,7)})
        self.assertEqual(self.sim.turn,0)
        self.assertIs(self.nav.current,self.parent)
        self.assertEqual((self.parent.selected,self.parent.scroll),(2,3))

    def test_fold_has_two_sides_terminates_and_honors_reduced_motion(self):
        t=self.term
        t._reduced_motion=False
        route=RouteState('skill-chapter','Chapter',payload={'tab':'Combat'})
        journal.draw(t,self.sim,route)
        cover=route.payload['cover']
        motion=skill_binding.Turn(t.screen.subsurface(cover).copy(),1,20)
        route.selected=2
        journal.draw(t,self.sim,route)
        screen=t.screen.copy()
        def pixels():
            return t.pg.image.tobytes(t.screen,'RGB')
        target=pixels()
        for direction in (1,-1):
            motion.direction=direction
            for now in (70,155,201):
                t.screen.blit(screen,(0,0))
                self.assertTrue(skill_binding.turn_frame(t,cover,motion,now))
                self.assertNotEqual(pixels(),target)
        t.screen.blit(screen,(0,0))
        self.assertFalse(skill_binding.turn_frame(t,cover,motion,291))
        t._reduced_motion=True
        self.assertFalse(skill_binding.turn_frame(t,cover,motion,70))
        self.assertEqual(pixels(),target)

    def test_attribute_chart_dual_targets_and_paged_notes_are_observational(self):
        t=self.term
        before=deepcopy(self.sim.state.to_dict())
        t.screen=t.pg.Surface((640,480))
        route=RouteState('attributes','Attributes')
        text,modifier=attribute_sheet.details(self.sim,attribute_sheet.KEYS[0])
        with patch.object(attribute_sheet,"details",return_value=((text+"\n")*5,modifier)):
            attribute_sheet.draw(t,self.sim,route)
        picks=[token for rect,token in t._pointer_targets if token.startswith('ATTR:')]
        self.assertCountEqual(picks,[f'ATTR:{i}' for i in range(len(ATTRIBUTES))])
        self.assertGreater(route.payload["last_page"],0)
        for rect,token in t._pointer_targets:
            self.assertTrue(t.screen.get_rect().contains(rect))
            self.assertEqual(t._hit_token(rect.center),token)
        with patch.object(t,'read_key',side_effect=['PGDN','ATTR:1','END','DOWN','HOME','ESC']):
            attribute_sheet.show(t,self.sim,self.nav)
        self.assertIs(self.nav.current,self.parent)
        self.assertEqual(before,self.sim.state.to_dict())

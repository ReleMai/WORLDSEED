import re
import tempfile
import unittest
from pathlib import Path

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position, Vitals
from worldseed.entities.store import EntityStore
from worldseed.persistence.database import WorldDatabase
from worldseed.sim.engine import Simulation
from worldseed.systems.state import LivingWorldState
from worldseed.ui.layout import compute_layout, screen_width, regional_grid
from worldseed.ui.navigation import WORLD_CONSOLE_ROOT, ACTION_COMBAT
from worldseed.ui.renderer import Renderer
from worldseed.ui.router import classify_key, DIRECT_MENUS
from worldseed.ui.screens import help_screen
from worldseed.ui.widgets import panel, select_menu
from worldseed.world.generator import WorldGenerator
from worldseed.world.world import World

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def setUpModule():
    # pygame-ce registers Windows DLL search paths on import. Do this before
    # individual tests snapshot/restore os.environ for their dummy SDL drivers.
    from worldseed.ui.pygame_terminal import PygameTerminal
    if PygameTerminal.available():
        import pygame


class GatehouseHudTests(unittest.TestCase):
    def test_pottery_impressions_have_renderable_portrait_icons(self):
        from worldseed.systems import moodlets
        from worldseed.ui.portrait_rail import _icon
        for key in ("clay_hands","centred","fired","cracked","masterpiece"):
            mood = moodlets.STORIES[key][1]
            self.assertTrue(_icon(mood.icon,26).get_bounding_rect().width)

    def test_relationship_projections_and_portrait_do_not_rewrite_state(self):
        from worldseed.ui.journal_badges import rank
        from worldseed.systems import moodlets
        self.assertEqual([0,0,1,1,2,10,10],[rank(s) for s in (-12,0,1,10,11,100,124)])
        state = LivingWorldState()
        moodlets.remember(state,"home",30)
        before = state.to_dict()
        self.assertIn("Keys of my own",[m.title for m in moodlets.active(state,Vitals(),31)])
        self.assertEqual(before,state.to_dict())

    def test_civil_clock_on_midnight_noon_and_date_rollover(self):
        from worldseed.core.clock import GameClock, civil_time
        self.assertEqual([civil_time(i) for i in (0,720,1027,1441)],
                         ["12:00 AM","12:00 PM","5:07 PM","12:01 AM"])
        self.assertEqual(GameClock(1440*120).label(), "Y2 Spring 1, 12:00 AM")


class FireGaugeTests(unittest.TestCase):
    def test_visible_fuel_gauge_is_observational_and_stays_in_view(self):
        from types import SimpleNamespace
        try:
            import pygame as pg
        except ImportError:
            self.skipTest('requires pygame')
        from worldseed.presentation.worldspace import WorldCamera,WorldFoot
        from worldseed.ui.fire_controls import gauge
        pg.font.init()
        viewer = WorldFoot(.5,.5,0)
        for w,h in ((320,180),(1920,1080)):
            target = pg.Surface((w,h),pg.SRCALPHA)
            term = SimpleNamespace(pg=pg,screen=target,small_font=pg.font.Font(None,15))
            view = target.get_rect().inflate(-12,-12)
            meters = (((1,0,0),180,360,False),((0,1,0),-4,360,False))
            snap = SimpleNamespace(camera=WorldCamera(viewer,view.width,view.height,24),
                viewer=viewer,interior=False,meters=meters,fires=())
            gauge(term,snap,view)
            self.assertTrue(view.contains(target.get_bounding_rect()))
            self.assertGreater(target.get_bounding_rect().width,60)
            self.assertEqual(snap.meters,meters)


class AtlasTravelNavigationTests(unittest.TestCase):
    def test_escape_returns_to_same_map_selection_without_walking(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from worldseed.ui.atlas_map import open_atlas

        sim = SimpleNamespace(player_pos=WorldPos(12,14),state=object())
        frames = []
        keys = iter(('ATLAS:travel','ESC','ESC'))
        def draw(_):
            state = term._atlas_controls
            if not frames:
                state.page,state.selected,state.center = 4,'lake',(25,35)
            frames.append((state.travelling,state.page,state.selected,state.center))
        term = SimpleNamespace(present_region_map=draw,read_key=keys.__next__)
        with patch('worldseed.systems.hex_travel.unavailable',return_value=''):
            self.assertIsNone(open_atlas(term,sim))
        self.assertEqual(frames[0],frames[-1])
        self.assertEqual(frames[1],(True,0,'',(12,14)))
        self.assertEqual(sim.player_pos,WorldPos(12,14))


class GraphicalStartupNavigationTests(unittest.TestCase):
    def test_potter_is_an_independent_village_scenario(self):
        from worldseed.ui.new_world import Draft
        from worldseed.ui.scenario_art import description
        from worldseed.systems.appearance import starting_gear
        draft = Draft(origin="workshop", profession="Farmer")
        draft.cycle("origin", 1, "potter")
        selected = draft.selection()
        self.assertEqual(selected.origin, "potter")
        self.assertIsNone(selected.profession)
        self.assertEqual(starting_gear(selected.origin), starting_gear("village"))
        self.assertIn("kiln", description(draft)[2])

    def test_workshop_choice_overrides_seed_and_survives_back_navigation(self):
        import os
        from unittest.mock import patch
        from worldseed.ui import startup
        from worldseed.ui.new_world import Draft
        from worldseed.ui.pygame_terminal import PygameTerminal
        from worldseed.ui.title_screen import TitleScreen
        if not PygameTerminal.available():
            self.skipTest("pygame optional")
        with tempfile.TemporaryDirectory() as root, patch.object(startup, "DEFAULT_SAVE_DIR", Path(root)), \
             patch.dict(os.environ, {"SDL_VIDEODRIVER":"dummy","SDL_AUDIODRIVER":"dummy"}):
            term = PygameTerminal(800,520)
            term.enter()
            self.addCleanup(term.restore)
            menu = TitleScreen(term,[])
            keys = iter(["\r","card","DOWN","RIGHT","RIGHT","RIGHT","UP","\t","ESC",
                         "RIGHT","LEFT","\t","\t","\t","\t"])
            read = term.read_key
            previews = []
            def key():
                token = next(keys)
                if token == "card":
                    rect = next(box for box, action in term._pointer_targets
                                if action == "UI_ACTION:adjust:2:workshop")
                    term.pg.event.clear()
                    term.pg.event.post(term.pg.event.Event(term.pg.MOUSEBUTTONDOWN,button=1,pos=rect.center))
                    return read()
                if menu.page == "review":
                    previews.append(next(menu.rows())[1])
                return token
            with patch.object(term,"read_key",side_effect=key), \
                 patch("worldseed.ui.title_screen.Draft",return_value=Draft(seed="copper")):
                selected = menu.run()
            self.assertEqual(selected.origin,"workshop")
            self.assertIn("Alchemist",previews[0])
            self.assertEqual(selected.profession, "Alchemist")
            self.assertEqual(bytes.fromhex(selected.seed_hex),b"copper")
            self.assertFalse(selected.path.exists())

    def test_capital_origin_is_selectable_by_card_and_keyboard(self):
        from worldseed.ui.new_world import Draft, MODES
        draft = Draft()
        draft.cycle("origin", -1)
        self.assertEqual(MODES[draft.origin], "Capital")
        draft.cycle("origin", 1)
        self.assertEqual(draft.origin, "wilderness")
        draft.cycle("origin", 1, "capital")
        self.assertEqual(draft.origin, "capital")

    def test_first_night_mode_card_and_keyboard_preserve_appearance_choices(self):
        import os
        from unittest.mock import patch
        from worldseed.systems import night_start
        from worldseed.ui import startup
        from worldseed.ui.pygame_terminal import PygameTerminal
        from worldseed.ui.title_screen import TitleScreen
        if not PygameTerminal.available():
            self.skipTest("pygame optional")
        with tempfile.TemporaryDirectory() as root, patch.object(startup, "DEFAULT_SAVE_DIR", Path(root)), \
             patch.dict(os.environ, {"SDL_VIDEODRIVER":"dummy","SDL_AUDIODRIVER":"dummy"}):
            term = PygameTerminal(800,520)
            term.enter()
            self.addCleanup(term.restore)
            menu = TitleScreen(term,[])
            keys = iter(["\r","card","\t","ESC","LEFT","\t","ESC","RIGHT","\t","\t","\t","\t"])
            read = term.read_key
            shown = []
            def key():
                token = next(keys)
                if token == "card":
                    rect = next(box for box,name in term._pointer_targets
                                if name == "UI_ACTION:adjust:2:"+night_start.ORIGIN)
                    term.pg.event.clear()
                    term.pg.event.post(term.pg.event.Event(term.pg.MOUSEBUTTONDOWN,button=1,pos=rect.center))
                    return read()
                if menu.page == "survivor":
                    shown.append((menu.draft.origin,any(row.key=="tunic" for row,_ in menu.rows())))
                return token
            with patch.object(term,"read_key",side_effect=key):
                selected = menu.run()
            self.assertEqual(shown,[(night_start.ORIGIN,False),("village",True),(night_start.ORIGIN,False)])
            self.assertEqual(selected.origin,night_start.ORIGIN)
            self.assertFalse(selected.path.exists())

    def test_creation_escape_restores_each_parent_and_does_not_create_a_world(self):
        import os
        from unittest.mock import patch
        from worldseed.ui import startup
        from worldseed.ui.pygame_terminal import PygameTerminal
        if not PygameTerminal.available():
            self.skipTest('pygame optional')
        with tempfile.TemporaryDirectory() as root, patch.object(startup, 'DEFAULT_SAVE_DIR', Path(root)), \
             patch.dict(os.environ, {'SDL_VIDEODRIVER':'dummy', 'SDL_AUDIODRIVER':'dummy'}):
            term = PygameTerminal(800, 520)
            term.enter()
            self.addCleanup(term.restore)
            frames = []
            keys = iter(['\r', 'DOWN', 'DOWN', '\t', 'DOWN', '\t', 'DOWN', 'DOWN',
                         '\r', 'PGDN', 'ESC', 'ESC', 'ESC', 'ESC', 'END', '\r'])
            def key():
                frames.append(term._title_screen.nav.snapshot())
                return next(keys)
            with patch.object(term, 'read_key', side_effect=key):
                self.assertIsNone(startup.main_menu(term))
            self.assertEqual(frames[10][-1], ('skills', 8, 8))
            for index in range(11, 15):
                self.assertEqual(frames[index], frames[index-1][:-1])
            self.assertEqual(list(Path(root).iterdir()), [])


class FieldInterfaceTests(unittest.TestCase):
    def test_pickup_notices_fit_above_log_and_expire_without_changing_play(self):
        from unittest.mock import patch
        from tests.test_homestead_safety import prepared_engine
        from worldseed.core.events import GatheredEvent
        from worldseed.sim.commands import FishingCommand
        from worldseed.ui import forester_hud
        from worldseed.ui.layout import field_docks
        from worldseed.ui.pickup_notice import LIFETIME
        term = self.term
        sim, _ = prepared_engine(self)
        before = sim.state.to_dict(), sim.clock.minute
        catch = GatheredEvent(1, sim.player_pos, 'core:channel_catfish', 1, 8256)
        term._input_mode = 'ui'
        term.present_gathered(FishingCommand(1,1,0,'rod'), [catch])
        notice = term._pickups
        self.assertIsNone(notice.frame(term, sim.registry, 42))
        self.assertIsNone(notice.started)
        term._input_mode = 'world'
        term._reduced_motion = False
        for size in ((480,360),(640,480),(1120,720),(1920,1080)):
            term.screen = term.pg.Surface(size)
            card, box, alpha = notice.frame(term, sim.registry, 500)
            self.assertTrue(term.screen.get_rect().contains(box))
            self.assertLess(box.bottom, field_docks(*size)[2][1])
            self.assertFalse(box.collidepoint(term.screen.get_rect().center))
            self.assertEqual(alpha, 0)
            self.assertEqual(notice.frame(term, sim.registry, 900)[2], 1)
            self.assertLess(notice.frame(term, sim.registry, 500+LIFETIME-50)[2], 1)
        term._reduced_motion = True
        with patch.object(term.pg.time, 'get_ticks', return_value=900):
            term._draw_chrome('WORLDSEED // LOCAL')
            forester_hud.draw(term, sim, Vitals(), '', 'Forest', {})
        self.assertEqual(notice.redraw_at, 500+LIFETIME)
        self.assertIsNone(notice.frame(term, sim.registry, 500+LIFETIME))
        self.assertIsNone(term._pickups)
        self.assertEqual(before, (sim.state.to_dict(), sim.clock.minute))

    def test_next_ground_target_replaces_receipt_and_restarts_animation(self):
        from worldseed.core.events import GatheredEvent
        from worldseed.sim.commands import PickupCommand
        term = self.term
        registry = ContentRegistry.load(DATA_DIR)
        term.present_gathered(PickupCommand(1), [GatheredEvent(1,WorldPos(1,1,0),"core:stone",1)])
        term._pickups.frame(term,registry,0)
        term.present_gathered(PickupCommand(1), [GatheredEvent(1,WorldPos(2,1,0),"core:wood",2)])
        self.assertEqual(term._pickups.rows,{("core:wood",0):2})
        self.assertTrue(term._pickups.entering)

    def test_multiple_pickup_stacks_combine_and_page_in_reduced_motion(self):
        from worldseed.core.events import GatheredEvent
        from worldseed.sim.commands import PickupCommand
        from worldseed.ui.pickup_notice import LIFETIME
        term = self.term
        term._reduced_motion = True
        registry = ContentRegistry.load(DATA_DIR)
        rows = [GatheredEvent(1, WorldPos(2,3,0), 'core:'+item, 2)
                for item in ('wood','bark','stone','fiber')]
        term.present_gathered(PickupCommand(1), rows)
        term.present_gathered(PickupCommand(1), rows[:1])
        notice = term._pickups
        self.assertEqual(notice.rows['core:wood',0],4)
        first, box, alpha = notice.frame(term, registry, 0)
        self.assertEqual(alpha, 1.)
        self.assertIs(notice.frame(term, registry, 900)[0], first)
        second, other, alpha = notice.frame(term, registry, LIFETIME)
        self.assertEqual(notice.rows, {('core:fiber',0):2})
        self.assertLess(other.h, box.h)
        self.assertIsNone(notice.frame(term, registry, LIFETIME*2))

    def test_titled_pickups_wrap_and_page_by_height_with_inventory_colors(self):
        from worldseed.core.events import GatheredEvent, ItemMark
        from worldseed.sim.commands import TacticalCommand
        from worldseed.ui.gear_text import RARITY
        from worldseed.ui.layout import pickup_area
        from worldseed.ui.pickup_notice import BONUS, LIFETIME, DETAIL_MS, _bonus_lines
        from worldseed.ui.field_style import face
        term = self.term
        term._reduced_motion = True
        registry = ContentRegistry.load(DATA_DIR)
        traits = (('value_percent', 13), ('damage_percent', 15), ('durability_percent', 12))
        events = []
        for rarity, count in [('Masterwork', 3), ('Rare', 2), ('Uncommon', 1), ('Common', 0)]:
            mark = ItemMark('Ornate Steel Greatsword of Force' if count > 1 else 'Steel Greatsword',
                            'core:steel', rarity, traits[:count])
            events.append(GatheredEvent(1, WorldPos(0,0,0), 'core:greatsword', 1, mark=mark))
        command = TacticalCommand(1, 'guard', 'loot_body')
        self.assertEqual(len(set(RARITY.values())), 4)
        for size in ((480,360), (640,480), (1120,720), (1920,1080)):
            term.screen = term.pg.Surface(size)
            term._input_mode = 'ui'
            term.present_gathered(command, events)
            notice = term._pickups
            self.assertEqual(notice.heading, 'BODY LOOT')
            self.assertEqual(len(notice.rows), 4)
            self.assertIsNone(notice.frame(term, registry, 0))
            term._input_mode = 'world'
            now = 9000
            shown = 0
            while term._pickups:
                frame = notice.frame(term, registry, now)
                if not frame:
                    break
                card, box, alpha = frame
                self.assertTrue(term.pg.Rect(pickup_area(*size)).contains(box))
                self.assertEqual(alpha, 1)
                self.assertIs(notice.frame(term, registry, now+50)[0], card)
                page = events[shown:shown+notice.page_size]
                colors = [RARITY[event.mark.rarity] for event in page]
                if any(event.mark.traits for event in page):
                    colors.append(BONUS)
                    self.assertEqual(notice.duration, LIFETIME + DETAIL_MS)
                for color in colors:
                    # A small antialiased glyph may have no fully opaque pixels.
                    mask = term.pg.mask.from_threshold(card, color, (16, 16, 16, 255))
                    self.assertGreater(mask.count(), 0, (size, color))
                shown += len(page)
                now += notice.duration
            self.assertEqual(shown, 4)
        font = face(term, 13)
        lines = _bonus_lines(traits, font, 120)
        self.assertEqual('  ·  '.join(lines), '+13% value  ·  +15% damage  ·  +12% durability')
        self.assertTrue(all(font.size(line)[0] <= 120 for line in lines))

    def test_event_log_expands_without_covering_the_menu(self):
        from worldseed.ui.layout import field_docks
        for width,height in ((800,600),(1280,720),(1920,1080),(2560,1440)):
            _,_,(x,y,w,h),menu,_=field_docks(width,height)
            self.assertLessEqual(x+w,menu[0])
            self.assertLessEqual(y+h,height)
            self.assertGreater(min(w,h),0)
            if width >= 1920:
                self.assertGreater(w,440)
                self.assertGreater(h,132)

    def test_explicit_pause_shows_walk_recovery_without_changing_time(self):
        from unittest.mock import patch
        from tests.test_homestead_safety import prepared_engine
        from worldseed.ui import forester_hud
        sim, _ = prepared_engine(self)
        before = sim.state.to_dict(), sim.clock.minute
        term = self.term
        for paused, held in ((True, True), (False, True), (False, False)):
            with patch.object(term, 'read_time_controls', return_value=dict(paused=paused,held=held,speed=1)), \
                    patch.object(forester_hud, 'label', wraps=forester_hud.label) as draw:
                term._draw_chrome('WORLDSEED // LOCAL')
                forester_hud.draw(term,sim,Vitals(),'','Forest',{})
                self.assertEqual(any('Paused · Space' in str(c.args[2]) for c in draw.call_args_list), paused)
        self.assertEqual(before,(sim.state.to_dict(), sim.clock.minute))

    def test_forester_rails_and_shortcuts_use_live_targets_at_all_sizes(self):
        from tests.test_homestead_safety import prepared_engine
        from worldseed.entities.components import Inventory, Vitals
        from worldseed.ui import forester_hud
        from worldseed.ui.router import HUD_BUTTONS, QUICK_KEYS, FIELD_MENUS
        sim, _ = prepared_engine(self)
        inv = sim.entities.get(sim.player_id, Inventory)
        inv.add('core:stone_axe', 1)
        term, pg = self.term,self.term.pg
        original = term.screen
        before = (sim.state.to_dict(), sim.clock.minute, inv.items.copy())
        try:
            for size in ((640,480),(960,540),(1280,720),(1600,900),(2560,1440)):
                term.screen = pg.Surface(size)
                term.display_options.update(hotbar='Right edge',hotbar_visible=True)
                term._drawing_target = False
                term._draw_chrome('WORLDSEED // LOCAL')
                forester_hud.draw(term,sim,Vitals(),'Ready','Forest',{'temp_c':7})
                targets = {key:box for box,key in term._pointer_targets}
                self.assertEqual([title.split()[0] for _,title,_ in term._hud_tooltips[:4]],
                                 ['Health','Stamina','Food','Water'])
                self.assertEqual(len(term._hud_stance_targets),3)
                events = targets['FOOTER_TAB:activity']
                self.assertEqual(events.y,targets['FOOTER_TAB:combat'].y)
                self.assertLess(events.x,targets['FOOTER_TAB:combat'].x)
                self.assertTrue(any(text=='Ready' for _,title,text in term._hud_tooltips if title=='Event'))
                for key in [token for _,token in HUD_BUTTONS+FIELD_MENUS]+list(QUICK_KEYS)+[
                        'UI_STANCE:normal','UI_STANCE:stalk','UI_STANCE:aggressive',
                        'UI_TIME:pause','UI_TIME:1','UI_TIME:2','UI_TIME:3',
                        'FOOTER_TAB:combat','FOOTER_TAB:activity','UI_LOG_SLIDE','UI_GEAR_TOGGLE']:
                    rect = targets[key]
                    self.assertTrue(term.screen.get_rect().contains(rect), (size,key))
                    # Floating controls cover the terrain and take precedence over it.
                    self.assertTrue(forester_hud.viewport(term).contains(rect))
                    self.assertFalse(rect.collidepoint(term.screen.get_rect().center))
                    self.assertEqual(term._hit_token(rect.center),key)
                    self.assertTrue(all(not rect.colliderect(other) for k,other in targets.items() if k!=key))
                self.assertEqual(before,(sim.state.to_dict(),sim.clock.minute,inv.items))
        finally:
            term.screen = original

    def test_log_handle_accepts_a_click_and_drag_and_releases_terrain(self):
        from tests.test_homestead_safety import prepared_engine
        from worldseed.entities.components import Vitals
        from worldseed.ui import forester_hud, field_controls
        t = self.term
        pg = t.pg
        sim,_ = prepared_engine(self)
        before = sim.state.to_dict(), sim.clock.minute
        self.addCleanup(setattr,t,'screen',t.screen)
        t.screen = pg.Surface((960,540))
        t._input_mode = 'world'
        t._reduced_motion = False
        def paint():
            t._drawing_target = False
            t._draw_chrome('WORLDSEED // LOCAL')
            forester_hud.draw(t,sim,Vitals(),'Ready','Forest',{})
            return {key:rect for rect,key in t._pointer_targets}

        targets = paint()
        point = targets['UI_LOG_SLIDE'].center
        pg.event.clear()
        for kind in (pg.MOUSEBUTTONDOWN,pg.MOUSEBUTTONUP):
            pg.event.post(pg.event.Event(kind,button=1,pos=point))
        pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
        self.assertEqual(t.read_key(),'UI_REDRAW')
        pg.event.clear()
        start = t._log_slide[0]
        self.assertAlmostEqual(field_controls._log_fraction(t,start+115),.5)
        self.assertEqual(field_controls._log_fraction(t,start+231),0)
        hidden = paint()
        self.assertNotIn('FOOTER_TAB:activity',hidden)
        self.assertFalse(any(r.collidepoint(point) for r in t._field_regions))
        handle = hidden['UI_LOG_SLIDE']
        t._reduced_motion = True
        for kind,position in ((pg.MOUSEBUTTONDOWN,handle.center),
                              (pg.MOUSEMOTION,point),(pg.MOUSEBUTTONUP,point)):
            pg.event.post(pg.event.Event(kind,button=1,pos=position))
        pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
        self.assertEqual(t.read_key(),'UI_REDRAW')
        self.assertEqual(t.read_key(),'UI_REDRAW')
        pg.event.clear()
        self.assertIn('FOOTER_TAB:activity',paint())
        self.assertEqual((sim.state.to_dict(),sim.clock.minute),before)

    def test_map_tracker_fits_field_and_never_steals_movement(self):
        from tests.test_homestead_safety import prepared_engine
        from worldseed.ui import forester_hud, atlas_map
        sim,_ = prepared_engine(self)
        t = self.term
        self.addCleanup(setattr,t,"screen",t.screen)
        atlas_map.begin_atlas(t,sim)
        chart = t._atlas_controls
        chart.pin = (sim.player_pos.x+6,sim.player_pos.y)
        chart.pin_label = "Bakery"
        before = sim.state.to_dict()
        for size in ((640,480),(1920,1080)):
            t.screen=t.pg.Surface(size)
            t._draw_chrome("WORLDSEED // LOCAL")
            forester_hud.draw(t,sim,Vitals(),"","Forest",{})
            box,text,_ = next(tip for tip in t._hud_tooltips if 'Bakery' in tip[1])
            self.assertIn("Bakery",text)
            self.assertIn("6 cells E",text)
            self.assertTrue(t.screen.get_rect().contains(box))
            self.assertFalse(any(rect.colliderect(box) for rect,_ in t._pointer_targets))
        self.assertEqual(before,sim.state.to_dict())

    def test_hotbar_layout_visibility_and_shortcuts_are_local_preferences(self):
        import tempfile
        from unittest.mock import patch
        from pathlib import Path
        from tests.test_homestead_safety import prepared_engine
        from worldseed.ui import forester_hud, startup_options, field_controls
        from worldseed.ui.router import QUICK_KEYS, classify_key
        sim,_ = prepared_engine(self)
        t = self.term
        old = t.screen
        self.addCleanup(setattr,t,'screen',old)
        before = sim.state.to_dict(),sim.clock.minute
        def draw():
            t._drawing_target=False
            t._draw_chrome('WORLDSEED // LOCAL')
            forester_hud.draw(t,sim,Vitals(),'Ready','Forest',{})
            targets=dict((key,rect) for rect,key in t._pointer_targets)
            for key,rect in targets.items():
                self.assertTrue(t.screen.get_rect().contains(rect),key)
                self.assertEqual(t._hit_token(rect.center),key)
                self.assertFalse(any(rect.colliderect(other) for k,other in targets.items() if k!=key),key)
            return targets
        with tempfile.TemporaryDirectory() as temp, patch.object(startup_options,'OPTIONS_PATH',Path(temp)/'display.json'):
            startup_options.load_options(t)
            self.assertEqual(t.display_options['hotbar'],'Right edge')
            for layout in ('Right edge','Above menus'):
                for size in ((640,480),(960,540),(1280,720),(1600,900),(2560,1440)):
                    t.screen=t.pg.Surface(size)
                    targets=draw()
                    slots=[targets[k] for k in QUICK_KEYS]
                    self.assertEqual(len({r.x if layout=='Right edge' else r.y for r in slots}),1)
                    self.assertEqual(len({r.y if layout=='Right edge' else r.x for r in slots}),8)
                    self.assertLess(slots[-1].bottom,targets['i'].top)
                t.pg.event.clear()
                t.pg.event.post(t.pg.event.Event(t.pg.MOUSEBUTTONDOWN,button=1,pos=targets['UI_GEAR_TOGGLE'].center))
                t.pg.event.post(t.pg.event.Event(t.pg.KEYDOWN,key=t.pg.K_ESCAPE,unicode=''))
                self.assertEqual(t.read_key(),'UI_REDRAW')
                t.pg.event.clear()
                now=t._gear_slide[0]
                t._reduced_motion=False
                self.assertAlmostEqual(field_controls._reveal(t,now+90),.5)
                self.assertEqual(field_controls._reveal(t,now+181),0)
                hidden=draw()
                self.assertTrue(set(QUICK_KEYS).isdisjoint(hidden))
                self.assertEqual(classify_key('2').kind,'quick')
                self.assertIn('UI_GEAR_TOGGLE',hidden)
                startup_options.load_options(t)
                self.assertFalse(t.display_options['hotbar_visible'])
                self.assertEqual(t.display_options['hotbar'],layout)
                t._reduced_motion=True
                field_controls.toggle_gear(t)
                self.assertIn('1',draw())
                self.assertIsNone(t._gear_slide)
                self.assertFalse(startup_options.change_option(t,'hotbar',1))
        self.assertEqual(before,(sim.state.to_dict(),sim.clock.minute))

    def test_visible_menu_click_closes_once_and_pack_returns_to_paused_prompt(self):
        from types import SimpleNamespace
        from tests.test_homestead_safety import prepared_engine
        from worldseed.ui import forester_hud
        from worldseed.ui.live_panels import LivePanels, ReturnToWorld
        from worldseed.ui.router import classify_key, FIELD_MENUS, HUD_BUTTONS
        from worldseed.ui.quick_equipment import PACK, QUICK, prompt_key
        from worldseed.ui.widgets import MenuRow
        t, pg = self.term, self.term.pg
        sim, _ = prepared_engine(self)
        original = t.screen
        self.addCleanup(setattr, t, 'screen', original)
        t.screen = pg.Surface((1280,720))
        clock = SimpleNamespace(_pause_depth=0, effective_paused=True)
        t._live_panels = live = LivePanels(t,None,None,clock)
        t._draw_chrome('WORLDSEED // LOCAL')
        forester_hud.draw(t,sim,Vitals(),'','Forest',{'temp_c':7})
        buttons = {key:area for area,key in live.menu_buttons}
        self.assertEqual(set(buttons),{k for _,k in HUD_BUTTONS+FIELD_MENUS})
        t.present_menu('Actions',[MenuRow('view','Look')],0)
        def click(box):
            pg.event.clear()
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=box.center))
            pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
        for area,key in live.menu_buttons:
            live.active_menu = classify_key(key)
            clock._pause_depth = int(key=='ESC')
            click(area)
            with self.assertRaises(ReturnToWorld):
                t.read_key()
            self.assertIsNone(live.event)
        clock._pause_depth = 1
        live.active_menu = None
        click(buttons['i'])
        self.assertEqual(prompt_key(t), PACK)
        click(live.gear_buttons[0][0])
        self.assertEqual(prompt_key(t), QUICK+'1')
        self.assertFalse(live.allow_gear)
        t._current_presentation = 'inventory_unified'
        t._floating_feature_shell('inventory_unified','Inventory','Pack')
        self.assertLessEqual(t._live_bounds.bottom, buttons['i'].top)
        self.assertEqual(live.outside(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=buttons['i'].center)), 'ESC')
        self.assertIsNone(live.event)
        t._live_bounds = buttons['i']
        self.assertIsNone(live.outside(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=buttons['i'].center)))
        pg.event.clear()

    def test_smelter_hud_opens_real_pack_equips_tongs_and_controls_time(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from tests.test_homestead_safety import prepared_engine
        from tests.test_dev90_workshop import street
        from worldseed import app
        from worldseed.sim.realtime import RealtimeSimulationDriver
        from worldseed.systems import smith_shop, workshop_start
        from worldseed.systems.gear_slots import in_hand
        from worldseed.ui import forester_hud, smelting
        from worldseed.ui.live_panels import LivePanels, StationHud
        from worldseed.ui.widgets import MenuRow
        t, pg = self.term, self.term.pg
        sim, _ = prepared_engine(self)
        sim.state.player_origin = 'workshop'
        sim.entities.get(sim.player_id, Inventory).items.clear()
        street(sim)
        workshop_start.begin(sim, 'Blacksmith')
        sim.state.player_quick_slots = {'5':smith_shop.TONGS}
        ctx = SimpleNamespace(sim=sim, entities=sim.entities, registry=sim.registry, player_id=sim.player_id)
        driver = RealtimeSimulationDriver(sim)
        self.addCleanup(setattr, t, 'screen', t.screen)
        t.display_options.update(hotbar='Right edge',hotbar_visible=True)
        t._reduced_motion = True
        def redraw():
            t._draw_chrome('WORLDSEED // INTERIOR')
            forester_hud.draw(t, sim, Vitals(), '', 'Smithy', {})
        def dispatch(key):
            return app._field_action(ctx, t, driver, key, classify_key(key))
        live = t._live_panels = LivePanels(t,redraw,None,driver,redraw=redraw,dispatch=dispatch)
        before = sim.state.to_dict(), sim.clock.minute
        for size in ((640,480),(2560,1392),(1280,720)):
            t.screen = pg.Surface(size)
            redraw()
            hud = StationHud(t,t.screen.copy())
            box = hud.fit(pg.Rect(0,0,1250,785), (1000,628))
            keys = {key:rect for rect,key in live.field_buttons}
            for key in ('5','i','UI_TIME:2','UI_TIME:pause','UI_HAND:R','UI_STANCE:normal'):
                self.assertFalse(box.colliderect(keys[key]), (size,key))
        self.assertEqual(before, (sim.state.to_dict(), sim.clock.minute))
        clock = pg.time.Clock()
        def press(key):
            return pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=keys[key].center)
        def esc():
            pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
        pg.event.clear()
        pg.event.post(press('i'))
        esc()
        for key in ('5','UI_TIME:2','UI_TIME:pause'):
            pg.event.post(press(key))
        esc()
        with patch.object(app,'_inventory_menu',wraps=app._inventory_menu) as inventory, \
                patch.object(smelting, 'Smelter', wraps=smelting.Smelter) as crucible:
            self.assertIsNone(smelting.play(ctx,t))
            crucible.assert_called_once_with(ctx,t)
            inventory.assert_called_once_with(ctx,t)
        self.assertEqual(in_hand(sim.state), smith_shop.TONGS)
        self.assertEqual((driver.speed,driver.paused), (2,True))
        # A button covered by the station cannot also activate a field action.
        pg.event.post(press('5'))
        self.assertEqual(len(list(hud.events(keys['5'],clock))),1)
        self.assertEqual(in_hand(sim.state), smith_shop.TONGS)
        # The same HUD buttons must work through a scoped Options pause.
        with driver.pause_realtime():
            for key in ('5','UI_TIME:3'):
                t.present_feature_menu('field_pause','Options',[MenuRow('resume','Resume')],0,total=1)
                pg.event.post(press(key))
                esc()
                self.assertEqual(t.read_key(),'UI_REDRAW')
                pg.event.clear()
            self.assertTrue(driver.effective_paused)
        self.assertFalse(driver.effective_paused)
        self.assertEqual(driver.speed,3)
        self.assertNotEqual(in_hand(sim.state),smith_shop.TONGS)
        self.assertIsNone(live.event)

    def test_hotbar_handle_works_beside_paused_menu_without_dismissing_it(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from tests.test_homestead_safety import prepared_engine
        from worldseed.ui import forester_hud
        from worldseed.ui.live_panels import LivePanels
        from worldseed.ui.widgets import MenuRow
        sim,_=prepared_engine(self)
        t,pg=self.term,self.term.pg
        old=t.screen
        self.addCleanup(setattr,t,'screen',old)
        t.screen=pg.Surface((1280,720))
        t.display_options.update(hotbar='Right edge',hotbar_visible=True)
        t._reduced_motion=True
        def redraw():
            t._draw_chrome('WORLDSEED // LOCAL')
            forester_hud.draw(t,sim,Vitals(),'','Forest',{})
        clock=SimpleNamespace(_pause_depth=1,effective_paused=True)
        t._live_panels=live=LivePanels(t,None,None,clock,redraw=redraw)
        before=sim.state.to_dict(),sim.clock.minute
        redraw()
        with patch('worldseed.ui.startup_options.save_settings',return_value=''):
            for expected in (False,True):
                t.present_feature_menu('field_pause','Options',[MenuRow('resume','Resume')],0,total=1)
                self.assertFalse(t._live_bounds.colliderect(live.gear_handle))
                event=pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=live.gear_handle.center)
                self.assertEqual(live.outside(event),'UI_REDRAW')
                self.assertEqual(t._current_presentation,'field_pause')
                self.assertEqual(bool(live.gear_buttons),expected)
                self.assertIsNone(live.event)
        self.assertEqual(before,(sim.state.to_dict(),sim.clock.minute))

    def test_equipment_click_and_right_click_are_modal_safe(self):
        from worldseed.ui.router import classify_key
        t = self.term
        pg = t.pg
        t._input_mode = 'world'
        t._pointer_targets = [(pg.Rect(20,20,42,42),'2')]
        for button, expected in ((1,'quick'),(3,'bind')):
            pg.event.clear()
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN,pos=(30,30),button=button))
            pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
            intent = classify_key(t.read_key())
            self.assertEqual((intent.kind,intent.value),(expected,'2'))
        for key in ('0','9','UI_BIND:0','UI_BIND:11'):
            self.assertNotIn(classify_key(key).kind,('quick','bind'))

    def test_release_vital_colors_and_live_portrait(self):
        from worldseed.ui.gpu_hud import vital_bars
        from worldseed.presentation.character_models import player_look
        from worldseed.presentation.conversation_art import field_portrait
        state = LivingWorldState()
        before = state.to_dict()
        self.assertEqual(len({v.color for v in vital_bars(Vitals())}),4)
        self.assertEqual(field_portrait(player_look(state)).get_size(),(58,58))
        self.assertEqual(state.to_dict(),before)


    def test_field_level_and_experience_use_same_read_only_progress_at_both_sizes(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from worldseed.core.events import GameEvent
        from worldseed.ui import experience_hud
        state=LivingWorldState()
        state.player_experience=160
        state.player_name='A very long name ' * 10
        sim=SimpleNamespace(state=state,log=[GameEvent(1,'Delivery complete.',40)])
        before=state.to_dict()
        term=self.term
        for width,height in ((432,95),(600,140)):
            rect=term.pg.Rect(0,0,width,height)
            with patch.object(term,'small_font',Mock(wraps=term.small_font)) as font:
                experience_hud.draw_identity(term,state,5,165,132,font)
                term._draw_footer(rect,sim.log[0].message,sim)
            rendered=[call.args[0] for call in font.render.call_args_list]
            self.assertEqual(rendered.count('Lv 2'),2)
            self.assertIn('60 / 120 XP',rendered)
            self.assertIn('+40 XP',rendered)
            self.assertEqual(rendered.count(sim.log[0].message),1)
            self.assertEqual(term._activity_footer_context[0],rect)
            y=next(y for y in range(height-28,height)
                   if term.screen.get_at((width//3,y))[:3]==experience_hud.GILT[0])
            row=[term.screen.get_at((x,y))[:3] for x in range(width)]
            self.assertLessEqual(abs(row.count(experience_hud.TRACK)-row.count(experience_hud.GILT[0])),1)
        self.assertEqual(before,state.to_dict())

    def test_multiline_signs_and_damage_fit_one_chronicle_row_per_entry(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        term = self.term
        rect = term.pg.Rect(0, 0, 600, 140)
        raw = "Dravik\r\n\n‘tekov’\u2028Learned\\nriver"
        sim = SimpleNamespace(log=[SimpleNamespace(message=raw)],
                              state=SimpleNamespace(player_combat_log=[dict(source=raw, amount=2)]))
        for tab in ("activity", "combat"):
            term._world_activity_tab = tab
            with patch.object(term, "_fit_ui_text", wraps=term._fit_ui_text) as fit:
                term._draw_footer(rect, raw, sim)
            rows = [call.args[0] for call in fit.call_args_list if "Dravik" in call.args[0]]
            self.assertEqual(len(rows), 1)
            self.assertIn("Dravik ‘tekov’ Learned river", rows[0])
            self.assertEqual(len(rows[0].splitlines()), 1)
        self.assertEqual(sim.log[0].message, raw)
        self.assertEqual(sim.state.player_combat_log[0]["source"], raw)

    def test_combat_wasd_remains_a_discrete_choice_with_continuous_movement_installed(self):
        from worldseed.ui.live_panels import LivePanels
        from worldseed.ui.router import classify_key
        t,pg=self.term,self.term.pg
        t.set_combat_callback(lambda: True)
        t.set_free_movement_callback(lambda *args:self.fail('unexpected real-time step'))
        t._live_panels=LivePanels(t,None,None,None)
        pg.event.clear()
        for mode in ('ui','world'):
            t._input_mode=mode
            t._current_presentation='encounter'
            for event in (pg.KEYDOWN,pg.KEYDOWN,pg.KEYUP):
                pg.event.post(pg.event.Event(event,key=pg.K_w,unicode='w'))
            pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
            self.assertEqual(classify_key(t.read_key()).value,(0,-1))
            self.assertEqual(t.read_key(),'ESC')

    def test_secondary_click_repicks_through_context_popup_on_new_frame(self):
        from types import SimpleNamespace
        from worldseed.ui.live_panels import LivePanels, ReturnToWorld
        from worldseed.ui.widgets import MenuRow
        t,pg=self.term,self.term.pg
        def draw():
            t._draw_chrome('WORLDSEED // LOCAL')
            t._hover_context={'used':pg.Rect(0,0,600,420),'left':2,'top':5,'tile_px':32}
        t._live_panels=live=LivePanels(t,draw,None,SimpleNamespace(_pause_depth=0,effective_paused=False))
        draw()
        t._context_menu_origin=(140,100)
        t.present_feature_menu('world_context','Actions',[MenuRow('look','Inspect')],0)
        pos=next(r.center for r,k in t._pointer_targets if k=='UI_SELECT:0')
        pg.event.clear()
        pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN,button=3,pos=pos))
        pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
        with self.assertRaises(ReturnToWorld):t.read_key()
        draw()
        t._hover_context['left']=13
        self.assertEqual(t.read_key(),f'UI_WORLD_MENU:{13+pos[0]//32}:{5+pos[1]//32}')
        self.assertIsNone(live.event)

    def test_inventory_includes_gear_and_health_remains_separate(self):
        from worldseed.ui.router import HUD_BUTTONS, classify_key
        hud = dict(HUD_BUTTONS)
        self.assertEqual(tuple(hud), ('Inventory','Health','Attributes','Skills','Crafting','Build',
                                      'Journal','Map','Options'))
        self.assertFalse({'Actions','World','Look'} & hud.keys())
        self.assertEqual(classify_key(hud['Skills']).value,'skills')
        self.assertEqual(classify_key(hud['Attributes']).value,'attributes')
        self.assertNotEqual(hud['Skills'],hud['Attributes'])
        self.assertEqual(classify_key(hud['Journal']).value,'journal')
        self.assertEqual(classify_key(hud['Options']).kind,'pause')
        self.assertEqual(hud['Crafting'],'c')
        self.assertEqual(classify_key(hud['Crafting']).value,'c')
        self.assertNotIn('Gear',hud)
        self.assertEqual(classify_key(hud['Inventory']).value,'i')
        self.assertNotEqual(hud['Health'],hud['Inventory'])
        from worldseed.ui.health_pages import TABS, TITLES
        self.assertEqual(dict(zip(TABS, TITLES, strict=True)), {
            'External': 'External Wounds', 'Internal': 'Internal Wounds',
            'Nutrition': 'Nutrition', 'Recovery': 'Illness & Recovery',
        })
        self.assertEqual(classify_key('UI_VOLUME:book:3').value,'UI_VOLUME:book:3')

    def setUp(self):
        import os
        from unittest.mock import patch
        from worldseed.ui.pygame_terminal import PygameTerminal
        if not PygameTerminal.available():
            self.skipTest('pygame optional')
        self.enterContext(patch.dict(os.environ, {'SDL_VIDEODRIVER':'dummy', 'SDL_AUDIODRIVER':'dummy'}))
        self.term = PygameTerminal(640, 480)
        self.term.enter()
        self.addCleanup(self.term.restore)

    def test_lore_book_tabs_keep_cursor_and_escape_leaves_one_route(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from worldseed.ui.lore_journal import open_journal
        from worldseed.ui.session import NavigationStack, RouteState
        state=LivingWorldState()
        state.player_rumors=['Letter '+str(i)+' x'*260 for i in range(24)]
        sim=SimpleNamespace(state=state,world=SimpleNamespace(registry=ContentRegistry.load(DATA_DIR)),
            known_event_ids=set,known_npc_ids=set,visited_settlement_ids=set)
        nav=NavigationStack(RouteState('console','World Console',3,1))
        nav.push(RouteState('group:world','World',0,0))
        parent=nav.snapshot()
        before=state.to_dict()
        def commands():
            yield 'END'
            yield 'BOOK:later'
            self.assertEqual((nav.current.selected,nav.current.scroll),(24,1))
            yield 'RIGHT'
            yield 'LEFT'
            self.assertEqual((nav.current.selected,nav.current.scroll),(24,1))
            self.assertNotIn('BOOK:new',{token for _,token in self.term._pointer_targets})
            yield 'BOOK:tab:Notes'
            self.assertIn('BOOK:new',{token for _,token in self.term._pointer_targets})
            yield 'BOOK:new'
            self.assertEqual(nav.current.route_id,'write-note')
            yield 'ESC'
            self.assertEqual(nav.current.route_id,'journal')
            for size in ((640,480),(800,520),(1600,900)):
                self.term._resize(*size)
                yield 'RESIZE'
                panel=self.term._live_bounds
                self.assertTrue(self.term.screen.get_rect().contains(panel))
                for rect,token in self.term._pointer_targets:
                    self.assertTrue(panel.contains(rect),(size,token,rect,panel))
            yield 'ESC'
        with patch.object(self.term,'read_key',side_effect=commands()):
            open_journal(self.term,sim,nav)
        self.assertEqual(nav.snapshot(),parent)
        self.assertEqual(before,state.to_dict())

    def test_journal_people_languages_and_conversations_pop_one_page_per_escape(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from worldseed.systems import language, place_knowledge
        from worldseed.systems.state import NPCState
        from worldseed.ui.lore_journal import open_journal
        from worldseed.ui.lore_entries import reading_list
        from worldseed.ui.session import NavigationStack, RouteState
        state=LivingWorldState()
        npc=state.npcs["n"]=NPCState("n","Vera Rill",35,"baker",[],1,1,0,"","")
        state.discovered_npcs.append("n")
        state.introduced_npcs.append("n")
        place_knowledge.remember(state,npc,"well","How are you?","Fine.",20)
        place_knowledge.remember(state,npc,"work","Your work?","Bread. "*100,22)
        a,b=language.CODES[:2]
        state.player_languages={a:25,b:100}
        state.player_vocabulary={a:list(next(iter(language.categories().values()))),b:["sword"]}
        sim=SimpleNamespace(state=state,world=SimpleNamespace(registry=ContentRegistry.load(DATA_DIR)),
            known_event_ids=set,known_npc_ids=set,visited_settlement_ids=set)
        nav=NavigationStack(RouteState("world","World",3,1))
        parent=nav.snapshot()
        before=state.to_dict()
        languages=reading_list(sim)["Knowledge"][0].children
        self.assertEqual([r.title for r in languages],["Avelin","Brannic"])
        self.assertIn("sword",languages[1].text)
        self.assertNotIn("Avelin",languages[1].text)
        def keys():
            yield "BOOK:tab:Conversations"
            yield "BOOK:later"
            saved=nav.snapshot()
            yield "BOOK:report"
            self.assertEqual(nav.current.route_id,"journal-group")
            yield "DOWN"
            yield "BOOK:report"
            self.assertEqual(nav.current.route_id,"journal-page")
            yield "ESC"
            self.assertEqual(nav.current.selected,1)
            yield "ESC"
            self.assertEqual(nav.snapshot(),saved)
            yield "BOOK:tab:Notoriety"
            yield "BOOK:tab:World"
            yield "BOOK:tab:People"
            self.assertIsNotNone(nav.current.payload["likeness"]("n"))
            for width,height in ((640,480),(1600,900)):
                self.term._resize(width,height)
                yield "RESIZE"
                self.assertTrue(all(self.term._live_bounds.contains(rect)
                                    for rect,key in self.term._pointer_targets))
            yield "BOOK:tab:Knowledge"
            saved=nav.snapshot()
            yield "BOOK:report"
            self.assertEqual(nav.current.title,"Languages")
            yield "BOOK:later"
            self.assertGreater(nav.current.scroll,0)
            yield "BOOK:row:1"
            self.assertEqual((nav.current.selected,nav.current.scroll),(1,0))
            yield "ESC"
            self.assertEqual(nav.snapshot(),saved)
            yield "ESC"
        with patch.object(self.term,"read_key",side_effect=keys()):
            open_journal(self.term,sim,nav)
        self.assertEqual(before,state.to_dict())
        self.assertEqual(nav.snapshot(),parent)

    def test_gameplay_window_keeps_clock_and_movement_and_returns_outside_click(self):
        from types import SimpleNamespace
        from worldseed.ui.live_panels import LivePanels, ReturnToWorld
        from worldseed.ui.terminal import pause_realtime_callback
        from worldseed.sim.realtime import RealtimeSimulationDriver
        from worldseed.ui.router import classify_key
        t = self.term
        pg = t.pg
        steps, minutes = [], []
        clock = RealtimeSimulationDriver(SimpleNamespace(advance_realtime=minutes.append),
                                         seconds_per_game_minute=1)
        t.set_realtime_callback(clock.pump)
        t.set_free_movement_callback(lambda dt,x,y,run: steps.append((x,y)))
        t._live_panels = live = LivePanels(t, lambda: t._draw_chrome('WORLDSEED // LOCAL'), None, clock)
        live.draw()
        t._input_mode = 'ui'
        t._current_presentation = 'character'
        t._live_bounds = pg.Rect(100,80,420,310)
        with pause_realtime_callback(t):
            clock.resume(0)
            self.assertEqual(clock.pump(1),1)
            t._held_movement = {pg.K_a: 1}
            t._active_movement_key = pg.K_a
            t._free_movement_last_ms = 10
            t._pump_free_movement(40)
            self.assertEqual(steps,[(-1,0)])
            clock.pause()
            self.assertEqual(clock.pump(2),0)
            self.assertEqual(minutes,[1])
        live.outside(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=(210,220)))
        self.assertIsNone(live.event)
        event = pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=(620,30))
        with self.assertRaises(ReturnToWorld):
            live.outside(event)
        self.assertIs(live.event,event)
        self.assertEqual(classify_key('UI_GEAR').value, 'gear')

    def test_journal_pages_long_inspection_and_preserves_parent_route(self):
        from unittest.mock import patch
        from worldseed.ui.session import NavigationStack, RouteState
        from worldseed.ui.widgets import view_text
        term = self.term
        nav = NavigationStack(RouteState('local', 'Local', selected=7, scroll=3))
        route = nav.push(RouteState('examine', 'Inspect'))
        lines = ['Ground ' + str(i) for i in range(150)]
        with patch.object(term, 'read_key', side_effect=['PGDN','END','ESC']):
            view_text(term, '\n'.join(lines), title='Inspect', state=route, breadcrumb='Local')
        panel = term._floating_panels['journal']
        self.assertLess(panel['w'], term.screen.get_width()-64)
        self.assertLess(panel['h'], term.screen.get_height()-64)
        self.assertEqual(route.scroll, len(lines) - term.journal_page(lines, True)[1])
        self.assertTrue(nav.back())
        self.assertEqual(nav.snapshot(), (('local', 7, 3),))

    def test_left_click_on_wagon_silhouette_speaks_to_one_admitted_train(self):
        from types import SimpleNamespace
        from worldseed.ui.scene_targets import sprite_targets
        term, pg = self.term, self.term.pg
        actor = SimpleNamespace(uid='caravan:87:wagon:0',foot=SimpleNamespace(x=-2.5,y=4.5,z=0),
                                authorized_visible=True,is_viewer=False)
        scene = SimpleNamespace(actors=[actor],current_cells={(-3,4,0)})
        draw = SimpleNamespace(visual_id='actor:'+actor.uid,bounds=(10,10,30,30),image_w=2,
                               image_h=1,rgba=bytes([255]*7+[0]),clip_rects=[(10,10,30,23)],
                               remembered=False,opacity=1.)
        term._input_mode='world'
        term._hover_context={'used':pg.Rect(0,0,200,200),'sprite_targets':sprite_targets(scene,[draw])}
        for point,expected in [((12,12),'UI_CARAVAN:-3:4:caravan:87'),((26,12),'ESC'),((12,26),'ESC')]:
            pg.event.clear()
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=point))
            pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
            self.assertEqual(term.read_key(),expected)

    def test_right_click_uses_admitted_opaque_pixels_and_falls_through_holes(self):
        from types import SimpleNamespace
        from worldseed.ui.scene_targets import sprite_targets
        term, pg = self.term, self.term.pg
        board = SimpleNamespace(uid='board', foot=SimpleNamespace(x=-222.5, y=634.5, z=0))
        scene = SimpleNamespace(objects=[board], current_cells={(-223,634,0)})
        draw = SimpleNamespace(visual_id='object:board', bounds=(10,10,30,30),
                               image_w=2, image_h=1, rgba=bytes([255]*7+[0]),
                               clip_rects=[(10,10,30,23)], remembered=False, opacity=1.)
        term._input_mode='world'
        term._hover_context={'used':pg.Rect(0,0,200,200),'left':0,'top':0,'tile_px':10,
                             'sprite_targets':sprite_targets(scene,[draw])}
        for pos, expected in [((12,12),'-223:634'), ((26,12),'2:1'), ((12,26),'1:2')]:
            pg.event.clear()
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=3, pos=pos))
            pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_ESCAPE, unicode=''))
            self.assertEqual(term.read_key(), 'UI_WORLD_MENU:' + expected)
        draw.remembered = True
        self.assertEqual(sprite_targets(scene,[draw]), [])
        draw.remembered = False
        scene.current_cells.clear()
        self.assertEqual(sprite_targets(scene,[draw]), [])


class AggressiveStanceRoutingTests(unittest.TestCase):
    def test_time_controls_are_bounded_and_read_only_on_narrow_toolbar(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from worldseed.ui.pygame_terminal import PygameTerminal
        if not PygameTerminal.available():self.skipTest('pygame optional')
        driver=SimpleNamespace(paused=True,effective_paused=True,speed=3)
        with patch.dict(os.environ,{'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}):
            term=PygameTerminal(800,520);term.enter()
            try:
                term._input_mode='world';term.set_time_controls(driver)
                rect=term.pg.Rect(640,55,146,380)
                term._draw_hud_actions(rect)
                controls=[(r,t) for r,t in term._pointer_targets if t.startswith('UI_TIME:')]
                self.assertEqual([t for _,t in controls],['UI_TIME:pause','UI_TIME:1','UI_TIME:2','UI_TIME:3'])
                self.assertTrue(all(rect.contains(r) for r,_ in controls))
                self.assertEqual((driver.paused,driver.speed),(True,3))
            finally:term.restore()

    def test_gpu_primary_hud_restores_bars_and_modal_help_preserves_navigation(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from worldseed.ui import gpu_hud
        from worldseed.ui.pygame_terminal import PygameTerminal
        from worldseed.ui.router import HUD_BUTTONS
        if not PygameTerminal.available():self.skipTest('pygame optional')
        with patch.dict(os.environ,{'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}):
            term=PygameTerminal(800,520);term.enter()
            try:
                term._input_mode='world'
                sim=SimpleNamespace(state=SimpleNamespace(player_name='Wanderer',player_hunting_stance='stalk'),
                    clock=SimpleNamespace(label=lambda:'Y1 Spring 1, 08:25'),
                    player_pos=WorldPos(12,24,0))
                rect=term.pg.Rect(640,55,146,380)
                gpu_hud.draw_hud(term,rect,sim,Vitals())
                self.assertIn(('Context actions','Right-click'), gpu_hud.keybinding_rows())
                self.assertIn(('Eat / review servings','E'), gpu_hud.keybinding_rows())
                self.assertEqual([token for _,token in term._pointer_targets[:len(HUD_BUTTONS)]],
                                 [token for _,token in HUD_BUTTONS])
                self.assertEqual([name.split()[0] for _,name,_ in term._hud_tooltips[:4]],
                                 ['Health','Stamina','Food','Water'])
                self.assertTrue(all(rect.contains(target) for target,_ in term._pointer_targets))
                self.assertIn('UI_JOURNAL', {key for _,key in term._pointer_targets})
                self.assertNotIn('?', {key for _,key in term._pointer_targets})
                self.assertTrue(gpu_hud.handle_hud_event(term,term.pg.event.Event(
                    term.pg.KEYDOWN,key=term.pg.K_SLASH,unicode='?')))
                gpu_hud.draw_help_popup(term)
                self.assertEqual(term._gpu_help_window.navigation.depth,2)
                self.assertTrue(gpu_hud.handle_hud_event(term,term.pg.event.Event(
                    term.pg.KEYDOWN,key=term.pg.K_ESCAPE,unicode='')))
                self.assertFalse(gpu_hud.help_popup_open(term))
                self.assertEqual(term._input_mode,'world')
                for key in 'wasd':self.assertEqual(classify_key(key).kind,'move')
            finally:
                gpu_hud.close_help_popup(term)
                term.restore()

    def test_wetness_hint_stays_clear_of_controls_and_does_not_advance_time(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from worldseed.ui import gpu_hud
        from worldseed.ui.pygame_terminal import PygameTerminal
        if not PygameTerminal.available():
            self.skipTest('pygame optional')
        with patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy'):
            term = PygameTerminal(1280, 720)
            term.enter()
            try:
                term._input_mode = 'world'
                sim = SimpleNamespace(state=SimpleNamespace(player_name='Scout'),
                                      clock=SimpleNamespace(label=lambda:'Spring 1, 08:25', minute=505),
                                      player_pos=WorldPos(9,9))
                term._snapshot = SimpleNamespace(weather=(('kind','snow'), ('wetness',61), ('temp_c',-3)))
                vitals = Vitals(body_temp=29, wetness=91)
                for height in (380, 640):
                    rect = term.pg.Rect(10, 10, 220, height)
                    term._pointer_targets.clear()
                    term._hud_tooltips.clear()
                    gpu_hud.draw_hud(term, rect, sim, vitals)
                    wet = [(box, title) for box, title, _ in term._hud_tooltips if title.startswith("Soaked")]
                    if height == 640:
                        self.assertEqual(len(wet), 1)
                        self.assertIn("91%", wet[0][1])
                        sky = [(box, detail) for box, title, detail in term._hud_tooltips
                               if title == "Snow -3°C"]
                        self.assertEqual(len(sky), 1)
                        self.assertIn("Ground 61% wet", sky[0][1])
                        self.assertTrue(rect.contains(sky[0][0]))
                        self.assertFalse(sky[0][0].colliderect(wet[0][0]))
                    for box, label in wet:
                        self.assertTrue(rect.contains(box))
                        self.assertLessEqual(term.small_font.size(label)[0], box.width)
                        self.assertFalse(any(box.colliderect(target) for target,_ in term._pointer_targets))
                    self.assertEqual((sim.clock.minute, vitals.body_temp, vitals.wetness), (505,29,91))
            finally:
                term.restore()

    def test_shared_indoor_outdoor_toolbar_tokens_and_narrow_geometry(self):
        import os
        from unittest.mock import patch
        from worldseed.ui.pygame_terminal import PygameTerminal
        from worldseed.ui.router import HUD_BUTTONS
        if not PygameTerminal.available():self.skipTest('pygame optional')
        with patch.dict(os.environ,{'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}):
            term=PygameTerminal(800,520);term.enter()
            try:
                term._input_mode='world'
                for width,height in ((300,420),(146,240),(90,140)):
                    term._pointer_targets=[];term._hud_tooltips=[]
                    rect=term.pg.Rect(400,70,width,height)
                    bar=term._draw_hud_actions(rect,'stalk')
                    self.assertTrue(rect.contains(bar))
                    self.assertEqual([token for _,token in term._pointer_targets[:len(HUD_BUTTONS)]],
                                     [token for _,token in HUD_BUTTONS])
                    self.assertTrue(all(rect.contains(target) for target,_ in term._pointer_targets))
                    self.assertEqual(term.screen.get_clip(),term.screen.get_rect())
            finally:term.restore()

    def test_shared_hud_stance_controls_are_pointer_only_and_bounded(self):
        import os
        from unittest.mock import patch
        from worldseed.ui.pygame_terminal import PygameTerminal
        if not PygameTerminal.available():self.skipTest('pygame optional')
        with patch.dict(os.environ,{'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}):
            term=PygameTerminal(800,520);term.enter()
            try:
                rect=term.pg.Rect(540,450,230,29)
                term._draw_stance_buttons(rect,'aggressive')
                controls=[(r,t) for r,t in term._pointer_targets if t.startswith('UI_STANCE:')]
                self.assertEqual([t for r,t in controls],['UI_STANCE:normal','UI_STANCE:stalk','UI_STANCE:aggressive'])
                self.assertTrue(all(rect.contains(r) for r,t in controls))
                for r,t in controls:self.assertEqual(classify_key(t).kind,'stance')
                hints=' '.join(detail for _,_,detail in term._hud_tooltips)
                self.assertIn('enables theft',hints)
                self.assertNotIn('casing',hints.lower())
            finally:term.restore()

    def test_storage_uses_world_stance_targets_and_keeps_the_selected_stack(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from worldseed.ui.gpu_hud import draw_actions
        from worldseed.ui.live_panels import LivePanels
        from worldseed.ui.pygame_terminal import PygameTerminal
        from worldseed.ui.session import RouteState
        from worldseed.ui.widgets import select_menu

        if not PygameTerminal.available():
            self.skipTest('pygame optional')
        with patch.dict(os.environ, {'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}):
            term=PygameTerminal(1600,900)
            term.enter()
            self.addCleanup(term.restore)
            pg=term.pg
            term._live_panels=LivePanels(term, None, None, SimpleNamespace(_pause_depth=0, effective_paused=True))
            term._input_mode='world'
            sidebar=pg.Rect(1300,420,290,470)
            draw_actions(term,sidebar,'normal')
            controls=[(r,t) for r,t in term._pointer_targets if t.startswith('UI_STANCE:')]
            strip=controls[0][0].union(controls[-1][0])
            pixels=pg.image.tobytes(term.screen.subsurface(strip),'RGB')
            state=RouteState('storage','Storage',selected=1)
            rows=[('pack|core:wood','Wood'),('container|core:stone','Stone')]
            data={'container':{'name':'Pantry'}, 'private':True, 'stance':'normal'}

            def click(point):
                pg.event.clear()
                pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN,pos=point,button=1))
                pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode=''))
                return select_menu(term,'Storage',rows,presentation='container_inventory',
                                   presentation_data=data,state=state)

            self.assertEqual(click(controls[1][0].center),'UI_STANCE:stalk')
            self.assertEqual(state.selected,1)
            self.assertEqual(controls,[(r,t) for r,t in term._pointer_targets if t.startswith('UI_STANCE:')])
            self.assertEqual(pixels,pg.image.tobytes(term.screen.subsurface(strip),'RGB'))
            # A covered sidebar cannot receive a click through the window.
            term._floating_panel_state('container_inventory').update(x=510,y=210)
            data['stance']='stalk'
            term.present_feature_menu('container_inventory','Storage',[],0,data=data)
            self.assertIsNone(term._hit_token(controls[1][0].center))
            toggle=next(r for r,t in term._pointer_targets if t=='UI_STANCE:normal')
            self.assertTrue(term._live_bounds.contains(toggle))
            self.assertEqual(click(toggle.center),'UI_STANCE:normal')

    def test_interior_direction_tokens_preserve_wasd_movement_contract(self):
        from worldseed.ui.router import classify_key
        for key in ('w','a','s','d'):
            self.assertEqual(classify_key(key).kind,'move')
        # Cabin entry is offered by the same primary navigation as every other
        # player verb; adding a portal must not claim another global key table.
        self.assertEqual(classify_key('\r').kind,'actions')
        self.assertEqual(classify_key('\t').kind,'console')
    def test_aggressive_pointer_intent_preserves_movement_keys(self):
        intent = classify_key('UI_STANCE:aggressive')
        self.assertEqual(intent.kind, 'stance')
        self.assertEqual(intent.value, 'aggressive')
        for key in 'wasd':
            self.assertEqual(classify_key(key).kind, 'move')


def visible_len(s):
    return len(ANSI_RE.sub('', s))


class UIRC2Tests(unittest.TestCase):
    def test_multiline_notice_cannot_expand_the_terminal_footer(self):
        frame = Renderer(self.reg).render(self.world,self.entities,self.sim,self.pid,60,18,
                                          message="Dravik\n‘tekov’\r\n\nLearned river")
        self.assertIn("Dravik ‘tekov’ Learned river", frame)
        self.assertLessEqual(len(frame.splitlines()), 18)
        self.assertTrue(all(visible_len(line) <= 60 for line in frame.splitlines()))

    def test_regional_grid_fits_viewport_and_centers_current_block(self):
        for width, height in ((1, 1), (80, 30), (450, 380), (950, 665), (2100, 1200)):
            cols, rows, cell, ix, iy = regional_grid(width, height)
            self.assertEqual(cols % 2, 1)
            self.assertEqual(rows % 2, 1)
            self.assertGreaterEqual(ix, 0)
            self.assertGreaterEqual(iy, 0)
            self.assertLessEqual(ix + cols * cell, width)
            self.assertLessEqual(iy + rows * cell, height)

    def setUp(self):
        self.reg = ContentRegistry.load(DATA_DIR)
        self.td = tempfile.TemporaryDirectory()
        self.seed = b'ui-rc2'
        self.db = WorldDatabase.create(Path(self.td.name)/'ui.db','ui',self.seed.hex())
        self.world = World(WorldGenerator(self.seed,self.reg),self.reg,self.db)
        self.entities = EntityStore(); self.pid = self.entities.spawn(preferred_id=1)
        self.entities.add(self.pid,Position(WorldPos(0,0,0)))
        self.entities.add(self.pid,Inventory({'core:copper_coin':30,'core:wood':4}))
        self.entities.add(self.pid,Vitals())
        self.sim = Simulation(self.world,self.entities,self.reg,0,LivingWorldState(),self.seed)
        self.sim._discover(WorldPos(0,0,0))

    def tearDown(self):
        self.db.close(); self.td.cleanup()

    def test_crafting_timer_routes_hud_clicks_once_after_settling_work(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from worldseed.sim.commands import CraftCommand
        from worldseed import app
        from worldseed.ui.live_panels import LivePanels, ReturnToWorld
        from worldseed.ui.pygame_terminal import PygameTerminal

        if not PygameTerminal.available():
            self.skipTest("pygame-ce required")
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            term = PygameTerminal(960, 720)
            term.enter()
            self.addCleanup(term.restore)
            pg = term.pg
            from worldseed.sim.realtime import RealtimeSimulationDriver
            driver = RealtimeSimulationDriver(self.sim, seconds_per_game_minute=.01)
            term._time_driver = driver
            live = term._live_panels = LivePanels(term, self.fail, None, driver)

            ctx = SimpleNamespace(sim=self.sim, world=self.world, registry=self.reg,
                                  entities=self.entities, player_id=self.pid)
            def redraw():
                app._present_game_frame(term, ctx, None)

            redraw()
            self.assertTrue({'i', 'UI_JOURNAL', 'm', 'UI_ATTRIBUTES'} <= {k for _, k in live.menu_buttons})
            for rect, token in live.menu_buttons:
                with self.subTest(token=token):
                    term._input_mode = 'ui'
                    pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=rect.center))
                    charged = []
                    term.present_timed_action(CraftCommand(1, 'core:clay_pot'), 78, charged.append, redraw)
                    self.assertLess(sum(charged), 78)
                    with self.assertRaises(ReturnToWorld):
                        term.read_key()
                    redraw()
                    key = term.read_key()
                    self.assertEqual(key, token)
                    self.assertIsNone(term._craft_menu_request)
                    if key in ('i', 'UI_JOURNAL'):
                        with patch.object(term, 'read_key', side_effect=['ESC'] * 4) as read:
                            app._handle_menu(ctx, term, classify_key(key).value)
                            self.assertTrue(read.called)

    def test_environment_look_is_observational_and_does_not_plan(self):
        from unittest.mock import patch
        from worldseed.ui.screens import look_screen
        before = self.sim.state.to_dict()
        minute, turn = self.sim.clock.minute, self.sim.turn
        with patch.object(self.sim, 'player_skill', return_value=6), \
             patch.object(self.world.generator.hydrology, 'generate', side_effect=AssertionError('inspection planned')):
            text = look_screen(self.sim, 80)
        self.assertIn('Ground signs:', text)
        self.assertEqual(before, self.sim.state.to_dict())
        self.assertEqual((minute, turn), (self.sim.clock.minute, self.sim.turn))
        for line in text.splitlines():
            self.assertLessEqual(visible_len(line), 80)

    def test_camera_grid_keeps_player_centered_at_every_zoom(self):
        from worldseed.ui.layout import centered_tile_grid
        for width, height in ((410, 300), (830, 600), (1221, 779)):
            for size in range(16, 57, 4):
                cols, rows, x, y = centered_tile_grid(width, height, size)
                self.assertEqual(cols % 2, 1)
                self.assertEqual(rows % 2, 1)
                self.assertLessEqual(abs(x + (cols // 2 + .5) * size - width / 2), .5)
                self.assertLessEqual(abs(y + (rows // 2 + .5) * size - height / 2), .5)
                self.assertLessEqual(x + cols * size, width)
                self.assertLessEqual(y + rows * size, height)

    def test_d_is_always_movement_intent(self):
        self.assertEqual(classify_key('d').kind,'move')
        self.assertEqual(classify_key('d').value,(1,0))
        self.assertEqual(classify_key('q').kind,'none')
        self.assertEqual(classify_key('Q').kind,'none')
        self.assertEqual(classify_key('QUIT').kind,'quit')
        self.assertNotIn('d',DIRECT_MENUS)

    def test_hud_stance_tokens_use_existing_simulation_intent(self):
        for stance in ('normal','stalk','aggressive'):
            intent=classify_key('UI_STANCE:'+stance)
            self.assertEqual((intent.kind,intent.value),('stance',stance))
        self.assertEqual(classify_key('UI_STANCE:crouch').kind,'none')
        self.assertEqual(classify_key('UI_STANCE:fly').kind,'none')

    def test_combat_action_hub_exposes_active_defense_without_new_global_keys(self):
        keys={key for key,_ in ACTION_COMBAT}
        for expected in ("dodge","parry","guard","brace","bash","disengage","arena"):
            self.assertIn(expected,keys)
        # These are Action Hub verbs, not global movement/router bindings.
        for key in ("dodge","parry","guard","brace","bash","disengage"):
            self.assertNotIn(key,DIRECT_MENUS)

    def test_primary_navigation_is_small_and_hierarchical(self):
        from worldseed.ui.navigation import ACTION_INTERACT, ACTION_WORLD
        self.assertIn("harbor", dict(ACTION_WORLD))
        self.assertNotIn("harbor", DIRECT_MENUS)
        self.assertIn("quests", dict(ACTION_INTERACT))
        self.assertNotIn("quests", DIRECT_MENUS)
        self.assertLessEqual(len(WORLD_CONSOLE_ROOT),9)
        labels=' '.join(label.lower() for _,label in WORLD_CONSOLE_ROOT)
        self.assertIn('local',labels)
        self.assertIn('society',labels)
        self.assertEqual([key for key,_ in WORLD_CONSOLE_ROOT], ['local','society'])

    def test_layout_never_claims_more_than_terminal(self):
        for width,height in [(59,17),(60,18),(80,24),(100,30),(124,32),(160,45)]:
            layout=compute_layout(width,height,'dense')
            self.assertLessEqual(layout.width,width)
            self.assertLessEqual(layout.height,height)
            self.assertLessEqual(layout.map_width,max(1,width))
            self.assertLessEqual(layout.map_height,max(1,height))

    def test_combat_pause_indicator_is_observational_and_fits_narrow_hud(self):
        from unittest.mock import patch
        renderer=Renderer(self.reg,use_color=False)
        before=self.sim.state.to_dict()
        with patch.object(self.sim,'combat_active',return_value=True):
            for width,height in ((60,18),(80,24),(100,30),(124,32)):
                frame=renderer.render(self.world,self.entities,self.sim,self.pid,width,height)
                self.assertIn('COMBAT PAUSED',frame)
                self.assertLessEqual(len(frame.splitlines()),height)
                self.assertTrue(all(visible_len(line)<=width for line in frame.splitlines()))
        self.assertEqual(before,self.sim.state.to_dict())

    def test_renderer_never_relies_on_terminal_wrapping(self):
        r=Renderer(self.reg,use_color=True)
        vitals=self.entities.get(self.pid,Vitals)
        vitals.hunger, vitals.thirst = 63, 22
        before=self.sim.state.to_dict()
        for width,height in [(60,18),(80,24),(100,30),(124,32),(160,45)]:
            frame=r.render(self.world,self.entities,self.sim,self.pid,width,height)
            self.assertIn('Food 37  Water 78',frame)
            lines=frame.splitlines()
            self.assertLessEqual(len(lines),height,(width,height,len(lines)))
            for line in lines:
                self.assertLessEqual(visible_len(line),width,(width,height,visible_len(line),line))
        self.assertEqual(before,self.sim.state.to_dict())

    def test_panel_respects_requested_width(self):
        for width in (32,44,60,80):
            text=panel('TEST',['A very long line '+('word '*50)],width,'Esc back')
            for line in text.splitlines():
                self.assertLessEqual(visible_len(line),width)

    def test_arrow_enter_menu_navigation(self):
        class FakeTerm:
            def __init__(self,keys): self.keys=list(keys); self.frames=[]
            def size(self): return (80,24)
            def present(self,text): self.frames.append(text)
            def read_key(self): return self.keys.pop(0)
        term=FakeTerm(['DOWN','\r'])
        choice=select_menu(term,'TEST',[('a','Alpha'),('b','Beta'),('c','Gamma')])
        self.assertEqual(choice,'b')
        self.assertTrue(any('> 2. Beta' in frame for frame in term.frames))

    def test_numeric_menu_choice_is_optional_shortcut(self):
        class FakeTerm:
            def __init__(self): self.frames=[]
            def size(self): return (80,24)
            def present(self,text): self.frames.append(text)
            def read_key(self): return '3'
        self.assertEqual(select_menu(FakeTerm(),'TEST',[('a','Alpha'),('b','Beta'),('c','Gamma')]),'c')

    def test_help_teaches_primary_model(self):
        text=help_screen(screen_width(80,100))
        self.assertIn('Enter',text)
        self.assertIn('Ctrl',text)
        self.assertIn('Right-click',text)
        self.assertIn('MOVE',text)
        self.assertIn('Nothing requires a quest',text)


if __name__ == '__main__':
    unittest.main()

class UIRC3NavigationTests(unittest.TestCase):
    def setUp(self):
        self.reg = ContentRegistry.load(DATA_DIR)
        self.td = tempfile.TemporaryDirectory()
        self.seed = b'ui-rc3'
        self.db = WorldDatabase.create(Path(self.td.name)/'ui.db','ui',self.seed.hex())
        self.world = World(WorldGenerator(self.seed,self.reg),self.reg,self.db)
        self.entities = EntityStore(); self.pid = self.entities.spawn(preferred_id=1)
        self.entities.add(self.pid,Position(WorldPos(0,0,0)))
        self.entities.add(self.pid,Inventory({'core:copper_coin':30,'core:wood':4}))
        self.entities.add(self.pid,Vitals())
        self.sim = Simulation(self.world,self.entities,self.reg,0,LivingWorldState(),self.seed)
        self.sim._discover(WorldPos(0,0,0))

    def tearDown(self):
        self.db.close(); self.td.cleanup()
    def test_navigation_stack_pop_and_retained_state(self):
        from worldseed.ui.session import NavigationStack, RouteState
        nav=NavigationStack(RouteState('root','Root',selected=2,scroll=3))
        nav.push(RouteState('child','Child',selected=4,scroll=8))
        nav.push(RouteState('detail','Detail',selected=0,scroll=12))
        self.assertEqual(nav.depth,3)
        self.assertTrue(nav.back())
        self.assertEqual(nav.current.route_id,'child')
        self.assertEqual(nav.current.selected,4)
        self.assertEqual(nav.current.scroll,8)
        self.assertTrue(nav.back())
        self.assertEqual(nav.current.route_id,'root')
        self.assertEqual(nav.current.selected,2)
        self.assertEqual(nav.current.scroll,3)
        self.assertFalse(nav.back())

    def test_menu_state_restores_selected_row_after_child(self):
        from worldseed.ui.session import RouteState
        class FakeTerm:
            def __init__(self,keys): self.keys=list(keys); self.frames=[]
            def size(self): return (80,24)
            def present(self,text): self.frames.append(text)
            def read_key(self): return self.keys.pop(0)
        state=RouteState('menu','Menu')
        term=FakeTerm(['DOWN','DOWN','\r'])
        choice=select_menu(term,'TEST',[('a','Alpha'),('b','Beta'),('c','Gamma')],state=state)
        self.assertEqual(choice,'c'); self.assertEqual(state.selected,2)
        term2=FakeTerm(['ESC'])
        self.assertIsNone(select_menu(term2,'TEST',[('a','Alpha'),('b','Beta'),('c','Gamma')],state=state))
        self.assertIn('> 3. Gamma',term2.frames[0])

    def test_world_console_esc_pops_one_layer(self):
        from worldseed.app import GameContext, _world_console
        class FakeTerm:
            def __init__(self,keys): self.keys=list(keys); self.frames=[]
            def size(self): return (100,30)
            def present(self,text): self.frames.append(text)
            def read_key(self):
                if not self.keys: raise AssertionError('UI requested extra input')
                return self.keys.pop(0)
        # Local > Room. Esc leaves the report, then Local,
        # ESC dismisses World Console back to gameplay.
        term=FakeTerm(['1','3','ESC','ESC','ESC'])
        ctx=GameContext(self.db,self.reg,self.world,self.entities,self.sim,self.pid)
        _world_console(ctx,term)
        joined='\n---FRAME---\n'.join(term.frames)
        self.assertGreaterEqual(joined.lower().count('world console'),2)
        self.assertIn('ROOM ANALYSIS',joined)
        # Parent menu should be rendered again after closing the room report.
        self.assertGreaterEqual(joined.upper().count('INTERACTIVE LOOK CURSOR'),2)


def _fake_term(keys, size=(100,30)):
    class FakeTerm:
        def __init__(self): self.keys=list(keys); self.frames=[]
        def size(self): return size
        def present(self,text): self.frames.append(text)
        def read_key(self):
            if not self.keys: raise AssertionError('UI requested extra input')
            return self.keys.pop(0)
    return FakeTerm()


class MiningActionTests(unittest.TestCase):
    def test_work_menu_keeps_mine_commands_local_and_escape_observational(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from worldseed.app import _action_palette
        from worldseed.sim.commands import SurveyMineCommand, BailShaftCommand
        from worldseed.ui.navigation import ACTION_WORK
        ctx = SimpleNamespace(sim=SimpleNamespace(execute=Mock(), log=[]), player_id=1)
        _action_palette(ctx, _fake_term(['3', 'ESC', 'ESC'], size=(56, 15)))
        ctx.sim.execute.assert_not_called()
        for action, command in [('survey_mine', SurveyMineCommand), ('bail_shaft', BailShaftCommand)]:
            index = [key for key, _ in ACTION_WORK].index(action)
            _action_palette(ctx, _fake_term(['3'] + ['DOWN'] * index + ['\r']))
            ctx.sim.execute.assert_called_once_with(command(1))
            ctx.sim.execute.reset_mock()


class UIRC3FlowTests(unittest.TestCase):
    def setUp(self):
        self.reg = ContentRegistry.load(DATA_DIR)
        self.td = tempfile.TemporaryDirectory(); self.seed=b'ui-flow'
        self.db = WorldDatabase.create(Path(self.td.name)/'ui.db','ui',self.seed.hex())
        self.world = World(WorldGenerator(self.seed,self.reg),self.reg,self.db)
        self.entities=EntityStore();self.pid=self.entities.spawn(preferred_id=1)
        self.entities.add(self.pid,Position(WorldPos(0,0,0)))
        self.entities.add(self.pid,Inventory({'core:copper_coin':30,'core:wood':4}))
        self.entities.add(self.pid,Vitals())
        self.sim=Simulation(self.world,self.entities,self.reg,0,LivingWorldState(),self.seed);self.sim._discover(WorldPos(0,0,0))
        from worldseed.app import GameContext
        self.ctx=GameContext(self.db,self.reg,self.world,self.entities,self.sim,self.pid)
    def tearDown(self): self.db.close();self.td.cleanup()

    def test_action_palette_escape_returns_one_level(self):
        from worldseed.app import _action_palette
        # Work -> Craft -> Esc to Work -> Esc to Actions -> Esc gameplay.
        term=_fake_term(['3','1','ESC','ESC','ESC'])
        _action_palette(self.ctx,term)
        joined='\n'.join(term.frames).lower()
        self.assertGreaterEqual(joined.count('work'),2)
        self.assertGreaterEqual(joined.count('actions'),2)
        self.assertIn('crafting mode',joined)

    def test_inventory_detail_escape_restores_item_then_list_then_root(self):
        from worldseed.app import _inventory_menu
        # Browse -> first item -> Inspect -> Esc detail -> Esc item actions ->
        # Esc carried list -> Esc inventory root.
        term=_fake_term(['2','1','1','ESC','ESC','ESC','ESC'])
        _inventory_menu(self.ctx,term)
        joined='\n'.join(term.frames).lower()
        self.assertIn('copper coin',joined)
        self.assertGreaterEqual(joined.count('carried items'),2)
        self.assertGreaterEqual(joined.count('inventory'),2)

class UIRC4InputTests(unittest.TestCase):
    def test_order_review_requires_deliberate_confirmation(self):
        term=_fake_term(['1','RIGHT',' ','ESC'],size=(40,12))
        self.assertIsNone(select_menu(term,'Review',[('make','Craft')],presentation='order_review'))
        self.assertEqual(term.keys,[])

    def test_workbench_keys_inspect_without_staging_and_keep_movement_reserved(self):
        from worldseed.ui.session import RouteState
        state=RouteState('discovery', 'Discovery')
        rows=[('stone', 'Stone'), ('brush', 'Brush')]
        cases=[(['UI_CONTEXT:1','u'],'UI_ACTION:uses'), (['v'],'UI_ACTION:view_recipe'),
               (['UI_HOVER:0','c'],'UI_ACTION:mix'), (['1'],'UI_ACTION:remove_slot:0'),
               (['\t'],'UI_ACTION:tab:salvaging'), (['\r'],'brush'),
               (['+'],'brush'), (['6','7','8','9','x'],'UI_ACTION:clear')]
        cases.extend(([key], 'UI_WORLD_MOVE:'+key) for key in 'wasd')
        for keys,expected in cases:
            term=_fake_term(keys)
            self.assertEqual(select_menu(term, 'Discovery', rows, state=state,
                                         presentation='discovery_pot'),expected)
            self.assertEqual(state.selected,1)

    def test_retained_inventory_hover_and_scroll_preserve_action_target(self):
        from worldseed.ui.session import RouteState
        class FakeTerm:
            def __init__(self):
                self.keys=iter(['UI_HOVER:0','UI_SCROLL:2','UI_HOVER:1','UI_ACTION:drop'])
                self.frames=[]
            def size(self):return (80,24)
            def menu_page_size(self,presentation):return 2
            def present_feature_menu(self,presentation,title,rows,selected,**kwargs):
                self.frames.append((selected,kwargs['page_start'],kwargs['data']['selected_key'],kwargs['data']['action_amount']))
            def read_key(self):return next(self.keys)
        term=FakeTerm()
        state=RouteState('inventory','Inventory',selected=1)
        rows=[('core:stone','Stone'),('core:wood','Wood'),('core:bark','Bark'),('core:flint','Flint')]
        choice=select_menu(term,'Inventory',rows,state=state,presentation='inventory_unified',
                           presentation_data={'action_amount':3})
        self.assertEqual(choice,'UI_ACTION:drop')
        self.assertEqual((state.selected,state.scroll),(1,2))
        self.assertEqual(term.frames[-1],(-1,2,'core:wood',3))
        self.assertTrue(all(key=='core:wood' and amount==3 for _,_,key,amount in term.frames))

    def test_large_crafting_catalogue_pages_wrapped_rows_within_narrow_terminal(self):
        term=_fake_term(['END','\r'],size=(42,16))
        rows=[(str(index),f'Workshop technique {index}: recover, shape and finish assorted components') for index in range(240)]
        self.assertEqual(select_menu(term,'CRAFTING // RECIPES',rows,subtitle='Learned techniques grouped by profession.'),'239')
        for frame in term.frames:
            self.assertLessEqual(len(frame.splitlines()),16,frame)
            self.assertTrue(all(visible_len(line)<=42 for line in frame.splitlines()),frame)
        self.assertIn('239',term.frames[-1])

    def test_windows_escape_character_normalizes_to_esc(self):
        from worldseed.ui.terminal import normalize_raw_key
        self.assertEqual(normalize_raw_key('\x1b'), 'ESC')
        self.assertEqual(normalize_raw_key('ESC'), 'ESC')

    def test_literal_windows_escape_exits_menu(self):
        class FakeTerm:
            def __init__(self): self.frames=[]
            def size(self): return (80,24)
            def present(self,text): self.frames.append(text)
            def read_key(self): return '\x1b'
        self.assertIsNone(select_menu(FakeTerm(),'TEST',[('a','Alpha'),('b','Beta')]))

    def test_wasd_is_ignored_and_arrows_navigate(self):
        class FakeTerm:
            def __init__(self,keys): self.keys=list(keys); self.frames=[]
            def size(self): return (80,24)
            def present(self,text): self.frames.append(text)
            def read_key(self): return self.keys.pop(0)
        self.assertEqual(select_menu(FakeTerm(['w','a','s','d','DOWN','\r']),'TEST',[('a','Alpha'),('b','Beta'),('c','Gamma')]),'b')
        self.assertEqual(select_menu(FakeTerm(['UP','\r']),'TEST',[('a','Alpha'),('b','Beta'),('c','Gamma')]),'c')

    def test_escape_backs_out_of_menu(self):
        class FakeTerm:
            def size(self): return (80,24)
            def present(self,text): pass
            def read_key(self): return 'ESC'
        self.assertIsNone(select_menu(FakeTerm(),'TEST',[('a','Alpha'),('b','Beta')]))

    def test_mouse_menu_footer_is_discoverable(self):
        class FakeTerm:
            def __init__(self): self.frames=[]
            def size(self): return (80,24)
            def present(self,text): self.frames.append(text)
            def read_key(self): return '\x1b'
        term=FakeTerm();select_menu(term,'TEST',[('a','Alpha')])
        frame=term.frames[-1]
        self.assertIn('Click',frame)
        self.assertIn('Enter',frame)
        self.assertIn('Esc',frame)

class UIRC4RealFlowTests(UIRC3FlowTests):
    def test_world_console_accepts_literal_windows_escape(self):
        from worldseed.app import _world_console
        # Local > Room, then literal Windows Escape backs out one level at a time.
        term=_fake_term(['1','3','\x1b','\x1b','\x1b'])
        _world_console(self.ctx,term)
        joined='\n'.join(term.frames).lower()
        self.assertIn('room analysis',joined)
        self.assertGreaterEqual(joined.count('world console'),2)

    def test_action_hub_can_be_driven_with_pointer_tokens(self):
        from worldseed.app import _action_palette
        # Click Work then Craft; Back returns through each route.
        term=_fake_term(['UI_SELECT:2','UI_SELECT:0','ESC','ESC','ESC'])
        _action_palette(self.ctx,term)
        joined='\n'.join(term.frames).lower()
        self.assertIn('crafting mode',joined)
        self.assertGreaterEqual(joined.count('actions'),2)


class GPUPrimaryNavigationTests(unittest.TestCase):
    def test_personal_actions_stay_in_the_action_hub(self):
        from worldseed.app import _personal_choices, ACTION_ROOT
        self.assertEqual([key for key,_ in ACTION_ROOT],
                         ['interact','survival','work','combat','world','wait'])
        self.assertEqual([key for key,_ in _personal_choices()],['self:interact'])


    """GPU candidate retains the same global key and hierarchy contracts."""

    def test_gpu_main_backend_uses_existing_main_ui_and_explicit_launcher_route(self):
        import os
        import sys
        from unittest.mock import patch
        from worldseed import app
        from worldseed.ui.gpu_terminal import GpuTerminal
        from worldseed.ui.pygame_terminal import PygameTerminal
        self.assertTrue(issubclass(GpuTerminal, PygameTerminal))
        for name in ('present_feature_menu', 'present_timed_action', 'pause_realtime',
                     'set_free_movement_callback', 'set_realtime_callback'):
            self.assertIs(getattr(GpuTerminal, name), getattr(PygameTerminal, name))
        for arguments, setting in ((['worldseed', '--gpu'], ''), (['worldseed'], 'gpu')):
            with self.subTest(arguments=arguments, setting=setting), \
                 patch.object(sys, 'argv', arguments), \
                 patch.dict(os.environ, {'WORLDSEED_UI': setting}), \
                 patch('worldseed.ui.gpu_terminal.GpuTerminal') as factory:
                factory.available.return_value = True
                self.assertIs(app._make_display_backend(), factory.return_value)
                factory.assert_called_once_with()
        with patch.object(sys, 'argv', ['worldseed', '--window']), \
             patch.dict(os.environ, {'WORLDSEED_UI': ''}), \
             patch('worldseed.ui.pygame_terminal.PygameTerminal') as legacy:
            legacy.available.return_value = True
            self.assertIs(app._make_display_backend(), legacy.return_value)
            legacy.assert_called_once_with()

    def test_gpu_enter_tab_escape_and_modal_wasd_use_shared_routing(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from worldseed.ui.gpu_gameplay_session import GpuGameplaySession
        from worldseed.ui.session import NavigationStack
        controller = Mock()
        session = GpuGameplaySession(SimpleNamespace(),SimpleNamespace(),
                                     now=0.,input_controller=controller)
        for key in 'wasd':
            session.press(key,None,now=0.)
            controller.press.assert_called_with(key,repeat=False,now=0.)
        controller.reset_mock()
        session.press('\r',None,now=1.)
        self.assertTrue(session.modal)
        self.assertIsInstance(session.nav,NavigationStack)
        self.assertEqual(session.nav.current.route_id,'actions')
        controller.set_focus.assert_called_with(False,now=1.)
        before = session.nav.snapshot()
        for key in 'wasd': session.press(key,None,now=1.)
        self.assertEqual(session.nav.snapshot(),before)
        controller.press.assert_not_called()
        session.press('ESC',None,now=2.)
        self.assertFalse(session.modal)
        controller.set_focus.assert_called_with(True,now=2.)
        session.press('\t',None,now=3.)
        self.assertTrue(session.modal)
        self.assertEqual(session.nav.current.route_id,'console')
        self.assertEqual({row.key for row in session.rows(None)},
                         {'local'})
        session.activate('local',None,now=3.)
        session.activate('inspect',None,now=3.)
        self.assertEqual(session.nav.depth,3)
        session.press('ESC',None,now=4.)
        self.assertEqual(session.nav.current.route_id,'local')
        session.press('ESC',None,now=4.)
        self.assertEqual(session.nav.current.route_id,'console')
        session.press('ESC',None,now=4.)
        self.assertFalse(session.modal)


class HandBarTests(unittest.TestCase):
    def test_tongs_change_in_both_hands_as_the_work_cools(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from worldseed.ui.field_controls import _held_metal
        from worldseed.systems.smith_shop import TONGS
        work={"stage":"crucible","last":0,"heat":[100]*16,"material":"core:iron"}
        sim=SimpleNamespace(state=SimpleNamespace(smith_work=work),clock=SimpleNamespace(minute=0))
        owner=Mock()
        owner._load_sprite.return_value=None
        box=SimpleNamespace(w=40,h=40)
        for stage,minute,icon in (("crucible",0,"crucible"),("carry",1,"hot"),("carry",50,"cold")):
            work["stage"]=stage
            sim.clock.minute=minute
            self.assertIn("iron",_held_metal(owner,sim,TONGS,box))
            self.assertEqual(owner._load_sprite.call_args[0][0].name,f"smith_tongs_{icon}.png")
        work["stage"]="anvil"
        self.assertFalse(_held_metal(owner,sim,TONGS,box))

    def test_hands_follow_shortcuts_without_clipping(self):
        from worldseed.ui.layout import gear_layout
        for width,height in ((640,480),(1280,720),(1920,1080)):
            for vertical in (True,False):
                boxes,limit,_ = gear_layout(width,height,vertical,1)
                self.assertEqual(len(set(boxes)),10)
                for x,y,w,h in boxes:
                    self.assertGreaterEqual(min(x,y),0)
                    self.assertLessEqual(x+w,width)
                    self.assertLessEqual(y+h,min(height,limit))

    def test_pack_escape_and_ghost_leave_state_unchanged(self):
        from types import SimpleNamespace
        from tests import test_blood_cargo
        from worldseed.systems.cargo_state import Cargo, ground
        from worldseed.ui.cargo_menu import open_cargo, placement
        from worldseed.ui.session import NavigationStack, RouteState
        case = test_blood_cargo.HandTests()
        self.addCleanup(case.doCleanups)
        sim = case.make()
        s = sim.state
        ctx = SimpleNamespace(sim=sim,player_id=sim.player_id)
        load = Cargo("cargo:1","crate",ground(sim.player_pos))
        s.cargo[load.uid] = load
        nav = NavigationStack(RouteState("actions","Actions",selected=3))
        before = s.to_dict()
        term = _fake_term(["DOWN","\r","ESC","ESC"],(70,20))
        self.assertIsNone(open_cargo(ctx,term,nav))
        self.assertFalse(term.keys)
        self.assertEqual(nav.depth,1)
        self.assertEqual(nav.current.selected,3)
        self.assertEqual(s.to_dict(),before)
        load.holder = "player"
        before = s.to_dict()
        term.begin_homestead_placement = lambda style: setattr(term,"_homestead_placement",{"style_id":style})
        self.assertIn("Click",placement(ctx,term))
        self.assertEqual(term._homestead_placement["cargo_uid"],load.uid)
        self.assertEqual(s.to_dict(),before)

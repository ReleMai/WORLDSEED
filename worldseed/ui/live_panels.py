"""Retain the playable world under nested windows without running a second game loop."""
from __future__ import annotations


class ReturnToWorld(Exception):
    """Unwind the route stack so the existing world dispatcher can handle a click."""


class LivePanels:
    def __init__(self, term, draw, step, clock, *, redraw=None, dispatch=None):
        self.term = term
        self.draw = draw
        self.redraw = redraw
        self.dispatch = dispatch
        self.field_buttons = ()
        self.time_clicks = 0
        self._in_quick = False
        self.step = step
        self.clock = clock
        self.refreshing = False
        self._base = None
        self.event = None
        self.menu_buttons = ()
        self.gear_buttons = ()
        self.gear_handle = None
        self._shade = None
        self.active_menu = None
        self.allow_gear = False

    def world_frame(self):
        self._base = None
        self.term._live_bounds = None

    @property
    def backdrop(self):
        # Copy once on opening, never retain a stack of full-screen overlays.
        if self._base is None:
            self._base = self.term.screen.copy()
        return self._base

    def restore(self):
        source = self.backdrop
        # GPU viewport pixels are transparent. Alpha blending alone would
        # leave the previous window painted into the surrounding landscape.
        self.term.screen.fill((0, 0, 0, 0))
        self.term.screen.blit(source, (0, 0))
        if self.menu_buttons and getattr(self.term,'_current_presentation','') != 'world_context':
            # Keep the exposed field controls bright. GPU pixels under the shade
            # remain translucent, while the software backend blends over terrain.
            pg, screen = self.term.pg, self.term.screen
            if self._shade is None or self._shade.get_size() != screen.get_size():
                self._shade = pg.Surface(screen.get_size(),pg.SRCALPHA)
                self._shade.fill((6,16,11,168))
            screen.blit(self._shade,(0,0))
            for r in getattr(self.term, '_field_regions', ()):
                screen.fill((0,0,0,0),r)
                screen.blit(source,r.topleft,r)

    def panel_height(self):
        """Leave the actual menu buttons exposed, including on smaller windows."""
        height = self.term.screen.get_height()
        return min((r.top for r, _ in self.menu_buttons), default=height)

    def window_area(self, min_w, min_h):
        """Leave gear accessible around a window when its controls still fit."""
        area = self.term.screen.get_rect()
        area.h = self.panel_height()
        if not self.menu_buttons:
            return area
        regions = getattr(self.term,'_field_regions', ())
        if len(regions) >= 5:
            area.h = min(area.h, *(r.top for r in regions[2:5]))
        if self.gear_handle:
            handle = self.gear_handle
            if handle.left > area.w*3//4 and handle.left >= min_w+24:
                area.w = handle.left-4
            elif handle.top > area.h*2//3:
                top = self.gear_buttons[0][0].top if self.gear_buttons else handle.top
                if top >= min_h+16:
                    area.h = min(area.h,top-4)
        if regions and area.h >= regions[0].bottom+min_h+16:
            area.height -= regions[0].bottom
            area.y = regions[0].bottom
        return area

    def field_key(self, event):
        from .router import QUICK_KEYS
        for box, key in reversed(self.field_buttons):
            if box.collidepoint(event.pos):
                if event.button == 1:
                    return key
                if event.button == 3 and key in QUICK_KEYS:
                    return 'UI_BIND:' + key
                if event.button == 3 and key.startswith('UI_HAND:'):
                    return 'UI_HAND_PLACE'
                break

    def activate(self, key):
        """Use the same HUD actions while a panel owns the main input loop."""
        from .router import QUICK_KEYS
        if key.startswith('RAIL:'):
            from .portrait_rail import click
            click(self.term, key[5:])
        elif key.startswith('FOOTER_TAB:'):
            self.term._world_activity_tab = key.partition(':')[2]
        elif key == 'UI_LOG_SLIDE':
            self.term._log_visible = not getattr(self.term, '_log_visible', True)
            self.term._log_slide = None
        elif key == 'UI_GEAR_TOGGLE':
            from .field_controls import toggle_gear
            toggle_gear(self.term)
        else:
            if key.startswith('UI_TIME:'):
                self.time_clicks += 1
            if key in QUICK_KEYS:
                self._in_quick = True
                try:
                    self.dispatch(key)
                finally:
                    self._in_quick = False
            else:
                self.dispatch(key)
            return self.refresh()
        return self.refresh(draw=self.redraw)

    def outside(self, event):
        from .router import classify_key, QUICK_KEYS
        term = self.term
        if term._input_mode not in ('ui', 'text'):
            return
        rect = getattr(term, '_live_bounds', None)
        if rect is None:
            rect = getattr(term, '_menu_nav_rect', None)
        # Consult only uncovered buttons from the last world draw. Replaying
        # the opening click on a clean frame would immediately reopen the menu.
        exposed = (rect is None or not rect.collidepoint(event.pos)) and not term._hit_token(event.pos)
        if term._input_mode == 'ui' and event.button == 1 and exposed:
            if self.redraw and self.gear_handle and self.gear_handle.collidepoint(event.pos):
                from .field_controls import toggle_gear
                toggle_gear(term)
                return self.refresh(draw=self.redraw)
            pressed = next((key for area, key in self.menu_buttons
                            if area.collidepoint(event.pos)), None)
            if pressed:
                panel = getattr(term, '_current_presentation', '')
                if pressed == 'i':
                    if panel == 'inventory_unified':
                        return 'ESC'
                    if self.allow_gear or panel in ('crafting_unified', 'discovery_pot'):
                        return 'UI_ACTION:open_inventory'
                if classify_key(pressed) == self.active_menu:
                    raise ReturnToWorld()
            if self.allow_gear:
                for area, key in self.gear_buttons:
                    if key in QUICK_KEYS and area.collidepoint(event.pos):
                        return 'UI_ACTION:quick:' + key
        if exposed and self.dispatch and (key := self.field_key(event)):
            if (key.startswith(('RAIL:', 'FOOTER_TAB:', 'UI_TIME:', 'UI_STANCE:'))
                    or key in ('UI_LOG_SLIDE', 'UI_GEAR_TOGGLE')
                    or (key in QUICK_KEYS and not self._in_quick)):
                return self.activate(key)
            # Switching views must also work from paused panels. Re-enter the
            # dispatcher after the old view has released its scoped pause.
            self.event = event
            raise ReturnToWorld()
        if self.clock._pause_depth:
            return
        # A transient popup often covers the next square to the east. A second
        # context click there repicks that square from a fresh world frame.
        # Primary clicks still choose a row. Other windows keep both buttons.
        viewport = getattr(term, '_interior_context', None) or getattr(term, '_hover_context', None)
        repick = (getattr(term, '_current_presentation', '') == 'world_context'
                  and event.button == 3 and viewport and viewport.get('used')
                  and viewport['used'].collidepoint(event.pos))
        if not repick and (rect is None or rect.collidepoint(event.pos) or term._hit_token(event.pos)):
            return
        # Re-evaluate the click through normal targeting, including current sight,
        # on the next clean world frame. Never forward a stale UI token.
        self.event = event
        raise ReturnToWorld()

    def refresh(self, *, draw=None):
        term = self.term
        mode, presentation = term._input_mode, term._current_presentation
        panel, parent = term._floating_panel_id, term._floating_panel_parent
        context = term._ui_context
        static = getattr(term, '_static_atlas_view', False)
        self.refreshing = True
        try:
            # During committed actions the caller supplies a pure draw callback.
            # The ordinary refresh callback may autosave at a command boundary.
            (draw or self.draw)()
            self._base = term.screen.copy()
        finally:
            self.refreshing = False
            term._input_mode, term._current_presentation = mode, presentation
            term._floating_panel_id, term._floating_panel_parent = panel, parent
            term._ui_context = context
            term._static_atlas_view = static
        return 'UI_REDRAW'

    def move(self, token):
        if not self.clock.effective_paused:
            self.clock.resume_for_movement()
            _, x, y = token.split(':')
            self.step(int(x), int(y))
        return self.refresh()


class StationHud:
    """Bridge animated minigames to the same controls as ordinary menus.

    Keep the bench and its uncommitted inputs alive while another panel is
    open. Only a click on the actual world unwinds back to world targeting.
    """

    def __init__(self, term, saved):
        self.term = term
        self.saved = saved
        self.live = getattr(term, '_live_panels', None)
        self.limit = None
        self.initial_time_clicks = self.live.time_clicks if self.live else 0
        self.pressed = set()
        if self.live:
            self._restore()

    def _restore(self):
        if self.saved.get_size() != self.term.screen.get_size():
            raise ReturnToWorld()
        # The screen at entry can still contain the context menu that opened
        # the station. Start from the latest clean world frame instead.
        self.saved.fill((0, 0, 0, 0))
        self.saved.blit(self.live.backdrop, (0, 0))
        self.term.screen.fill((0, 0, 0, 0))
        self.term.screen.blit(self.saved, (0, 0))

    def fit(self, box, size):
        if not self.live or not self.live.menu_buttons:
            return box
        if self.limit is None:
            self.limit = box.copy()
        area = self.live.window_area(320, 200).inflate(-12, -12)
        fitted = self.term.pg.Rect(0, 0, *size).fit(area)
        if fitted.w > self.limit.w:
            fitted.size = self.limit.size
            fitted.center = area.center
        return fitted

    def _dispatch(self, key):
        from .router import classify_key
        live = self.live
        parent = live.active_menu
        try:
            while key:
                live.active_menu = classify_key(key)
                try:
                    live.activate(key)
                    break
                except ReturnToWorld:
                    if live.event is None:
                        live.refresh()
                        break
                    key = live.field_key(live.event)
                    if not key:
                        raise
                    live.event = None
            if getattr(self.term, '_homestead_placement', None):
                raise ReturnToWorld()
            self._restore()
        finally:
            live.active_menu = parent

    def events(self, box, clock):
        from .router import HUD_BUTTONS, QUICK_KEYS
        t, live = self.term, self.live
        pg = t.pg
        if not live:
            yield from pg.event.get()
            return
        # Station commands pay their own game minutes. Only an explicit
        # speed change also runs the ordinary world clock alongside them.
        # Include clicks while a child panel (for example the pack) was open.
        running = live.time_clicks != self.initial_time_clicks
        if not running:
            live.clock.reset_baseline()
        if ((running and t._pump_realtime()) or getattr(t, '_gear_slide', None)
                or getattr(t, '_log_slide', None)):
            live.refresh()
            self._restore()
        # Poll one event at a time so a nested window receives its own input.
        while (event := pg.event.poll()).type != pg.NOEVENT:
            key = None
            if event.type == pg.MOUSEBUTTONDOWN and box.collidepoint(event.pos):
                # A child panel may already have consumed the previous release.
                self.pressed.discard(event.button)
            elif event.type == pg.MOUSEBUTTONDOWN:
                key = live.field_key(event)
                if not key:
                    continue
                self.pressed.add(event.button)
                t._last_mouse = event.pos
            elif event.type == pg.MOUSEBUTTONUP and event.button in self.pressed:
                self.pressed.discard(event.button)
                continue
            elif event.type == pg.KEYDOWN:
                letter = pg.key.name(event.key)
                if letter in QUICK_KEYS or any(letter == token for _, token in HUD_BUTTONS):
                    key = letter
            if key and live.dispatch:
                self._dispatch(key)
                clock.tick(45)
                return  # Refit before hit-testing another click.
            yield event

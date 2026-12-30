"""Retain the playable world under nested windows without running a second game loop."""
from __future__ import annotations


class ReturnToWorld(Exception):
    """Unwind the route stack so the existing world dispatcher can handle a click."""


class LivePanels:
    def __init__(self, term, draw, step, clock):
        self.term = term
        self.draw = draw
        self.step = step
        self.clock = clock
        self.refreshing = False
        self._base = None
        self.event = None
        self.menu_buttons = ()
        self.gear_buttons = ()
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

    def panel_height(self):
        """Leave the actual menu buttons exposed, including on smaller windows."""
        height = self.term.screen.get_height()
        return min((r.top for r, _ in self.menu_buttons), default=height)

    def outside(self, event):
        from .router import classify_key
        term = self.term
        if term._input_mode not in ('ui', 'text'):
            return
        rect = getattr(term, '_live_bounds', None)
        if rect is None:
            rect = getattr(term, '_menu_nav_rect', None)
        # Consult only uncovered buttons from the last world draw. Replaying
        # the opening click on a clean frame would immediately reopen the menu.
        if (term._input_mode == 'ui' and event.button == 1 and rect is not None
                and not rect.collidepoint(event.pos) and not term._hit_token(event.pos)):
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
                    if area.collidepoint(event.pos):
                        return 'UI_ACTION:quick:' + key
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

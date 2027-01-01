"""Read-only discovery and physical-workshop surfaces for the crafting window."""
from __future__ import annotations


from worldseed.ui.discovery_panel import DiscoveryPanelMixin
from worldseed.ui.recipe_picker import type_bar, finish_id


class WorkbenchPanelsMixin(DiscoveryPanelMixin):
    def _workshop_browser_geometry(self):
        pg = self.pg
        state = self._floating_panel_state('crafting')
        x, y, w, h = (state[key] for key in ('x', 'y', 'w', 'h'))
        body = pg.Rect(x + 16, y + 178, w - 32, max(1, h - 220))
        detail_width = min(644, max(300, int(body.width * .53)))
        listing = pg.Rect(body.x, body.y, max(1, body.width - detail_width - 12), body.height)
        detail = pg.Rect(listing.right + 12, body.y, detail_width, body.height)
        capacity = max(1, (listing.height - 86) // 76)
        return {'body': body, 'list': listing, 'detail': detail, 'capacity': capacity}

    def _workbench_shell(self, title, active):
        geometry = self._floating_feature_shell('crafting', 'WORKBENCH', title, show_heading=False)
        self._panel_reset_input_regions()
        x, y, w, h, cx, cy, cw = geometry
        self._button((x + w - 137, y + 13, 78, 27), 'PACK', 'UI_ACTION:open_inventory')
        self._crafting_tabs(cx, cy, cw, active)
        return geometry

    def _workshop_station_tabs(self, x, y, width, data, accent):
        pg, th = self.pg, self._theme
        stations = list(data.get('stations') or [])
        active = str(data.get('station_id') or '')
        pages = max(1, (len(stations) + 3) // 4)
        page = max(0, min(int(data.get('station_page', 0)), pages - 1))
        available = width - (76 if pages > 1 else 0)
        per_row = max(1, min(len(stations), 4))
        tab_width = max(1, (available - 6*(per_row-1)) // per_row)
        for index, station in enumerate(stations[page * 4:(page + 1) * 4]):
            sid = str(station.get('station_id', ''))
            label = str(station.get('short_title') or station.get('title') or sid)
            if len(stations) == 1:
                description = str(station.get('purpose') or '')
                if description and self.small_font.size(description)[0] <= tab_width-14:
                    label = description
            rect = pg.Rect(x + index * (tab_width + 6), y, tab_width, 30)
            chosen = active == sid
            pg.draw.rect(self.screen, (43, 46, 40) if chosen else th['panel2'], rect, border_radius=4)
            pg.draw.rect(self.screen, accent if chosen else th['edge'], rect, 1, border_radius=4)
            rendered = self.small_font.render(self._fit_ui_text(label, self.small_font, rect.width - 14), True,
                                              accent if chosen else th['text'])
            self.screen.blit(rendered, rendered.get_rect(center=rect.center))
            self._ui_target(rect, 'UI_ACTION:workshop:' + sid)
            if rect.collidepoint(self._last_mouse) and self.small_font.size(label)[0] > rect.width - 14:
                self._crafting_tab_tooltip = (label, pg.Rect(rect.x, rect.bottom + 5,
                                                            self.small_font.size(label)[0] + 20, 25))
        if pages > 1:
            self._button((x + width - 72, y, 32, 30), '‹', 'UI_ACTION:workshop_page:prev')
            self._button((x + width - 34, y, 32, 30), '›', 'UI_ACTION:workshop_page:next')
        if not stations:
            self._panel_text('No usable workshop within reach', (x, y + 5, width, 24), color=th['muted'], max_lines=1)

    def _present_workshop_station(self, title, rows, selected, *, subtitle='', breadcrumb='', footer='',
                                  page_start=0, total=None, data=None):
        from worldseed.ui.crafting_browser import _first_blocker

        data = data or {}
        pg, th = self.pg, self._theme
        recipes = data.get('recipes') or {}
        profile = data.get('profile') or {}
        # Lift the darker worksite pigments for text against the teal backing.
        accent = tuple(c + (255-c)//3 for c in (profile.get('accent') or th['accent']))
        x, y, w, h, cx, cy, cw = self._workbench_shell(str(profile.get('title') or 'Workshops'), 'workshops')
        from worldseed.ui.work_queue import controls
        query = data.get('query', '')
        self._button((cx + cw - 104, cy, 104, 30), 'EDIT SEARCH' if query else 'SEARCH', 'UI_ACTION:search')
        self._workshop_station_tabs(cx+88, y+91, cw-88, data, accent)
        from .trade_signs import sign, materials
        selected_key = data.get('selected_key')
        if selected_key is None and 0 <= selected < len(rows):
            selected_key = getattr(rows[selected], 'key', '')
        sign(self, pg.Rect(cx, y+90, cw, 80), data, recipes.get(selected_key), accent)
        if profile:
            ready_count = data['ready_total'] if 'ready_total' in data else sum(bool(r.get('ready')) for r in recipes.values())
            self._button((cx+cw-144, y+132, 144, 30),
                         'Show all' if data.get('ready_only') else f'Ready ×1 · {ready_count}',
                         'UI_ACTION:workshop_ready', prominent=bool(data.get('ready_only')))
        geometry = self._workshop_browser_geometry()
        listing, detail = geometry['list'], geometry['detail']
        self._panel_surface(listing)
        self._panel_surface(detail)
        pg.draw.line(self.screen, accent, listing.topleft, listing.topright, 2)
        pg.draw.line(self.screen, accent, detail.topleft, detail.topright, 2)
        controls(self, detail, data, rows, selected)
        known = max(0, int(data.get('known_count', len(recipes))))
        locked = max(0, int(data.get('locked_count', 0)))
        supply_width = 190 if listing.w >= 505 else 0
        self._panel_text(f"{data.get('known_total',known)} KNOWN · {locked} UNDISCOVERED",
                         (listing.x + 12, listing.y + 10, listing.width - 41 - supply_width, 20),
                         color=accent, max_lines=1)
        type_bar(self, pg.Rect(listing.x+8,listing.y+32,listing.w-16,27),data)
        if supply_width:
            self._panel_text('HELD / NEEDED', (listing.right-32-supply_width, listing.y+10, supply_width, 20),
                             color=accent, max_lines=1)
        for index, row in enumerate(rows[:geometry['capacity']]):
            rid = getattr(row, 'key', '')
            recipe = recipes.get(rid)
            if not recipe:
                continue
            rect = pg.Rect(listing.x + 10, listing.y + 65 + index * 76, listing.width - 42, 70)
            chosen = rid == selected_key
            hover = rect.collidepoint(self._last_mouse)
            if chosen or hover:
                pg.draw.rect(self.screen, (45, 51, 46) if chosen else (34, 43, 43), rect, border_radius=5)
            if chosen:
                pg.draw.rect(self.screen, accent, rect, 1, border_radius=5)
                pg.draw.rect(self.screen, accent, (rect.x + 1, rect.y + 8, 3, rect.height - 16))
            outputs = recipe.get('outputs') or []
            if outputs:
                self._panel_item_icon(str(outputs[0].get('id', '')), pg.Rect(rect.x + 8, rect.y + 8, 50, 50),finish_id(outputs[0]))
            if supply_width:
                materials(self, pg.Rect(rect.right-supply_width, rect.y, supply_width, rect.h), recipe)
            text_width = rect.width - 78 - supply_width
            self._panel_text(recipe.get('name', rid), (rect.x + 68, rect.y + 6, text_width, 20), max_lines=1)
            result = ', '.join(f"{out.get('name','Item')} ×{out.get('qty',1)}" for out in outputs)
            self._panel_text(result, (rect.x + 68, rect.y + 27, text_width, 20),
                             color=th['muted'], max_lines=1)
            ready = bool(recipe.get('ready'))
            status = f"Ready · {recipe.get('minutes',0)} min" if ready else _first_blocker(recipe)
            self._panel_text(status,
                             (rect.x + 68, rect.bottom - 22, text_width, 18),
                             color=th['good'] if ready else th['danger'], max_lines=1)
            self._ui_target(rect, f'UI_SELECT:{index}')
        if not recipes:
            message = ('No learned processes at this station yet. Experiment with materials in Discovery to reveal techniques.'
                       if data.get('station_id') else 'No usable workshop nearby. Approach a physical station to see its processes.')
            if data.get('known_total'):
                message = 'No matches. Clear your search or show all recipes.'
            self._panel_text(message, (listing.x + 14, listing.y + 68, listing.width - 42, listing.height - 98), color=th['muted'])
        self._panel_scrollbar((listing.right - 24, listing.y + 65, 18, max(50, listing.height - 91)),
                              page_start, geometry['capacity'], known)
        counter = f'{page_start + 1}–{min(known, page_start + len(rows))} / {known}' if known else '0 learned processes'
        self._panel_text(counter, (listing.x + 12, listing.bottom - 23, listing.width - 38, 20), color=th['muted'], max_lines=1)
        recipe = recipes.get(selected_key)
        if recipe:
            self._crafting_order_detail('workshop:' + str(selected_key), detail, recipe,
                                        profile.get('action_label') or 'Work', 'UI_ACTION:workshop_craft')
        else:
            self._panel_text('Select a learned process to inspect its outputs and complete requirements.',
                             (detail.x + 14, detail.y + 46, detail.width - 28, detail.height - 70), color=th['muted'])
        self._draw_floating_footer(x, y, w, h, subtitle or 'Nearby physical stations · Scroll processes and details · Esc closes')
        self._draw_crafting_tab_tooltip()
        pg.display.flip()
        self.clock.tick(120)


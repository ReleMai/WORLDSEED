"""The experiment, carried samples and notebook share one resizable workbench."""
from __future__ import annotations

from collections import Counter

from worldseed.ui.field_style import tile, diamond, GOLD, RULE, INK

from worldseed.ui.discovery import experiment_message


class DiscoveryPanelMixin:
    def _discovery_browser_geometry(self):
        pg = self.pg
        state = self._floating_panel_state('crafting')
        x, y, w, h = (state[key] for key in ('x', 'y', 'w', 'h'))
        body = pg.Rect(x + 16, y + 94, w - 32, h - 134)
        grid = pg.Rect(body.x, body.y, int(body.w * .43), body.h)
        right = pg.Rect(grid.right + 12, body.y, body.right - grid.right - 12, body.h)
        experiment = pg.Rect(right.x, right.y, right.w, 168)
        journal = pg.Rect(right.x, experiment.bottom + 10, right.w, right.h - 178)
        return {'body': body, 'grid': grid, 'experiment': experiment, 'journal': journal,
                'columns': 1, 'capacity': max(1, (grid.h - 62) // 60)}

    def _bench_symbol(self, key, center):
        """One fixed-size sprite per quadrant of the transparent UI sheet."""
        if not hasattr(self, '_bench_symbols'):
            self._bench_symbols = {}
            path = self._visuals.special('discovery')
            if path is None or not path.is_file():
                return
            sheet = self.pg.image.load(str(path)).convert_alpha()
            w, h = sheet.get_width() // 2, sheet.get_height() // 2
            for index, name in enumerate(('mix', 'journal', 'workshop', 'learned')):
                cell = sheet.subsurface((index % 2 * w, index // 2 * h, w, h))
                sprite = cell.subsurface(cell.get_bounding_rect(min_alpha=32))
                ratio = 28 / max(sprite.get_size())
                size = tuple(round(n * ratio) for n in sprite.get_size())
                self._bench_symbols[name] = self.pg.transform.smoothscale(sprite, size)
        icon = self._bench_symbols.get(key)
        if icon is not None:
            self.screen.blit(icon, icon.get_rect(center=center))

    def _discovery_material_cards(self, rows, selected, data, geometry, page_start, total):
        pg, th = self.pg, self._theme
        grid = geometry['grid']
        entries = data.get('items') or {}
        placed = Counter(data.get('selected_items', ()))
        self._panel_surface(grid)
        self._panel_text('Carried materials', (grid.x + 12, grid.y + 9, grid.w - 92, 22), color=th['accent'])
        if not entries:
            self._panel_text('Pick up a loose stone or gather a plant, then return here.',
                             (grid.x + 14, grid.y + 52, grid.w - 30, grid.h - 82))
            return
        count = total or len(entries)
        label = f'{page_start + 1}–{min(count, page_start + len(rows))} / {count}'
        self._panel_text(label, (grid.right - 103, grid.y + 9, 98, 22), color=th['muted'])
        for index, row in enumerate(rows[:geometry['capacity']]):
            item = entries.get(row.key)
            if not item:
                continue
            rect = pg.Rect(grid.x + 7, grid.y + 33 + index * 60, grid.w - 36, 56)
            focus = row.key == data['selected_key'] if 'selected_key' in data else index == selected
            tile(self,rect,focus,hover=rect.collidepoint(self._last_mouse),raised=True)
            pg.draw.circle(self.screen,INK,(rect.x+29,rect.y+28),23)
            self._ui_target(rect, f'UI_CONTEXT:{index}')
            self._panel_item_icon(row.key, pg.Rect(rect.x + 5, rect.y + 4, 48, 48))
            self._panel_text(item['name'], (rect.x + 56, rect.y + 3, rect.w - 100, 34), max_lines=2)
            used = placed[row.key]
            left = item['count'] - used
            qty = f'{left} free' + (f' · {used} staged' if used else '')
            self._panel_text(qty, (rect.x + 56, rect.bottom - 19, rect.w - 94, 18),
                             color=th['accent'] if used else th['muted'], max_lines=1)
            if item.get('can_stage', True):
                self._button((rect.right - 37, rect.y + 12, 31, 32), '+', f'UI_SELECT:{index}',
                             enabled=left > 0 and len(data.get('selected_items', ())) < 5)
        self._panel_scrollbar((grid.right - 23, grid.y + 33, 17, grid.h - 65),
                              page_start, geometry['capacity'], count)
        self._panel_text('Inspect row · + or Enter adds', (grid.x + 10, grid.bottom - 23, grid.w - 20, 20),
                         color=th['muted'], max_lines=1)

    def _discovery_experiment(self, rect, data):
        pg, th = self.pg, self._theme
        self._panel_surface(rect)
        state = data.get('mix_state')
        placed = data.get('selected_items') or ()
        color = th['good'] if state == 'green' else th['accent'] if state == 'yellow' else th['muted']
        x, y, width = rect.x + 10, rect.y, rect.w - 20
        self._bench_symbol('mix', (x + 14, y + 20))
        self._panel_text(f'Research   {len(placed)} / 5', (x + 35, y + 11, 148, 22), color=th['accent'])
        tabs = data.get('discovery_stations') or [{'id': '', 'name': 'Field'}]
        index = next((i for i, entry in enumerate(tabs) if entry['id'] == data.get('discovery_station')), 0)
        if tabs[index]['id']:
            from .gatehouse import station_icon
            station_icon(self, tabs[index]['id'], (x+148,y+4))
        self._button((x + 181, y + 6, width - 181, 27),
                     tabs[index]['name'] + ('  ›' if len(tabs) > 1 else ''),
                     'UI_ACTION:discovery_station:' + tabs[(index + 1) % len(tabs)]['id'],
                     prominent=bool(index), enabled=len(tabs) > 1)
        pitch = (width + 5) // 5
        slots = [pg.Rect(x + i * pitch, y + 39, pitch - 5, 48) for i in range(5)]
        for i, slot in enumerate(slots):
            filled = i < len(placed)
            pg.draw.rect(self.screen,INK,slot,border_radius=7)
            pg.draw.rect(self.screen,color if filled else RULE,slot,1,border_radius=7)
            if not filled:
                diamond(pg,self.screen,*slot.center,7,RULE)
                diamond(pg,self.screen,*slot.center,5,INK)
            if i:
                diamond(pg,self.screen,slot.x-3,slot.centery,3,GOLD if filled else RULE)
            if filled:
                self._panel_item_icon(placed[i], slot.inflate(-13, -2))
                self._ui_target(slot, f'UI_ACTION:remove_slot:{i}')
            self._panel_text(str(i + 1), (slot.x + 5, slot.y + 3, 14, 19), color=th['muted'])
        self._panel_text(experiment_message(data), (x, y + 91, width, 34), color=color, max_lines=2)
        self._button((x, y + 128, 102, 30), 'Clear [X]', 'UI_ACTION:clear', enabled=bool(placed))
        self._button((x + 109, y + 128, width - 109, 30), 'Try mix  [C]', 'UI_ACTION:mix',
                     enabled=bool(placed) and state == 'green', prominent=state == 'green')
        return slots

    def _discovery_journal(self, rect, data, selected_key):
        pg, th = self.pg, self._theme
        self._panel_surface(rect)
        latest = data.get('latest_result') or {}
        clue = data.get('last_clue')
        material = data.get('items', {}).get(selected_key, {})
        x, y, width = rect.x + 11, rect.y, rect.w - 22
        result = None
        if latest or clue:
            self._button((rect.right - 32, y + 6, 25, 23), '×', 'UI_ACTION:dismiss_result')
        if clue:
            self._bench_symbol('workshop', (x + 19, y + 33))
            self._panel_text('Workshop clue', (x + 46, y + 8, width - 78, 21), color=th['accent'])
            self._panel_text(clue, (x + 46, y + 31, width - 54, 40), max_lines=2)
        elif latest:
            outputs = latest.get('outputs', ())
            result = pg.Rect(x, y + 20, 44, 44)
            if outputs:
                self._panel_item_icon(outputs[0]['id'], result)
            self._bench_symbol('learned', (x + 12, y + 15))
            count=latest.get('learned_together',1)
            title='Idea to craft '+latest['name']
            self._panel_text(title, (x + 49, y + 8, width - 84, 21), color=th['good'], max_lines=1)
            self._button((rect.right - 155, y + 36, 144, 30), 'View recipe [V]', 'UI_ACTION:view_recipe', prominent=True)
            batch = sum(item['qty'] for item in outputs)
            self._panel_text(f'{count} learned · Kept samples',
                             (x + 49, y + 30, width - 199, 19), max_lines=1)
            self._panel_text(f'Normal batch ×{batch}',
                             (x + 49, y + 50, width - 199, 19), color=th['muted'], max_lines=1)
        else:
            self._bench_symbol('journal', (x + 16, y + 23))
            self._panel_text('Field notes', (x + 40, y + 14, width - 40, 21), color=th['accent'])
            self._panel_text('Learned techniques and clues stay here.', (x, y + 43, width, 36), max_lines=2)
        # Fixed header and a separate, clipped reading area even at 740 × 500.
        pg.draw.line(self.screen, th['edge'], (x, y + 78), (rect.right - 11, y + 78))
        lines = []
        if latest and not clue:
            lines.extend(('text', 'Needs  ·  '+need, th['accent']) for need in latest.get('requires',()))
        if material:
            lines.append(('text', material['name'], th['accent']))
            uses = material.get('known_recipes', ())
            ids = material.get('learned_ids', ())
            if uses:
                lines.append(('text', 'Learned uses  [U]', th['muted']))
                for i, name in enumerate(uses):
                    token = 'UI_ACTION:recipe:' + ids[i] if i < len(ids) else None
                    lines.append(('text', name, th['good'], token))
            else:
                lines.append(('text', 'No learned uses yet.', th['muted']))
        for hint in reversed(data.get('known_hints', ())):
            if not hint.get('item_id') or hint['item_id'] == selected_key:
                lines.append(('text', 'Clue · Try the ' + hint['station_name'], th['accent']))
        tags = dict.fromkeys(str(tag).replace('_', ' ').title() for tag in material.get('tags', ()))
        if tags:
            lines.append(('text', 'Tags: ' + ' · '.join(tags), th['muted']))
        history = data.get('learned_history', ())
        lines.append(('text', f'Journal · {len(history)} learned', th['accent']))
        for recipe in history:
            lines.append(('text', recipe['name'], th['good'], 'UI_ACTION:recipe:' + recipe['id']))
            for output in recipe.get('outputs', ()):
                lines.append(('item', output['id'], f"{output['name']} ×{output['qty']} per batch", th['muted']))
        key = 'discovery:learned-history'
        if getattr(self, '_journal_material', None) != selected_key:
            getattr(self, '_panel_detail_states', {}).pop(key, None)
            self._journal_material = selected_key
        self._panel_detail(key, pg.Rect(x, y + 87, width, max(1, rect.h - 97)), lines)
        return result

    def _present_discovery_pot(self, title, rows, selected, *, subtitle='', breadcrumb='', footer='',
                               page_start=0, total=None, data=None):
        data = data or {}
        x, y, w, h, cx, cy, cw = self._workbench_shell('Discovery', 'discovery')
        geometry = self._discovery_browser_geometry()
        focus = data.get('selected_key')
        if focus is None and 0 <= selected < len(rows):
            focus = rows[selected].key
        material = data.get('items', {}).get(focus, {})
        self._button((cx + cw - 104, cy, 104, 30), 'Uses [U]', 'UI_ACTION:uses',
                     enabled=bool(material.get('learned_ids')))
        self._discovery_material_cards(rows, selected, data, geometry, page_start, total)
        slots = self._discovery_experiment(geometry['experiment'], data)
        result = self._discovery_journal(geometry['journal'], data, focus)
        self._draw_floating_footer(x, y, w, h, subtitle or
                                   'Tab switch · 1–5 remove · T station · [ ] notes · Backspace dismiss · Esc back')
        self._draw_crafting_tab_tooltip()
        self._paint_discovery_motion(slots, result)
        self.pg.display.flip()
        self.clock.tick(120)

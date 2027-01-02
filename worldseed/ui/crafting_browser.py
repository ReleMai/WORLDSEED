"""Read-only crafting browser presentation, shared by the pygame workbench tabs."""
from __future__ import annotations

from worldseed.ui.material_choices import PREFERENCES, choice_notes, piece_label
from worldseed.ui.recipe_picker import type_bar, material_bar, finish_id
from worldseed.ui.field_style import tile, INK

def _missing_label(reason):
    if reason.startswith('knowledge: '):
        return 'Learn ' + reason.rsplit(':', 1)[-1].strip().replace('_', ' ').title()
    if reason.startswith('station: '):
        return 'Move beside ' + reason.removeprefix('station: ')
    return reason.replace('_', ' ')


def _first_blocker(recipe):
    """Explain only a reason the simulation actually reported."""
    missing = (recipe.get('missing') or ['Requirements unmet'])[0]
    if missing.startswith(('station: ', 'knowledge: ')):
        return _missing_label(missing)
    for item in recipe.get('inputs', ()):
        if item.get('have', 0) < item.get('need', 0) and not item.get('retained'):
            shortage = item['need'] - item['have']
            if item.get('tag'):
                units = 'unit' if shortage == 1 else 'units'
                return f"Need {shortage} more {item['tag'].replace('_', ' ')} {units}"
            return f"Need {shortage} more {item['name']}"
    return _missing_label(missing)


class CraftingBrowserMixin:
    """A bounded recipe list and independently scrollable recipe inspection pane."""

    _CRAFT_ROW_HEIGHT = 51
    _CRAFT_ROW_PITCH = 56

    def _crafting_browser_geometry(self):
        pg = self.pg
        state = self._floating_panel_state('crafting')
        x, y, w, h = (state[key] for key in ('x', 'y', 'w', 'h'))
        # Always reserve the category pager/status band. Paging capacity must
        # not change when switching to a category with fewer than seven tabs.
        body = pg.Rect(x + 16, y + 158, w - 32, max(1, h - 200))
        gap = 12
        detail_w = min(644, max(300, int(body.width * .53)))
        listing = pg.Rect(body.x, body.y, max(1, body.width - detail_w - gap), body.height)
        detail = pg.Rect(listing.right + gap, body.y, detail_w, body.height)
        capacity = max(1, (listing.height - 63) // self._CRAFT_ROW_PITCH)
        return {'body': body, 'list': listing, 'detail': detail, 'capacity': capacity}

    def _crafting_tabs(self, x, y, w, active):
        """Keep the shared 30px tab strip, reserving a separate search slot."""
        pg = self.pg
        from .fieldbook import tab
        self._crafting_tab_tooltip = None
        tabs = (('Recipes', 'recipes'), ('Workshops', 'workshops'),
                ('Discovery', 'discovery'),
                ('Salvaging', 'salvaging'))
        gap = 4
        available = max(5, w - 112)
        width = max(1, (available - gap * 3) // 4)
        for index, (label, token) in enumerate(tabs):
            rect = pg.Rect(x + index * (width + gap), y, width, 30)
            chosen = token == active
            hovered = rect.collidepoint(self._last_mouse)
            art = 'workbench' if token == 'workshops' else token
            tab(self,rect,label,chosen,'UI_ACTION:tab:'+token,art=art)
            if hovered:
                tooltip = 'Experiment Grid' if token == 'discovery' else label
                self._crafting_tab_tooltip = (tooltip, pg.Rect(rect.x, rect.bottom + 5,
                                                              self.small_font.size(tooltip)[0] + 20, 25))

    def _draw_crafting_tab_tooltip(self):
        pending = getattr(self, '_crafting_tab_tooltip', None)
        if not pending:
            return
        label, tip = pending
        tip = tip.clamp(self.screen.get_rect())
        self.pg.draw.rect(self.screen, (12, 16, 17), tip, border_radius=4)
        self.pg.draw.rect(self.screen, self._theme['edge_hi'], tip, 1, border_radius=4)
        text = self.small_font.render(label, True, self._theme['text'])
        self.screen.blit(text, text.get_rect(center=tip.center))

    def _crafting_categories(self, x, y, width, data):
        pg = self.pg
        categories = list(data.get('categories') or [])
        active = str(data.get('category', ''))
        fresh = set(data.get('new_categories') or [])
        pages = max(1, (len(categories) + 5) // 6)
        page = max(0, min(int(data.get('category_page', 0)), pages - 1))
        visible = categories[page * 6:(page + 1) * 6]
        gap = 5
        # Keep slots stable on the final page; fewer categories must not turn
        # into enormous buttons or move the recipe area.
        slot_w = max(1, (width - gap * 5) // 6)
        for index, category in enumerate(visible):
            rect = pg.Rect(x + index * (slot_w + gap), y, slot_w, 30)
            chosen = category == active
            hover = rect.collidepoint(self._last_mouse)
            tile(self,rect,chosen,hover=hover)
            label = category.replace('_', ' ').title()
            fg = self._theme['accent'] if chosen else self._theme['text']
            if category in fresh:
                pg.draw.circle(self.screen, self._theme['good'], (rect.right - 6, rect.y + 6), 2)
            rendered = self.small_font.render(self._fit_ui_text(label, self.small_font, rect.width - 14), True, fg)
            self.screen.blit(rendered, rendered.get_rect(center=rect.center))
            self._ui_target(rect, f'UI_ACTION:category:{category}')
            if hover and self.small_font.size(label)[0] > rect.width - 14:
                self._crafting_tab_tooltip = (label, pg.Rect(rect.x, rect.bottom + 5,
                                                            self.small_font.size(label)[0] + 20, 25))
        band_y = y + 35
        filter_x = x + width - 341
        status_right = filter_x - 6
        if pages > 1:
            pager_x=min(x+170,filter_x-132)
            status_right=pager_x-6
            self._button((pager_x, band_y, 28, 24), '‹', 'UI_ACTION:category_page:prev')
            self._button((pager_x + 98, band_y, 28, 24), '›', 'UI_ACTION:category_page:next')
            self._panel_text(f'{page + 1} / {pages}', pg.Rect(pager_x + 33, band_y + 4, 60, 20),
                             color=self._theme['muted'], max_lines=1)
        status = str(data.get('query') or '')
        status = 'Search · ' + status if status else f"{data.get('ready_total',0)} of {data.get('known_total',0)} ready"
        self._panel_text(status, pg.Rect(x, band_y + 3, max(1,status_right - x), 22),
                         color=self._theme['muted'], max_lines=1)
        active_filter=data.get('recipe_filter','all')
        for index,(fid,label) in enumerate((('all','All known'),('ready','Can make ×1'),('missing','Blocked'))):
            rect=pg.Rect(filter_x+index*114,band_y,108,25)
            self._button(rect,label,'UI_ACTION:recipe_filter:'+fid)
            if fid==active_filter:
                pg.draw.line(self.screen,self._theme['accent'],
                             (rect.left+6,rect.bottom-2),(rect.right-6,rect.bottom-2),2)

    def _crafting_detail_lines(self, recipe):
        """Show the authoritative physical allocation and material-result quality."""
        th = self._theme
        lines = []
        for output in recipe.get('outputs') or []:
            label = f"{output.get('name', output.get('id', ''))} ×{output.get('qty', 1)}"
            if output.get('quality') is not None:
                label += f" · Quality {output['quality']}/100"
            lines.append(('item', str(output.get('id', '')), label, th['text'], finish_id(output)))
            if output.get("expertise"):
                from worldseed.systems.pottery import TIERS
                points, tier = output["expertise"]
                _, name, color = TIERS[tier]
                lines.append(("text", f"{name}   ·   {points} expertise", color))
        skill = recipe.get('skill_name') or str(recipe.get('skill', 'crafting')).replace('_',' ').title()
        station = recipe.get('station') or 'By hand'
        lines.append(('text', f"{skill} level {recipe.get('skill_level',0)}    ·    Difficulty {recipe.get('difficulty',0)}    ·    {station}", th['accent']))
        if recipe.get('description'):
            lines.append(('text', str(recipe['description']), th['text']))
        preference = recipe.get('material_preference', 'auto')
        choices = recipe.get('material_choices') or []
        current = next((choice for choice in choices if preference in choice['preferences']), None)
        lines.append(('heading', 'Materials', th['accent'], 'Held / needed'))
        for ingredient in recipe.get('inputs') or []:
            enough = ingredient.get('have', 0) >= ingredient.get('need', 0)
            units = ' ' + str(ingredient['unit_label']) if ingredient.get('unit_label') else ''
            suffix = ' · retained' if ingredient.get('retained') else ''
            label = f"{ingredient.get('name', ingredient.get('id', ''))}  {ingredient.get('have', 0)}/{ingredient.get('need', 0)}{units}{suffix}"
            if ingredient.get("tag")=="fiber_source" and ingredient.get("unit_label")=="material units":
                demand=ingredient["need"]
                label=f"{demand//5} plants or {demand//2} scraps (mixable)   {ingredient['have']}/{demand} units"
            color = th['text'] if enough else th['danger']
            if ingredient.get('tag'):
                # Roles have no item sprite. Name only the known alternatives.
                lines.append(('text', label, color))
                labels=[]
                for option in ingredient.get('options') or []:
                    label=str(option.get('name',''))
                    if option.get('quality') is not None:
                        label += f" · base q{option['quality']}"
                    if option.get('source'):
                        label += ' · ' + str(option['source']).replace('_',' ').title()
                    if option.get('units'):
                        label += f" · {option['units']} units each"
                    labels.append(label)
                if labels:
                    lines.append(('text', 'Accepts ' + ', '.join(labels), th['muted']))
            else:
                name=ingredient.get('name',ingredient.get('id','')) + suffix
                amount=f"{ingredient.get('have',0)} / {ingredient.get('need',0)}{units}"
                lines.append(('item',str(ingredient.get('id','')),name,color,'',amount))
        if not recipe.get('inputs'):
            lines.append(('text', 'No carried materials required.', th['muted']))
        for name, have, need in recipe.get('tools', ()):
            label = f"{name.replace('_',' ').title()} quality {have}/{need} · tool retained"
            lines.append(('text', label, th['text'] if have >= need else th['danger']))
        lines.extend(('text', _missing_label(value), th['danger']) for value in recipe.get('missing', ()))
        for output in recipe.get('outputs') or []:
            if output.get('benefits'):
                lines.append(('heading', 'Result', th['accent'], output.get('material_name','')))
                lines.append(('text', '    ·    '.join(output['benefits']), th['good']))
        if recipe.get('consumed_items'):
            lines.append(('heading', 'Will spend', th['accent'], ''))
            if current:
                lines.extend(('text',piece_label(piece,include_lots=True),th['text']) for piece in current['pieces'])
                lines.extend(('text',note,th['muted']) for note in choice_notes(current, preference))
            else:
                for item in recipe['consumed_items']:
                    label = f"{item['name']} ×{item['qty']}"
                    if item.get('quality') is not None:
                        label += f" · q{item['quality']}"
                    if item.get('source'):
                        label += ' · ' + str(item['source']).replace('_', ' ').title()
                    lines.append(('text',label,th['text']))
        quality = recipe.get('material_quality')
        if recipe.get('material_quality_enabled') and quality is not None:
            source = str(recipe.get('material_source') or 'Selected materials')
            lines.append(('text', f'Input quality {quality}/100 · {source}', th['muted']))
        return lines

    def _crafting_order_detail(self, key, detail, recipe, label, action):
        """The blocker and order controls stay visible while reading alternatives."""
        pg, th = self.pg, self._theme
        lines = self._crafting_detail_lines(recipe)
        output = (recipe.get('outputs') or [{}])[0]
        name = f"{output.get('name', recipe.get('name', 'Item'))} ×{output.get('qty', 1)}"
        x, y, width = detail.x + 12, detail.y + 10, detail.width - 24
        choices = recipe.get('material_choices') or ()
        picker = len(choices)>1 or any(not c.get('active', True) for c in choices)
        text_width = width - 60
        if picker:
            cycle_w = 126 if width>=423 else 43
            text_width -= cycle_w + 5
            self._button((x+width-cycle_w,y+5,cycle_w,30), 'Materials [M]' if cycle_w>50 else 'M',
                         'UI_ACTION:material_preference')
        if output:
            self._panel_item_icon(output.get('id', ''), pg.Rect(x, y, 52, 52),finish_id(output))
        ready = bool(recipe.get('ready'))
        summary = ('Ready to resume' if recipe.get('project') else 'Ready to make') if ready else _first_blocker(recipe)
        if ready and output.get('quality') is not None:
            summary = f"Ready · Quality {output['quality']}/100"
        title_font = self.font if self.font.size(name)[0] <= text_width else self.small_font
        used = self._panel_text(name, (x + 60, y, text_width, 38), font=title_font,
                                color=th['accent'], max_lines=2)
        used += self._panel_text(summary, (x + 60, y + used + 3, text_width, 38),
                                 color=th['good' if ready else 'danger'], max_lines=1 if detail.h<265 else 2)
        # Retain a full scrollable copy if the pinned label is too long.
        if (output and len(self._panel_wrap(name, title_font, text_width)) <= 2
                and (ready or output.get('quality') is None)):
            lines.pop(0)
        top = y + max(52, used + 4) + 8
        pg.draw.line(self.screen, th['edge'], (x, top - 7), (x + width, top - 7))
        bottom = detail.bottom - 52 - (0 if picker else self._crafting_preference_control(recipe, detail))
        content = pg.Rect(x, top, width, max(1, bottom - top))
        picker_h = material_bar(self,content,recipe) if picker else 0
        self._panel_detail(key, (x,top+picker_h,width,max(1,content.h-picker_h)), lines)
        if picker_h:
            # The wheel still scrolls the order when hovering over a material.
            self._panel_detail_view = (key,content,self._panel_detail_view[2])
        self._crafting_action_bar(recipe, detail, label, action)

    def _crafting_action_bar(self, recipe, detail, label, action):
        """Keep the quantity, time and full-order availability visible while scrolling."""
        x, y = detail.x + 12, detail.bottom - 43
        if recipe.get("wheel"):
            label="Use wheel"
        elif recipe.get("project"):
            label="Resume"
        count, limit = recipe.get('batches', 1), recipe.get('batch_limit', 1)
        if limit > 1:
            maximum = recipe.get('max_batches',0)
            self._button((x,y,31,31), '−', 'UI_ACTION:batch:minus', enabled=count > 1)
            text = self.small_font.render(f'×{count}', True, self._theme['text'])
            self.screen.blit(text, text.get_rect(center=(x+53,y+15)))
            self._button((x+75,y,31,31), '+', 'UI_ACTION:batch:plus', enabled=count < limit)
            x += 111
            width = 72 if detail.w>=370 else 55
            self._button((x,y,width,31), f'Max {maximum}' if width>55 else 'Max',
                         'UI_ACTION:batch:max', enabled=maximum>0)
            x += width+7
        ready = bool(recipe.get('ready'))
        summary = f"{label.title() if ready else 'Blocked'} · {recipe.get('minutes',0)} min"
        if ready and self.small_font.size(summary + ' [C]')[0] <= detail.right - x - 24:
            summary += ' [C]'
        self._button((x,y,detail.right-x-12,31), summary, action, enabled=ready, prominent=ready)

    def _crafting_preference_control(self, recipe, detail):
        """Pin material selection above the existing action, outside text scrolling."""
        if not recipe.get('material_preference_enabled'):
            return 0
        pref = recipe.get('material_preference','auto')
        label = PREFERENCES.get(pref,'Auto')
        if pref == 'auto':
            current = next((c for c in recipe.get('material_choices',()) if c.get('active')),None)
            if current and current['key']!='auto':
                label += ' · '+current['label']
        self._button((detail.x+12,detail.bottom-77,detail.width-24,27),
                     'Change material [M]  ·  '+label,'UI_ACTION:material_preference')
        return 34

    def _present_crafting_unified(self, title, rows, selected, *, subtitle='', breadcrumb='',
                                  footer='', page_start=0, total=None, data=None):
        data = data or {}
        pg, screen, th = self.pg, self.screen, self._theme
        recipes = data.get('recipes') or {}
        x, y, w, h, cx, cy, cw = self._workbench_shell('Crafting', 'recipes')
        self._button((cx + cw - 104, cy, 104, 30), 'SEARCH', 'UI_ACTION:search')
        self._crafting_categories(cx, y + 92, cw, data)
        from worldseed.ui.work_queue import controls
        geometry = self._crafting_browser_geometry()
        listing, detail = geometry['list'], geometry['detail']
        self._panel_surface(listing)
        self._panel_surface(detail)
        controls(self, detail, data, rows, selected)
        tabs = type_bar(self,pg.Rect(listing.x+8,listing.y+6,listing.w-16,28),data)
        if not rows or (len(rows)==1 and getattr(rows[0],'key',None)=='__none__'):
            if tabs:
                listing.y += 36
                listing.h -= 36
            if data.get('known_total'):
                self._empty_panel_note(listing,'No matching recipes',
                    'Try another category, clear Search or choose All Known to include recipes you cannot craft yet.')
                self._empty_panel_note(detail,'Recipe details',
                    'Select a recipe to see what it makes and which materials and tools you need.')
            else:
                self._empty_panel_note(listing,'No recipes learned yet',
                    'Right-click nearby resources to gather materials. Open Discovery above to learn your first recipe.')
                self._empty_panel_note(detail,'Discovery',
                    'Place up to five samples. When ready, choose Try mix. A successful experiment uses the samples.')
            self._draw_floating_footer(x,y,w,h,subtitle)
            self._draw_crafting_tab_tooltip()
            pg.display.flip()
            self.clock.tick(120)
            return
        count = len(rows) if total is None else total
        if not tabs:
            self._panel_text(f'Learned recipes  ·  {count}', pg.Rect(listing.x + 12, listing.y + 10, listing.width - 24, 22),
                             color=th['accent'], max_lines=1)
        selected_key = data.get('selected_key')
        if selected_key is None and 0 <= selected < len(rows):
            selected_key = getattr(rows[selected], 'key', '')
        for index, row in enumerate(rows[:geometry['capacity']]):
            key = getattr(row, 'key', '')
            recipe = recipes.get(key, {})
            rect = pg.Rect(listing.x + 10, listing.y + 40 + index * self._CRAFT_ROW_PITCH,
                           listing.width - 42, self._CRAFT_ROW_HEIGHT)
            chosen = key == selected_key
            hovered = rect.collidepoint(self._last_mouse)
            tile(self,rect,chosen,hover=hovered,raised=True)
            outputs = recipe.get('outputs') or []
            icon = pg.Rect(rect.x + 6, rect.y + 2, 46, 46)
            if outputs:
                pg.draw.circle(screen,INK,icon.center,22)
                self._panel_item_icon(str(outputs[0].get('id', '')),icon.inflate(-4,-4),finish_id(outputs[0]))
            name = str(recipe.get('name') or getattr(row, 'label', key))
            self._panel_text(name, pg.Rect(rect.x + 55, rect.y + 4, rect.width - 65, 27),
                             color=th['text'], max_lines=2)
            ready = bool(recipe.get('ready'))
            badge = f"Ready · {recipe.get('minutes',0)} min" if ready else _first_blocker(recipe)
            badge_color = th['good'] if ready else th['danger'] if recipe else th['muted']
            pg.draw.circle(screen,badge_color,(rect.right-13,rect.bottom-12),4)
            self._panel_text(badge, pg.Rect(rect.x + 55, rect.bottom - 19, rect.width - 79, 17),
                             color=badge_color, max_lines=1)
            if recipe.get('new'):
                pg.draw.circle(screen, th['good'], (rect.right - 8, rect.y + 9), 3)
            self._ui_target(rect, f'UI_SELECT:{index}')
        self._panel_scrollbar(pg.Rect(listing.right - 24, listing.y + 34, 18, max(1, listing.height - 62)),
                              page_start, geometry['capacity'], count)
        range_label = f'{page_start + 1}–{min(count, page_start + len(rows))} of {count}'
        self._panel_text(range_label + '  ·  Wheel / PgUp / PgDn',
                         pg.Rect(listing.x + 12, listing.bottom - 25, listing.width - 24, 20),
                         color=th['muted'], max_lines=1)
        recipe = recipes.get(selected_key, {})
        if recipe:
            self._crafting_order_detail('crafting:' + str(selected_key), detail, recipe, 'Craft', 'UI_ACTION:craft')
        else:
            self._panel_text('Select a known recipe to inspect its materials, outputs and workshop requirements.',
                             detail.inflate(-24, -24), color=th['muted'])
        self._draw_floating_footer(x, y, w, h, subtitle)
        self._draw_crafting_tab_tooltip()
        pg.display.flip()
        self.clock.tick(120)

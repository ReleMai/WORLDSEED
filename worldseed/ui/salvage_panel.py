"""Carried finds, component previews and regular salvage orders."""
from __future__ import annotations

from copy import deepcopy

from worldseed.entities.components import Inventory
from . import salvage_orders
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.widgets import prompt_text


def salvage_panel_data(ctx, inv, *, query='', result=None):
    """Build a read model from carried sources and the authoritative project."""
    from worldseed.app import _salvage_preview_ui_data

    sim = ctx.sim
    session = sim.salvaging.session_view()
    available = sim.salvaging.available_items(inv)
    items = {row['item_id']: dict(row) for row in available
             if not query or query.casefold() in row['name'].casefold()}
    # The reserved source remains visible even when beginning consumed its last
    # carried copy. Opening/closing this panel cannot reserve another copy.
    if session and session['item_id'] not in items:
        iid = session['item_id']
        items[iid] = {'item_id': iid, 'name': session['name'], 'count': inv.count(iid),
                      'can_start': False, 'reason': 'Current project; finish its disassembly below.'}
    previews = {iid: _salvage_preview_ui_data(ctx.registry, sim, inv, iid) for iid in items}
    level = sim.player_skill('salvaging')
    from worldseed.systems.work_queue import units
    return {'items': items, 'previews': previews, 'query': query,
            'queue_units': units(getattr(sim.state, 'player_work_queue', ())),
            'active_session': session, 'result': deepcopy(result or {}),
            'skill_level': level, 'skill_xp': int(getattr(sim.state, 'player_salvaging_xp', 0)),
            'skill_threshold': sim.salvaging.skill_threshold(level),
            'output_names': {iid: ctx.registry.items[iid].name for iid in (result or {}).get('outputs', {}) if iid in ctx.registry.items}}


def run_salvage_panel(ctx, term, *, browser=None, open_pack=None):
    from worldseed.app import UI_BACK, _live_panel_world_move, _stack_menu

    browser = browser or RouteState('salvaging-panel', 'SALVAGING')
    nav = NavigationStack(browser)
    browser.payload.setdefault('query','')
    status = ''
    result = browser.payload.get('result',{})
    session = ctx.sim.salvaging.session_view()
    selected_item = session['item_id'] if session else browser.payload.get('selection')
    while True:
        route = nav.current
        inv = ctx.entities.get(ctx.player_id, Inventory)
        data = salvage_panel_data(ctx, inv, query=route.payload['query'], result=result)
        data['keep_groups'] = salvage_orders.kept(route.payload)
        rows = [(iid, row['name']) for iid, row in data['items'].items()]
        if not rows:
            rows = [('__empty__', 'No salvageable items in your pack')]
        ids = [key for key, _ in rows]
        if selected_item in ids:
            route.selected = ids.index(selected_item)
        route.selected = max(0, min(route.selected, len(rows) - 1))
        choice = _stack_menu(term, nav, rows, subtitle=status,
                             presentation='salvaging_unified', presentation_data=data)
        selected_item = rows[route.selected][0]
        status = ''
        browser.payload.update(selection=selected_item, result=result)
        if choice is None:
            return UI_BACK
        if choice=='UI_ACTION:open_inventory':
            if open_pack is not None and not open_pack():
                return UI_BACK
            continue
        if choice == '__BACK__':
            continue
        if choice.startswith('UI_ACTION:tab:'):
            if choice != 'UI_ACTION:tab:salvaging':
                return choice
            continue
        moved = _live_panel_world_move(ctx, term, choice)
        if moved is not None:
            status = moved
            continue
        if choice.startswith('UI_ACTION:queue:'):
            from worldseed.ui.work_queue import handle
            before = ctx.sim.state.salvaging_attempts
            status = handle(ctx.sim, term, route, choice, selected_item, salvage=True)
            if ctx.sim.state.salvaging_attempts > before and ctx.sim.state.player_salvage_log:
                result = deepcopy(ctx.sim.state.player_salvage_log[-1])
            continue
        if choice.startswith("UI_ACTION:keepgroup:"):
            group = choice.split(":")[-1]
            if group in salvage_orders.GROUPS:
                groups = salvage_orders.kept(route.payload)
                groups.symmetric_difference_update((group,))
                route.payload["keep_groups"] = tuple(sorted(groups))
                status = "Keep during bulk salvage  ·  " + (", ".join(sorted(groups)) or "No filters")
            continue
        if choice in ("UI_ACTION:salvage:filter", "UI_ACTION:salvage:all"):
            before = ctx.sim.state.salvaging_attempts
            status = salvage_orders.bulk(ctx, term, nav, edit=choice.endswith(":filter"))
            if ctx.sim.state.salvaging_attempts > before:
                result = deepcopy(ctx.sim.state.player_salvage_log[-1])
            continue
        if choice == 'UI_ACTION:search':
            nav.push(RouteState('salvaging-search', 'SALVAGING // SEARCH'))
            value = prompt_text(term, nav.current.title, 'Item name (blank shows all):',
                                default=route.payload['query'], max_len=48)
            nav.pop()
            if value is not None:
                route.payload['query'] = value
                route.selected = 0
                route.scroll = 0
                selected_item = None
            continue
        if choice in data['items']:
            # Explicit selection previews the item, without opening another
            # screen or consuming it. Begin remains a labelled player action.
            selected_item = choice
            continue
        if choice == 'UI_ACTION:salvage:begin':
            session = data.get("active_session")
            status = salvage_orders.single(ctx, term, nav,
                                           session["item_id"] if session else selected_item,
                                           finish=bool(session))
            if ctx.sim.state.player_salvage_log:
                result = deepcopy(ctx.sim.state.player_salvage_log[-1])


class SalvagePanelMixin:
    """Item grid plus an independently scrollable material preview and orders."""

    def _salvage_browser_geometry(self, *, active=False, tabletop=False):
        state = self._floating_panel_state('crafting')
        x, y, w, h = (state[key] for key in ('x', 'y', 'w', 'h'))
        body = self.pg.Rect(x + 16, y + 122, w - 32, max(1, h - 170))
        grid_w = max(1, int(body.width * .48))
        grid = self.pg.Rect(body.x, body.y, grid_w, body.height)
        right = self.pg.Rect(grid.right + 12, body.y, body.width - grid_w - 12, body.height)
        columns = max(1, (grid.width - 40) // 112)
        capacity = columns * max(1, (grid.height - 54) // 124)
        game_h = 160
        game = self.pg.Rect(right.x, right.bottom - game_h, right.width, game_h)
        detail = self.pg.Rect(right.x, right.y, right.width, max(1, right.height - game_h - 8))
        return {'grid': grid, 'right': right, 'detail': detail, 'game': game,
                'columns': columns, 'capacity': capacity}

    def _salvage_material_lines(self, preview, result, *, active=False):
        th = self._theme
        lines = []
        if preview:
            if not active:
                lines.extend([('item', preview['item_id'], preview.get('name', ''), th['text']),
                              ('text', f"{preview.get('count', 0)} carried · {preview.get('minutes', 0)} min · Difficulty {preview.get('difficulty', 0)}", th['muted']),
                              ('text', 'RECOVERABLE COMPONENTS', th['accent'])])
            for group in ('guaranteed', 'rare'):
                for part in preview.get(group, ()):
                    low, high = part.get('min', 1), part.get('max', 1)
                    count = str(low) if low == high else f'{low}–{high}'
                    chance = f" · Rare base {part.get('chance_percent', 0)}%" if group == 'rare' else ' · Guaranteed'
                    lines.append(('item', part['item_id'], f"{part['name']} ×{count}{chance}", th['good'] if group == 'guaranteed' else th['accent']))
                    if part.get('relevance', 0):
                        lines.append(('text', f"Tell-Tale Marks: {part['relevance']} learned design(s) use this material.", th['good']))
                    if part.get('description'):
                        lines.append(('text', part['description'], th['muted']))
                    uses = part.get('uses', ())
                    lines.append(('text', 'Learned uses: ' + (', '.join(uses) if uses else 'Experiment with recovered parts to learn techniques.'), th['muted']))
            if preview.get('description'):
                lines.extend([('text', 'ABOUT THE SOURCE', th['accent']),
                              ('text', preview['description'], th['text'])])
            for quality, need in preview.get('tools', {}).items():
                lines.append(('text', f"Tool: {quality.replace('_', ' ').title()} {need}+", th['muted']))
        else:
            lines.append(('text', 'Carry a salvageable find to preview its reusable components here.', th['muted']))
        if result:
            recovered = [('text', 'LAST RECOVERY · ' + result.get('name', ''), th['accent'])]
            for iid, count in result.get('outputs', {}).items():
                name = getattr(self, '_salvage_output_names', {}).get(iid, iid)
                suffix = ' · Rare' if iid in result.get('rare_outputs', {}) else ''
                recovered.append(('item', iid, f'{name} ×{count}{suffix}', th['good']))
            return recovered + [('text', 'NEXT SOURCE', th['accent'])] + lines
        return lines

    def _present_salvaging_unified(self, title, rows, selected, *, subtitle='', breadcrumb='',
                                   footer='', page_start=0, total=None, data=None):
        data = data or {}
        pg, screen, th = self.pg, self.screen, self._theme
        x, y, w, h, cx, cy, cw = self._workbench_shell('Salvaging', 'salvaging')
        from worldseed.ui.work_queue import controls
        step = min(105, max(34, (cw-178)//len(salvage_orders.GROUPS)))
        start = cx+cw-step*len(salvage_orders.GROUPS)
        for i,(group,icon) in enumerate(salvage_orders.GROUPS.items()):
            box = pg.Rect(start+i*step,y+88,step-3,27)
            keep = group in data.get('keep_groups', ('Books',))
            token = 'UI_ACTION:keepgroup:'+group
            self._button(box, '', token, prominent=keep)
            self._draw_item_icon(icon,pg.Rect(box.x+3,box.y+1,24,24))
            if step >= 77:
                self._panel_text(group,(box.x+29,box.y+3,box.w-30,21),
                                 color=th['accent'] if keep else th['muted'],max_lines=1)
        self._button((cx + cw - 104, cy, 104, 30), 'SEARCH', 'UI_ACTION:search')
        label = f"Salvaging Lv {data.get('skill_level', 0)} · XP {data.get('skill_xp', 0)}/{data.get('skill_threshold', 24)}"
        if data.get('query'):
            label += ' · Search: ' + data['query']
        self._panel_text(label, (cx, y + 91, start-cx-4, 22), color=th['accent'], max_lines=1)
        geo = self._salvage_browser_geometry()
        grid, detail, game = geo['grid'], geo['detail'], geo['game']
        for rect in (grid, detail, game):
            self._panel_surface(rect)
        self._panel_text('CARRIED FINDS', (grid.x + 12, grid.y + 10, grid.width - 24, 22), color=th['muted'])
        items = data.get('items', {})
        chosen = data.get('selected_key')
        if chosen is None and 0 <= selected < len(rows):
            chosen = getattr(rows[selected], 'key', '')
        columns = geo['columns']
        card_w = (grid.width - 40 - 8 * (columns - 1)) // columns
        for index, row in enumerate(rows[:geo['capacity']]):
            iid = getattr(row, 'key', '')
            if iid == '__empty__':
                self._panel_text('No matching finds.' if data.get('query') else 'No salvageable items in your pack.',
                                 (grid.x+12, grid.y+42, grid.width-30, 64), color=th['muted'])
                continue
            item = items.get(iid, {})
            rect = pg.Rect(grid.x + 10 + (index % columns) * (card_w + 8),
                           grid.y + 36 + (index // columns) * 124, card_w, 116)
            active, hovered = iid == chosen, rect.collidepoint(self._last_mouse)
            pg.draw.rect(screen, (48, 48, 36) if active else (34, 43, 44) if hovered else th['panel2'], rect, border_radius=6)
            pg.draw.rect(screen, th['accent'] if active else th['edge_hi'] if hovered else th['edge'], rect, 2 if active else 1, border_radius=6)
            self._panel_item_icon(iid, pg.Rect(rect.centerx - 29, rect.y + 5, 58, 58))
            self._panel_text('×' + str(item.get('count', 0)), (rect.right - 39, rect.y + 6, 34, 18), color=th['accent'], max_lines=1)
            self._panel_text(item.get('name', getattr(row, 'label', iid)), (rect.x + 7, rect.y + 66, rect.width - 14, 36), max_lines=2)
            self._ui_target(rect, f'UI_SELECT:{index}')
        count = len(rows) if total is None else total
        self._panel_scrollbar((grid.right - 24, grid.y + 35, 18, max(50, grid.height - 62)), page_start, geo['capacity'], count)
        self._panel_text(f'{page_start + 1}–{page_start + len(rows)} / {count}' if items else '0 carried finds',
                         (grid.x + 12, grid.bottom - 23, grid.width - 42, 20), color=th['muted'])
        preview = data.get('previews', {}).get(chosen, {})
        result = data.get('result', {})
        self._salvage_output_names = data.get('output_names', {})
        lines = self._salvage_material_lines(preview, result)
        controls(self, detail, data, rows, selected, salvage=True)
        self._panel_detail('salvage:' + str(chosen), detail.inflate(-24, -20), lines)
        session = data.get("active_session")
        if session:
            title = "RESERVED SALVAGE"
            summary = session["name"] + " is already paid for. Finish to collect its parts."
        elif result:
            title = "RECOVERY COMPLETE"
            summary = f"Quality {result.get('score',0)}/100   +{result.get('xp_gained',0)} XP. Parts are in your pack."
        else:
            title = "SALVAGE"
            summary = "Salvage all follows your search and filters. Review the list before you dismantle."
        if not session and preview and not preview.get("quick_can_start"):
            summary = preview.get("quick_reason") or preview.get("reason") or summary
        self._panel_text(title, (game.x + 12, game.y + 12, game.w - 24, 22), color=th['accent'])
        self._panel_text(summary, (game.x + 12, game.y + 40, game.w - 24, 68), color=th['muted'],max_lines=3)
        half=(game.width-30)//2
        self._button((game.x+12, game.bottom-45, half, 32), "Finish [B]" if session else "Salvage [B]",
                     "UI_ACTION:salvage:begin", enabled=bool(session or preview.get("quick_can_start")))
        self._button((game.x+18+half, game.bottom-45, half, 32), "Salvage all [G]",
                     "UI_ACTION:salvage:all", enabled=bool(items and not session))
        self._draw_floating_footer(x, y, w, h, subtitle or "Lit icons keep categories   /   F bulk filters   /   Esc returns")
        self._draw_crafting_tab_tooltip()
        pg.display.flip()
        self.clock.tick(120)

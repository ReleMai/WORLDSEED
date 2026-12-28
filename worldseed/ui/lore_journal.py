"""Journal navigation. Only explicit authoring commands change the journal."""
from worldseed.systems.field_journal import MAX_NOTES, MAX_TEXT, MAX_WRITTEN
from .atlas_map import open_atlas
from .lore_book import draw_book, draw_editor
from .lore_entries import SECTIONS, reading_list, refresh_notes
from .session import RouteState


def _edit(term, nav, journal, minute, note=None):
    writing = note is None
    editor = nav.push(RouteState('write-note' if writing else 'remove-note',
        'Write a note' if writing else 'Delete note', payload={'text':'' if writing else note['text']}))
    try:
        while True:
            draw_editor(term, editor)
            key = term.read_key()
            value = editor.payload['text']
            if key=='ESC':
                return False
            if key=='BOOK:confirm' or (writing and key in ('\r','\n')):
                if not writing:
                    journal.remove(note)
                    return True
                if value.strip():
                    title = ' '.join(value.split()[:3])[:32]
                    return journal.write(title, value.strip(), minute) is not None
            elif writing and key in ('BACKSPACE','\b','\x7f'):
                editor.payload['text'] = value[:-1]
            elif writing and len(key)==1 and key.isprintable() and len(value)<MAX_WRITTEN:
                editor.payload['text'] = value+key
    finally:
        term._set_input_mode('ui')
        nav.back()


def _choose_tab(route, tab):
    data = route.payload
    data['saved'][data['tab']] = route.selected, route.scroll
    route.selected,route.scroll = data['saved'].get(tab,(0,0))
    data['tab'] = tab


def open_journal(term, sim, nav, *, ctx=None):
    pages = reading_list(sim)
    journal = sim.state.field_journal
    route = nav.push(RouteState('journal','Lore journal',payload={'tab':SECTIONS[0],'saved':{}}))
    try:
        while True:
            data = route.payload
            rows = pages[data['tab']]
            route.selected = max(0,min(len(rows)-1,route.selected))
            entry = rows[route.selected] if rows else None
            draw_book(term,route,rows,journal.bookmarks)
            key = term.read_key()
            if key=='ESC':
                return
            if key in ('UI_REDRAW','RESIZE'):
                continue
            data['notice'] = ''
            if key.startswith('BOOK:tab:'):
                tab = key.split(':',2)[2]
                if tab in pages:
                    _choose_tab(route,tab)
                continue
            if key in ('LEFT','RIGHT','\t'):
                idx = SECTIONS.index(data['tab']) + (-1 if key=='LEFT' else 1)
                _choose_tab(route,SECTIONS[idx%len(SECTIONS)])
                continue
            if key in ('PGUP','PGDN'):
                reading = data['last_page'] and data['reading_box'].collidepoint(term._last_mouse)
                key = (('BOOK:earlier' if reading else 'BOOK:prev') if key=='PGUP' else
                       ('BOOK:later' if reading else 'BOOK:next'))
            if key in ('BOOK:earlier','BOOK:later'):
                route.scroll = max(0,min(data['last_page'],route.scroll+(1 if key=='BOOK:later' else -1)))
                continue
            if key.startswith('BOOK:row:'):
                route.selected = int(key.split(':')[-1])
                route.scroll = 0
                continue
            steps = {'UP':-1,'DOWN':1,'BOOK:prev':-data['capacity'],'BOOK:next':data['capacity'],
                     'HOME':-len(rows),'END':len(rows)}
            if key in steps:
                route.selected += steps[key]
                route.scroll = 0
                continue

            note = next((n for n in journal.notes if entry and n['uid']==entry.key),None)
            if key=='BOOK:new':
                if len(journal.notes)>=MAX_NOTES:
                    data['notice'] = 'Delete a note to make room.'
                elif _edit(term,nav,journal,sim.state.clock_minute):
                    _choose_tab(route,'Notes')
                    route.selected = route.scroll = 0
                    data['notice'] = 'Note saved. Choose Attach to place it on the map.'
            elif not entry:
                continue
            elif key in ('BOOK:go','\r','\n') and data['tab']=='Bookmarks':
                for section,entries in pages.items():
                    if section!='Bookmarks' and entry in entries:
                        _choose_tab(route,section)
                        route.selected, route.scroll = entries.index(entry), 0
                        break
                continue
            elif ctx and key in ('BOOK:report','\r','\n') and entry.key.startswith('report:'):
                from worldseed.app import _world_ledger, _stack_view, _console_view_text, screen_width
                report = entry.key.split(':',1)[1]
                if report == 'ledger':
                    _world_ledger(ctx,term,nav)
                else:
                    nav.push(RouteState(report,entry.title))
                    _stack_view(term,nav,_console_view_text(ctx,report,screen_width(term.size()[0],118)))
            elif key=='BOOK:remove' and note:
                if _edit(term,nav,journal,sim.state.clock_minute,note):
                    data['notice'] = 'Note removed.'
                    route.scroll = 0
            elif key=='BOOK:mark':
                data['notice'] = journal.toggle(entry.key)
                if data['tab']=='Bookmarks':
                    route.scroll = 0
            elif key=='BOOK:view' and entry.point:
                open_atlas(term,sim,nav,point=entry.point,selected=entry.key if note else '')
            elif key=='BOOK:attach':
                if not note and len(journal.notes)>=MAX_NOTES:
                    data['notice'] = 'Delete a note to make room.'
                    continue
                if not note and len(entry.text)>MAX_TEXT:
                    data['notice'] = 'This entry is too long. Write a shorter note to attach.'
                    continue
                point = open_atlas(term,sim,nav,placing=True,point=entry.point)
                if point is None:
                    continue
                if note:
                    note['point'] = list(point)
                else:
                    journal.write(entry.title,entry.text,sim.state.clock_minute,point)
                    _choose_tab(route,'Notes')
                    route.selected = route.scroll = 0
                data['notice'] = f'Note pinned at {point[0]}, {point[1]}.'
            else:
                continue
            refresh_notes(pages,journal)
    finally:
        nav.back()
        term._current_presentation = ''

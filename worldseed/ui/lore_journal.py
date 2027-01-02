"""Journal navigation. Only explicit authoring commands change the journal."""
from worldseed.systems.field_journal import MAX_NOTES, MAX_TEXT, MAX_WRITTEN
from .atlas_map import open_atlas
from .lore_book import draw_book, draw_editor
from .lore_entries import CHAPTERS, SECTIONS, chapter, reading_list, refresh_notes
from .page_sound import turn
from .session import RouteState
from .journal_pages import read_more, turn_index


def _edit(term, nav, journal, minute, note=None):
    term._folio_next_frame = 0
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
            if key in ('BOOK:earlier','BOOK:later','PGUP','PGDN'):
                step=1 if key in ('BOOK:later','PGDN') else -1
                editor.scroll=max(0,min(editor.payload['last_page'],editor.scroll+step))
                continue
            if key=='BOOK:confirm' or (writing and key in ('\r','\n')):
                if not writing:
                    journal.remove(note)
                    return True
                if value.strip():
                    title = ' '.join(value.split()[:3])[:32]
                    return journal.write(title, value.strip(), minute) is not None
            elif writing and key in ('BACKSPACE','\b','\x7f'):
                editor.scroll = 0
                editor.payload['text'] = value[:-1]
            elif writing and len(key)==1 and key.isprintable() and len(value)<MAX_WRITTEN:
                editor.scroll = 0
                editor.payload['text'] = value+key
    finally:
        term._set_input_mode('ui')
        nav.back()


def _choose_tab(route, tab):
    data = route.payload
    data['saved'][data['tab']] = route.selected, route.scroll
    route.selected,route.scroll = data['saved'].get(tab,(0,0))
    data['tab'] = tab
    data.setdefault('sections', {})[chapter(tab)] = tab


def open_journal(term, sim, nav, *, ctx=None):
    from functools import lru_cache
    from worldseed.presentation.portraits import npc_portrait

    @lru_cache(maxsize=64)
    def likeness(uid):
        person = sim.state.npcs.get(uid)
        return npc_portrait(sim,person) if person and uid in sim.state.introduced_npcs else None

    pages = reading_list(sim)
    journal = sim.state.field_journal
    route = nav.push(RouteState('journal','Lore journal',
                                payload={'tab':SECTIONS[0],'saved':{},'likeness':likeness,
                                         'banners':sim.state.factions,'people':sim.state.npcs}))
    previous = None
    try:
        while True:
            data = route.payload
            rows = pages[data['tab']]
            route.selected = max(0,min(len(rows)-1,route.selected))
            entry = rows[route.selected] if rows else None
            data['counts'] = {key: len(entries) for key, entries in pages.items()}
            draw_book(term,route,rows,journal.bookmarks)
            current = data['tab'], route.selected, route.scroll
            if previous != current:
                turn(term)
                previous = current
            key = term.read_key()
            if key=='ESC':
                return
            if key in ('UI_REDRAW','RESIZE'):
                continue
            data['notice'] = ''
            if key.startswith('BOOK:tab:') or key in ('LEFT','RIGHT'):
                if key in ('LEFT','RIGHT'):
                    idx = tuple(CHAPTERS).index(chapter(data['tab'])) + (-1 if key=='LEFT' else 1)
                    tab = tuple(CHAPTERS)[idx % len(CHAPTERS)]
                else:
                    tab = key.split(':',2)[2]
                if tab in CHAPTERS:
                    tab = data.get('sections',{}).get(tab, CHAPTERS[tab][0])
                if tab in pages:
                    _choose_tab(route,tab)
                continue
            if key == '\t':
                idx = SECTIONS.index(data['tab']) + 1
                _choose_tab(route,SECTIONS[idx%len(SECTIONS)])
                continue
            if turn_index(term,route,rows,key):
                continue

            note = next((n for n in journal.notes if entry and n['uid']==entry.key),None)
            if key=='BOOK:new' and data['tab']=='Notes':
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
            elif key in ('BOOK:report','\r','\n'):
                tab = read_more(term,ctx,sim,nav,entry)
                if tab in CHAPTERS:
                    _choose_tab(route,data.get('sections',{}).get(tab,CHAPTERS[tab][0]))
                continue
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
        term._folio_next_frame = 0

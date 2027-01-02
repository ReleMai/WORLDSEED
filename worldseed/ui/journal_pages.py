"""Child pages of the journal. Reports and the ledger never leave the binding."""
from .book_spread import draw_reader
from .lore_book import draw_book, page_motion
from .lore_entries import Entry
from .session import RouteState
from .page_sound import turn


def turn_index(term,route,rows,key):
    """Shared index and right-hand leaf navigation, including scroll-wheel focus."""
    data=route.payload
    if key in ('PGUP','PGDN'):
        reading=data['last_page'] and data['reading_box'].collidepoint(term._last_mouse)
        key=(('BOOK:earlier' if reading else 'BOOK:prev') if key=='PGUP' else
             ('BOOK:later' if reading else 'BOOK:next'))
    if key in ('BOOK:earlier','BOOK:later'):
        route.scroll=max(0,min(data['last_page'],route.scroll+(1 if key=='BOOK:later' else -1)))
        return True
    if key.startswith('BOOK:row:'):
        route.selected=int(key.split(':')[-1])
        route.scroll=0
        return True
    steps={'UP':-1,'DOWN':1,'BOOK:prev':-data['capacity'],'BOOK:next':data['capacity'],
           'HOME':-len(rows),'END':len(rows)}
    if key in steps:
        route.selected+=steps[key]
        route.scroll=0
        return True
    return False


def _open_page(nav, route):
    parent = nav.current.payload
    route.payload.update(binding=parent.get("binding", {}), depth=parent.get("depth", 0) + 1)
    return nav.push(route)


def _full_text(term,nav,title,text,subtitle):
    route=_open_page(nav,RouteState('journal-page',title))
    previous=None
    try:
        while True:
            last=draw_reader(term,title,text,route.scroll,subtitle=subtitle,back="BOOK:return")
            route.scroll=min(route.scroll,last)
            page_motion(term, route, term._live_bounds)
            if route.scroll!=previous:
                turn(term)
                previous=route.scroll
            term.pg.display.flip()
            key=term.read_key()
            if key in ('ESC','BOOK:return'):
                return
            if key in ('PGUP','UP','LEFT','BOOK:earlier'):
                route.scroll=max(0,route.scroll-1)
            elif key in ('PGDN','DOWN','RIGHT','BOOK:later'):
                route.scroll=min(last,route.scroll+1)
            elif key in ('HOME','END'):
                route.scroll=last if key=='END' else 0
    finally:
        nav.back()


def _ledger(term,sim,nav,category='categories'):
    from worldseed.app import _ledger_counts, _ledger_detail, _ledger_rows
    if category=='categories':
        subjects={
            'people':'Family, relationships and memories',
            'factions':'Rulers, wars, claims and relations',
            'routes':'Waypoints, hazards and markets',
            'artifacts':'Components, condition and provenance',
            'books':'Authors, language and ownership',
            'sites':'Locks, occupants and timelines',
            'events':'People, causes and consequences',
            'graves':'Burial places and the people remembered there',
            'outbreaks':'Illness, cases and local responses',
        }
        rows=[Entry(name,name.title(),f'{count} known record'+('s' if count!=1 else ''),subjects[name])
              for name,count in _ledger_counts(sim).items()]
        title='World ledger'
    else:
        title=category.title()
        rows=[Entry(uid,label.partition(' | ')[0],title,label.replace(' | ','\n'))
              for uid,label in _ledger_rows(sim,category)]
    route=_open_page(nav,RouteState('journal-ledger:'+category,title,payload={'tab':title,'ledger':category}))
    previous=None
    try:
        while True:
            route.selected=max(0,min(len(rows)-1,route.selected))
            draw_book(term,route,rows,())
            if previous!=(route.selected,route.scroll):
                turn(term)
                previous=route.selected,route.scroll
            key=term.read_key()
            if key=='ESC':
                return
            if turn_index(term,route,rows,key):
                continue
            if rows and key in ('BOOK:report','\r','\n'):
                entry=rows[route.selected]
                if category=='categories':
                    _ledger(term,sim,nav,entry.key)
                else:
                    body=_ledger_detail(sim,category,entry.key,None)
                    _full_text(term,nav,entry.title,body,title)
    finally:
        nav.back()


def _group(term,nav,entry):
    """A vocabulary or one speaker's exchanges, with its own index and leaf."""
    rows=entry.children
    parent=nav.current.payload["tab"]
    route=_open_page(nav,RouteState("journal-group",entry.title,payload={"tab":entry.title,"group":parent}))
    previous=None
    try:
        while True:
            route.selected=max(0,min(len(rows)-1,route.selected))
            draw_book(term,route,rows,())
            current=route.selected,route.scroll
            if previous!=current:
                turn(term)
                previous=current
            key=term.read_key()
            if key=="ESC":
                return
            if key.startswith("BOOK:tab:"):
                return key.split(":",2)[-1]
            if turn_index(term,route,rows,key):
                continue
            if key in ("BOOK:report","\r","\n"):
                row=rows[route.selected]
                _full_text(term,nav,row.title,row.text,row.kind)
    finally:
        nav.back()


def read_more(term,ctx,sim,nav,entry):
    if entry.children:
        return _group(term,nav,entry)
    elif entry.key=='report:ledger':
        _ledger(term,sim,nav)
    elif entry.key.startswith('report:') and ctx:
        from worldseed.app import _console_view_text
        report=entry.key.split(':',1)[1]
        _full_text(term,nav,entry.title,_console_view_text(ctx,report,None),'Field journal')
    else:
        _full_text(term,nav,entry.title,entry.text,entry.kind)

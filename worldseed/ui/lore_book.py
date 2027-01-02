"""A two-page journal with indexed linen tabs, vellum and a ribbon bookmark."""
from .field_style import face, diamond
from .lore_entries import CHAPTERS, chapter
from .field_plates import field_plate, subject
from .skill_binding import spread as bound_spread
from worldseed.systems.field_journal import MAX_WRITTEN

from .book_spread import PAPER, INK, FAINT, RULE, RED, TEAL, open_spread, _button, _rule, _label
from .book_spread import landscape, paragraphs, typeset

EMPTY = {
    'Quests':'Visit a town board or offer to help someone. Accepted work and past rewards appear here.',
    'Places':'Walk the roads or ask someone for directions. Reports are kept apart from places you have visited.',
    'People':'Introduce yourself to travelers to learn their names and stories.',
    'Conversations':'Introduce yourself and ask a question to record the answer here.',
    'History':'Learn of the past through witnesses, old texts and sites.',
    'Wildlife':'Look for tracks and wildlife. The map records where you saw an animal last.',
    'Notes':'Choose New note to record a thought. You can attach it to any explored map cell.',
    'Bookmarks':'Choose Bookmark on any page to keep its place here.'
}


def _sections(term, page, data, y):
    names = CHAPTERS[chapter(data['tab'])]
    if len(names) == 1:
        return y
    columns = 2 if page.h < 335 or len(names) > 4 else 1
    width = page.w // columns
    row_count = (len(names)+columns-1) // columns
    pitch = max(20, min(42, (page.bottom - y - 100) // row_count))
    for i, name in enumerate(names):
        active = data['tab'] == name
        rect = term.pg.Rect(page.left + i % columns * width, y + i // columns * pitch, width-3, pitch-2)
        if active or rect.collidepoint(term._last_mouse):
            term.pg.draw.rect(term.screen, TEAL if active else (233,210,168), rect, border_radius=3)
        color = PAPER if active else INK
        size = 12 if width < 155 else 16
        caption = 'Field notes' if name=='Notes' else name
        compact = width<130
        _label(term,caption,(rect.x+5,rect.centery),size,color,rect.w-(9 if compact else 34),bold=active)
        count = data.get('counts',{}).get(name,0)
        if not compact:
            _label(term,f'{count:02}',(rect.right-15,rect.centery),size-1,color,28,center=True)
        term._ui_target(rect,'BOOK:tab:'+name)
    y += row_count * pitch
    _rule(term,page,y+4)
    return y+12


def _likeness(term,route,entry,rect):
    """Resolve only visible index rows from the portrait used in conversation."""
    if not entry.speaker or not route.payload.get('likeness'):
        return False
    spec=route.payload['likeness'](entry.speaker)
    if not spec:
        return False
    from worldseed.presentation.portraits import PortraitComposer
    composer=getattr(term,'_portrait_composer',None)
    if composer is None:
        composer=term._portrait_composer=PortraitComposer(max_entries=96,conversation=True)
    term.pg.draw.rect(term.screen,TEAL,rect.inflate(4,4),border_radius=4)
    term.screen.blit(composer.render(spec,size=rect.w),rect.topleft)
    term.pg.draw.rect(term.screen,RULE,rect.inflate(2,2),1,border_radius=3)
    return True


def _index(term, route, page, rows, marks):
    pg = term.pg
    small = page.w < 315
    y = page.top
    nested = route.payload.get('ledger') or route.payload.get('group')
    tab = route.payload['tab']
    heading = tab if nested else chapter(tab)
    _label(term,heading,(page.centerx,y+15),21 if small else 26,TEAL,page.w,
           display=True,center=True)
    _rule(term,page,y+38)
    y += 49
    if not nested:
        y = _sections(term,page,route.payload,y)
    pitch = 43 if small or page.height<425 else 53
    count = max(1,(page.bottom-y-44)//pitch)
    route.payload['capacity'] = count
    start = route.selected//count*count
    for i,entry in enumerate(rows[start:start+count]):
        rect = pg.Rect(page.x,y+i*pitch,page.w,pitch-3)
        if start+i==route.selected or rect.collidepoint(term._last_mouse):
            pg.draw.rect(term.screen,(226,199,150),rect,border_radius=5)
            if start+i==route.selected:
                pg.draw.line(term.screen,TEAL,(rect.x,rect.y+2),(rect.x,rect.bottom-2),3)
        if entry.key in marks:
            diamond(pg,term.screen,rect.right-10,rect.centery,5,RED)
        side = rect.h-10
        offset = side+8 if _likeness(term,route,entry,pg.Rect(rect.x+8,rect.y+5,side,side)) else 0
        _label(term,entry.title,(rect.x+9+offset,rect.centery-8),14 if small else 16,INK,rect.w-28-offset,bold=True)
        _label(term,entry.kind,(rect.x+9+offset,rect.centery+10),12 if small else 14,FAINT,rect.w-28-offset)
        term._ui_target(rect,'BOOK:row:'+str(start+i))
    total = max(1,(len(rows)+count-1)//count)
    footer = page.bottom-17
    if start:
        _button(term,pg.Rect(page.x,footer-14,30,28),'BOOK:prev','<')
    if start+count<len(rows):
        _button(term,pg.Rect(page.right-30,footer-14,30,28),'BOOK:next','>')
    _label(term,f'{start//count+1}  /  {total}',(page.centerx,footer),14,FAINT,center=True)
    last=y+min(count,len(rows)-start)*pitch if rows else y+50
    field_plate(term,pg.Rect(page.x,last+8,page.w,footer-last-28),5)
    if not rows:
        _label(term,'No entries yet',(page.centerx,y+28),15,FAINT,page.w,center=True)


def _reading(term, route, page, entry, marks):
    pg, screen = term.pg, term.screen
    tab = route.payload['tab']
    small = page.w < 315 or page.h < 410
    head = 17 if small else 23
    body = 15 if small else 18
    y = page.top

    marked=bool(entry and entry.key in marks)
    if marked:
        x=page.left+11
        pg.draw.polygon(screen,RED,[(x-8,y-24),(x+8,y-24),(x+8,y+22),(x,y+16),(x-8,y+22)])
        diamond(pg,screen,x,y+1,4,PAPER)
    _label(term,entry.kind.upper() if entry else tab.upper(),(page.centerx,y+7),
           12 if small else 14,RED,page.w-52,bold=True,center=True)
    title=entry.title if entry else 'A blank page'
    _label(term,title,(page.centerx,y+34),head,TEAL,page.w,display=True,center=True)
    _rule(term,page,y+55)
    y+=67
    text=entry.text if entry else EMPTY.get(tab,'Your discoveries will appear here.')
    if entry and not text.startswith(title) and face(term,head,display=True).size(title)[0]>page.w:
        text=title+'\n'+text
    actions=page.bottom-32
    data=route.payload
    if entry and page.h >= 310 and not (data.get('ledger') or data.get('group')):
        height = min(184, (page.h-152)//2)
        from . import journal_badges
        if (not journal_badges.draw(term,entry,route,pg.Rect(page.x,y,page.w,height))
                and not _likeness(term,route,entry,pg.Rect(page.centerx-height//2,y,height,height))):
            index = 4 if tab=='Wildlife' else 0 if entry.key=='overview' else subject(entry.kind+' '+entry.title)
            field_plate(term,pg.Rect(page.x,y,page.w,height),index)
        y += height+6
    key=(text,page.size,body,y)
    if data.get('layout')!=key:
        data['leaves']=typeset(term,text,page.w,actions-y-42,body)
        data['layout']=key
    maximum=len(data['leaves'])-1
    data['last_page']=maximum
    route.scroll=min(route.scroll,maximum)
    paragraphs(term,data['leaves'][route.scroll],page.x,y,body)
    if not entry:
        return
    if maximum:
        if route.scroll:
            _button(term,pg.Rect(page.x,actions-37,30,26),'BOOK:earlier','‹')
        if route.scroll<maximum:
            _button(term,pg.Rect(page.right-30,actions-37,30,26),'BOOK:later','›')
        _label(term,f'{route.scroll+1}  /  {maximum+1}',(page.centerx,actions-24),13,FAINT,center=True)
    elif entry.point:
        _label(term,f'{entry.point[0]}, {entry.point[1]}',(page.centerx,actions-20),14,TEAL,center=True)
    if entry.key.startswith('report:'):
        buttons=[('report','Open ledger' if tab=='Ledger' else 'More  ›')]
    elif data.get('group'):
        buttons=[('report','Read in full')]
    elif data.get('ledger'):
        buttons=[('report','Open records' if data['ledger']=='categories' else 'More  ›')]
    elif entry.kind=='Older record':
        buttons=[('mark','Unmark')]
    else:
        browse='Languages' if entry.key=='languages' else 'Read notes' if entry.children else 'More'
        buttons=[('report',browse),('mark','Unmark' if marked else 'Bookmark'),
                 ('attach','Move pin' if entry.point and entry.key.startswith('note:') else 'Attach')]
        if entry.point:
            buttons.append(('view','Map'))
    spacing=4
    width=(page.w-spacing*(len(buttons)-1))//len(buttons)
    for i,(action,caption) in enumerate(buttons):
        if width<80:
            caption={'Bookmark':'Mark','Unmark':'Unmark','Move pin':'Move'}.get(caption,caption)
        _button(term,pg.Rect(page.x+i*(width+spacing),actions,width,32),'BOOK:'+action,caption,main=i==0)


def page_motion(term, route, cover):
    """Keep one clean spread across the journal, its indexes and full reports."""
    from .skill_binding import Turn, turn_frame
    book = route.payload.setdefault("binding", {})
    if getattr(term, "_reduced_motion", False):
        book.clear()
        term._folio_next_frame = 0
        return
    data = route.payload
    stamp = (data.get("depth", 0), route.route_id, data.get("tab"), route.selected, route.scroll)
    old = book.get("leaf")
    if not old or old[0] != stamp or old[1].get_size() != cover.size:
        if old and old[0] != stamp:
            face = old[1]
            # Reports use the whole binding, while the index reserves a tab strip.
            if face.get_size() != cover.size:
                face = term.pg.transform.scale(face, cover.size)
            back = old[0][0] > stamp[0] or (old[0][:3] == stamp[:3] and old[0][3:] > stamp[3:])
            book["turn"] = Turn(face, -1 if back else 1, term.pg.time.get_ticks())
        book["leaf"] = stamp, term.screen.subsurface(cover).copy()
    now = term.pg.time.get_ticks()
    if turn_frame(term, cover, book.get("turn"), now):
        term._folio_next_frame = now + 16
    else:
        book.pop("turn", None)
        term._folio_next_frame = 0


def draw_book(term,route,rows,marks):
    pg=term.pg
    data=route.payload
    tab=data['tab']
    ledger=data.get('ledger')
    if ledger:
        cover,index,details=open_spread(term)
    else:
        # Parchment layout keeps the illustrated index under the right hand.
        active = chapter(data.get('group') or tab)
        cover,details,index=bound_spread(term,active,tuple(CHAPTERS),journal=True)
    entry=rows[route.selected] if rows else None
    commands=[]
    if ledger:
        commands.append(('ESC','‹  Journal' if ledger=='categories' else '‹  Categories'))
    if data.get('group'):
        commands.append(('ESC','‹  '+data['group']))
    if tab=='Notes':
        commands.append(('BOOK:new','New note'))
        if entry:
            commands.append(('BOOK:remove','Delete note'))
    if tab=='Bookmarks' and entry and entry.kind!='Older record':
        commands.append(('BOOK:go','Go to page'))
    if commands:
        button_width=(index.w-5*(len(commands)-1))//len(commands)
        for i,(token,caption) in enumerate(commands):
            _button(term,pg.Rect(index.x+i*(button_width+5),index.bottom-32,button_width,32),token,caption,main=i==0)
        index.h-=41
    notice=data.get('notice')
    if notice:
        lines=term._wrap_pixel_text(notice,face(term,14),index.w)
        index.h-=len(lines)*18+5
        for i,line in enumerate(lines):
            _label(term,line,(index.centerx,index.bottom+10+18*i),14,RED,index.w,center=True)
    _index(term,route,index,rows,marks)
    _reading(term,route,details,entry,marks)
    data['reading_box']=details
    page_motion(term, route, cover)
    pg.display.flip()


def draw_editor(term,route):
    writing=route.route_id=='write-note'
    pg=term.pg
    _,left,right=open_spread(term,writing=writing)
    for box,label in ((left,'Field notes'),(right,'New note' if writing else 'Delete this note?')):
        _label(term,label,(box.centerx,box.y+17),20,TEAL,box.w-25,display=True,center=True)
        _rule(term,box,box.y+43)
    draft=route.payload['text']
    font=face(term,16)
    prompt=('Enter saves your note. You can attach a map pin from the Notes page.' if writing else
            'Deleting this note will also remove its bookmark and map pin.')
    for i,line in enumerate(term._wrap_pixel_text(prompt,font,left.w)):
        term.screen.blit(font.render(line,True,INK),(left.x,left.y+65+i*22))
    landscape(term,pg.Rect(left.x,left.y+151,left.w,left.h-199))
    lines=term._wrap_pixel_text(draft+('|' if writing else ''),font,right.w)
    count=max(1,(right.h-113)//25)
    route.payload['last_page']=max(0,(len(lines)-1)//count)
    route.scroll=min(route.scroll,route.payload['last_page'])
    end=len(lines)-route.scroll*count if writing else min(len(lines),(route.scroll+1)*count)
    for i in range(count):
        dy=right.y+55+i*25
        pg.draw.line(term.screen,RULE,(right.x,dy+21),(right.right,dy+21))
    shown=lines[max(0,end-count):end] if writing else lines[route.scroll*count:end]
    for i,line in enumerate(shown):
        term.screen.blit(font.render(line,True,INK),(right.x,right.y+55+i*25))
    if route.payload['last_page']:
        if route.scroll:
            _button(term,pg.Rect(left.x,left.bottom-76,70,26),'BOOK:earlier','Newer' if writing else 'Earlier')
        if route.scroll<route.payload['last_page']:
            _button(term,pg.Rect(left.right-70,left.bottom-76,70,26),'BOOK:later','Earlier' if writing else 'Later')
    _button(term,pg.Rect(left.x,left.bottom-32,104,32),'ESC','Cancel')
    if writing:
        _label(term,f'{len(draft)} / {MAX_WRITTEN}',(right.x,right.bottom-16),14,FAINT,right.w-119)
    if draft.strip():
        _button(term,pg.Rect(right.right-108,right.bottom-32,108,32),'BOOK:confirm',
                'Save note' if writing else 'Delete',main=writing)
    pg.display.flip()

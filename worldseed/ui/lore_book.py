"""A two-page journal with indexed linen tabs, vellum and a ribbon bookmark."""
from .field_style import face, diamond
from .lore_entries import SECTIONS
from worldseed.systems.field_journal import MAX_WRITTEN

PAPER = (244,227,187)
INK = (60,43,33)
FAINT = (120,89,59)
RULE = (181,148,100)
RED = (151,59,44)
TEAL = (36,83,76)
TABS = (TEAL,(145,71,46),(67,94,109),(101,92,51),(91,71,98),
        (120,77,44),(57,99,62),(47,99,105),RED)
EMPTY = {
    'Quests':'Visit a town board or offer to help someone. Accepted work and past rewards appear here.',
    'Places':'Walk the roads or ask someone for directions. Reports are kept apart from places you have visited.',
    'People':'Introduce yourself to travelers to learn their names and stories.',
    'History':'Learn of the past through witnesses, old texts and sites.',
    'Wildlife':'Look for tracks and wildlife. The map records where you saw an animal last.',
    'Notes':'Choose Write note to record a thought. You can attach it to any explored map cell.',
    'Bookmarks':'Choose Bookmark on any page to keep its place here.'
}


def _binding(term, size):
    """Cache a single open spread. Reflow after a window resize."""
    if getattr(term,'_book_surface',None) is not None and term._book_surface.get_size()==size:
        return term._book_surface
    pg = term.pg
    sheet = term._book_surface = pg.Surface(size,pg.SRCALPHA)
    cover = sheet.get_rect()
    pg.draw.rect(sheet,(80,42,30),cover,border_radius=13)
    pg.draw.rect(sheet,(156,96,51),cover,3,border_radius=13)
    for x in range(14,cover.w-16,8):
        for y in (6,cover.h-7):
            pg.draw.line(sheet,(216,163,92),(x,y),(x+4,y))
    for delta in (0,2,4):
        pages = cover.inflate(-21,-23).move(0,5-delta)
        pg.draw.rect(sheet,(210,180,131),pages,border_radius=9)
        pg.draw.rect(sheet,(121,80,45),pages,1,border_radius=9)
    for side in (-1,1):
        cx = cover.centerx
        half = cover.width//2-12
        for t in range(half):
            # Slight rise towards the binding, then shade under the spine.
            shade = int(59*(1-t/half)**26+18*(t/half)**5)
            color = tuple(c-shade for c in PAPER)
            x = cx+side*t
            dy = round(5*(t/half)**2)
            pg.draw.line(sheet,color,(x,8+dy),(x,cover.h-19+dy))
        for y in range(24,cover.h-24,31):
            pg.draw.line(sheet,(180,142,101),(cx+side*2,y),(cx+side*2,y+12),2)
        for y,sign in ((24,1),(cover.h-26,-1)):
            x=cx+side*(half-13)
            pg.draw.lines(sheet,RULE,False,[(x-side*44,y),(x,y),(x,y+sign*27)])
            diamond(pg,sheet,x-side*6,y+sign*6,3,RED)
    pg.draw.line(sheet,(109,71,41),(cover.centerx,10),(cover.centerx,cover.h-20),2)
    return sheet


def _label(term, text, point, size, color=INK, width=0, *, display=False, bold=False, center=False):
    font = face(term,size,bold=bold,display=display)
    value = term._fit_ui_text(text,font,width) if width else text
    image = font.render(value,True,color)
    dest = image.get_rect(center=point) if center else image.get_rect(midleft=point)
    term.screen.blit(image,dest)


def _button(term, rect, token, text, *, main=False):
    pg = term.pg
    hot = rect.collidepoint(term._last_mouse)
    fill = (57,106,91) if main and hot else TEAL if main else (213,184,136) if hot else (233,210,168)
    pg.draw.rect(term.screen,fill,rect,border_radius=6)
    pg.draw.rect(term.screen,TEAL if main else RULE,rect,1,border_radius=6)
    _label(term,text,rect.center,14 if rect.w>=97 else 12,PAPER if main else INK,
           max(1,rect.w-6),bold=True,center=True)
    term._ui_target(rect,token)


def _tabs(term, spread, tab, width):
    pg,screen = term.pg,term.screen
    pitch = min(58,(spread.h-40)//len(SECTIONS))
    y = spread.centery-pitch*len(SECTIONS)//2
    for i,name in enumerate(SECTIONS):
        active = tab==name
        rect = pg.Rect(spread.right-9,y+i*pitch,width+(8 if active else 0),pitch-4)
        tint = TABS[i % len(TABS)]
        if rect.collidepoint(term._last_mouse):
            tint = tuple(c+20 for c in tint)
        pg.draw.rect(screen,tint,rect,border_radius=6)
        pg.draw.rect(screen,(196,151,93) if active else (52,36,31),rect,2 if active else 1,border_radius=6)
        pg.draw.line(screen,(195,161,112),(rect.right-6,rect.y+6),(rect.right-6,rect.bottom-6))
        _label(term,name,rect.center,14 if width>=96 else 12,PAPER,width-12,bold=True,center=True)
        term._ui_target(rect,'BOOK:tab:'+name)
        if active:
            diamond(pg,screen,rect.x+4,rect.centery,4,(250,202,106))


def _rule(term, page, y):
    mid = page.centerx
    for a,b in ((page.left,mid-12),(mid+12,page.right)):
        term.pg.draw.line(term.screen,RULE,(a,y),(b,y))
    diamond(term.pg,term.screen,mid,y,5,RED)


def _index(term, route, page, rows, marks):
    pg = term.pg
    small = page.w < 315
    y = page.top
    _label(term,route.payload['tab'],(page.centerx,y+15),21 if small else 26,TEAL,page.w,
           display=True,center=True)
    _rule(term,page,y+38)
    y += 49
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
        _label(term,entry.title,(rect.x+9,rect.centery-8),14 if small else 16,INK,rect.w-28,bold=True)
        _label(term,entry.kind,(rect.x+9,rect.centery+10),12 if small else 14,FAINT,rect.w-28)
        term._ui_target(rect,'BOOK:row:'+str(start+i))
    total = max(1,(len(rows)+count-1)//count)
    footer = page.bottom-17
    if start:
        _button(term,pg.Rect(page.x,footer-14,30,28),'BOOK:prev','<')
    if start+count<len(rows):
        _button(term,pg.Rect(page.right-30,footer-14,30,28),'BOOK:next','>')
    _label(term,f'{start//count+1}  /  {total}',(page.centerx,footer),14,FAINT,center=True)
    if not rows:
        _label(term,'No entries yet',(page.centerx,y+28),15,FAINT,page.w,center=True)


def _reading(term, route, page, entry, marks):
    pg, screen = term.pg, term.screen
    tab = route.payload['tab']
    small = page.w < 315 or page.h < 410
    head = 17 if small else 23
    body = 15 if small else 18
    y = page.top
    marked = bool(entry and entry.key in marks)
    if marked:
        x = page.right-12
        pg.draw.polygon(screen,RED,[(x-9,y-25),(x+9,y-25),(x+9,y+22),(x,y+15),(x-9,y+22)])
        diamond(pg,screen,x,y+1,4,PAPER)
    _label(term,entry.kind.upper() if entry else tab.upper(),(page.centerx,y+7),
           12 if small else 14,RED,page.w-52,bold=True,center=True)
    title = entry.title if entry else 'A blank page'
    _label(term,title,(page.centerx,y+34),head,TEAL,page.w,display=True,center=True)
    _rule(term,page,y+55)
    y += 67
    text = entry.text if entry else EMPTY.get(tab,'Your discoveries will appear here.')
    font = face(term,body)
    if entry and not text.startswith(title) and term._fit_ui_text(title,face(term,head,display=True),page.w)!=title:
        text = title+'\n'+text
    lines = []
    for paragraph in text.splitlines():
        if lines:
            lines.append('')
        lines += term._wrap_pixel_text(paragraph,font,page.w)
    line_h = font.get_linesize()+2
    actions = page.bottom-32
    count = max(1,(actions-y-41)//line_h)
    maximum = max(0,(len(lines)-1)//count)
    route.payload['last_page'] = maximum
    route.scroll = min(route.scroll,maximum)
    start = route.scroll*count
    for i,line in enumerate(lines[start:start+count]):
        screen.blit(font.render(line,True,INK),(page.x,y+i*line_h))
    if not entry:
        return
    if maximum:
        if route.scroll:
            _button(term,pg.Rect(page.x,actions-37,30,26),'BOOK:earlier','<')
        if route.scroll<maximum:
            _button(term,pg.Rect(page.right-30,actions-37,30,26),'BOOK:later','>')
        _label(term,f'{route.scroll+1}  /  {maximum+1}',(page.centerx,actions-24),13,FAINT,center=True)
    elif entry.point:
        _label(term,f'{entry.point[0]}, {entry.point[1]}',(page.centerx,actions-20),14,TEAL,center=True)
    buttons = [('mark','Unmark' if marked else 'Bookmark'),('attach','Move pin' if entry.point and entry.key.startswith('note:') else 'Attach')]
    if entry.key.startswith('report:'):
        buttons = [('report','Open '+entry.title)]
    if entry.point:
        buttons.append(('view','Map'))
    spacing = 5
    width = (page.w-spacing*(len(buttons)-1))//len(buttons)
    for i,(action,title) in enumerate(buttons):
        _button(term,pg.Rect(page.x+i*(width+spacing),actions,width,32),'BOOK:'+action,title,main=i==1)


def draw_book(term, route, rows, marks):
    pg = term.pg
    _,y,_,h,x,cy,w = term._floating_feature_shell(
        'lore_book','World','Lore journal',show_heading=False)
    term._static_atlas_view = False
    term._current_presentation = 'lore_book'
    tab = route.payload['tab']
    compact = w<820 or h<580
    width = 85 if compact else 104
    spread = pg.Rect(x,cy,w-width,y+h-cy-57)
    term.screen.blit(_binding(term,spread.size),spread)
    _tabs(term,spread,tab,width)
    padding = 24 if compact else 35
    left = pg.Rect(spread.x+padding,spread.y+padding,
                   spread.w//2-padding*2,spread.h-2*padding-3)
    right = left.move(spread.w//2,0)
    entry = rows[route.selected] if rows else None
    _index(term,route,left,rows,marks)
    _reading(term,route,right,entry,marks)
    route.payload['reading_box'] = right
    bottom = spread.bottom+7
    new = pg.Rect(spread.x,bottom,119,31)
    term._button(new,'Write note','BOOK:new',prominent=True)
    sx = new.right+8
    if entry and entry.key.startswith('note:'):
        remove = pg.Rect(sx,bottom,103,31)
        term._button(remove,'Delete note','BOOK:remove')
        sx=remove.right+8
    if tab=='Bookmarks' and entry and entry.kind!='Older record':
        go = pg.Rect(sx,bottom,105,31)
        term._button(go,'Go to page','BOOK:go')
        sx=go.right+8
    status = route.payload.get('notice') or 'Choose a tab   ·   Scroll to turn pages   ·   Attach to pin a copy on the map'
    _label(term,status,(sx,bottom+16),14,(225,217,190),x+w-sx-15)
    pg.display.flip()


def draw_editor(term, route):
    writing = route.route_id=='write-note'
    _,y,_,h,x,cy,w = term._floating_feature_shell(
        'lore_book','Journal',route.title,show_heading=False,text_entry=writing)
    pg = term.pg
    sheet = pg.Rect(x,cy,w,y+h-cy-59)
    pg.draw.rect(term.screen,PAPER,sheet,border_radius=7)
    sub = sheet.inflate(-56,-44)
    _label(term,'A field note' if writing else 'Delete this note?',(sub.centerx,sub.y+14),
           23,TEAL,sub.w,display=True,center=True)
    _rule(term,sub,sub.y+37)
    font = face(term,18)
    draft = route.payload['text']
    lines = term._wrap_pixel_text(draft+('|' if writing else ''),font,sub.w)
    count = max(1,(sub.h-88)//30)
    for i in range(count):
        dy = sub.y+54+i*30
        pg.draw.line(term.screen,RULE,(sub.x,dy+25),(sub.right,dy+25))
    for i,text in enumerate(lines[-count:] if writing else lines[:count]):
        dy = sub.y+54+i*30
        term.screen.blit(font.render(text,True,INK),(sub.x,dy))
    hint = (f'{len(draft)} / {MAX_WRITTEN}   ·   Enter saves' if writing else
            'Its bookmark and map pin will also be removed.')
    _label(term,hint,(sub.x,sub.bottom-4),15,FAINT,sub.w)
    term._button((x,sheet.bottom+8,104,31),'Cancel','ESC')
    term._button((x+w-135,sheet.bottom+8,120,31),'Save note' if writing else 'Delete',
                 'BOOK:confirm',enabled=bool(draft.strip()),prominent=writing,destructive=not writing)
    pg.display.flip()

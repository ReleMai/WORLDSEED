"""Pinned pages and packing slips. Rendering never studies a word or moves goods."""
from .book_spread import _button, _label, _rule, typeset, INK, PAPER, RED, RULE, TEAL
from .field_style import ART, diamond
from .page_sound import turn


def interleave(work, local, visiting):
    """Distribute visiting papers across the board alongside work and town talk."""
    ordinary = []
    a, b = list(work.items()), list(local.items())
    for i in range(max(len(a), len(b))):
        ordinary.extend(a[i:i+1] + b[i:i+1])
    foreign = list(visiting.items())
    if not ordinary:
        return dict(foreign)
    result = {}
    for i, (key, value) in enumerate(ordinary):
        result[key] = value
        result.update(foreign[i*len(foreign)//len(ordinary):(i+1)*len(foreign)//len(ordinary)])
    return result


def chest(term, rect):
    pg = term.pg
    if not hasattr(term, "_notice_chest"):
        sprite = pg.image.load(str(ART / "sprites/special/market_notices.png")).convert_alpha()
        w, h = sprite.get_size()
        term._notice_chest = sprite.subsurface((w*2//3, h*55//100, w//3, h*42//100)).copy()
    term.screen.blit(pg.transform.smoothscale(term._notice_chest, rect.size), rect)


def _draw(term, route, text, options, item):
    from .town_windows import _wood
    pg, screen = term.pg, term.screen
    x,y,w,h,*_ = term._floating_feature_shell("notices", "", "", show_heading=False)
    bounds = pg.Rect(x,y,w,h)
    _wood(term, bounds)
    page = bounds.inflate(-max(42, w//5), -56)
    compact = page.h < 490
    screen.fill((57,32,20),page.move(6,7))
    screen.fill(PAPER, page)
    for inset in (8,12):
        pg.draw.rect(screen, RULE, page.inflate(-2*inset,-2*inset), 1)
    for i in range(page.h//3):
        px,py = page.left+16+47*i%(page.w-32), page.top+18+(i*i*13)%(page.h-36)
        pg.draw.line(screen,(230,209,171),(px,py),(px+3,py))
    seal=(page.centerx,page.top+4)
    for radius,color in ((19,(113,51,28)), (17,RED), (13,(190,79,49)), (11,RED)):
        pg.draw.circle(screen,color,seal,radius)
    diamond(pg,screen,*seal,6,PAPER)
    body = page.inflate(-60,-40)
    _label(term,route.title,(body.centerx,body.y+20),19 if compact else 24,TEAL,body.w,
           center=True,display=True)
    _rule(term,body,body.y+42)
    top = body.y+52
    box = route.route_id in ("deposits","packing-slip")
    if box or (item and not compact):
        size=42 if compact else 65
        icon=pg.Rect(body.centerx-size//2,top,size,size)
        if box:
            chest(term, icon.inflate(-size//5,0))
        else:
            term._draw_item_icon(item,icon)
        top+=size+6
    cols = min(len(options), 2 if body.w<480 or len(options)>3 else 3)
    actions_y = body.bottom-39*((len(options)+cols-1)//cols)
    font_size = 16 if compact else 18
    leaves=typeset(term,text,body.w, max(24,actions_y-top-40),font_size)
    route.scroll=min(route.scroll,len(leaves)-1)
    for dy,line,heading in leaves[route.scroll]:
        _label(term,line,(body.centerx,top+dy+11),font_size-1 if heading else font_size,
               RED if heading else INK,body.w,center=True,display=heading)
    if len(leaves)>1:
        _label(term,f"{route.scroll+1} / {len(leaves)}",(page.centerx,actions_y-20),14,INK,center=True)
        if route.scroll:
            _button(term,pg.Rect(body.left,actions_y-34,82,28),"PGUP","Earlier")
        if route.scroll+1<len(leaves):
            _button(term,pg.Rect(body.right-82,actions_y-34,82,28),"PGDN","Later")
    for i,(_,label) in enumerate(options):
        line,slot = divmod(i,cols)
        width = body.w // min(cols,len(options)-line*cols)
        r=pg.Rect(body.x+slot*width+3,actions_y+line*39,width-6,34)
        _button(term,r,"UI_SELECT:"+str(i),label,main=i==route.selected)
    pg.display.flip()
    return len(leaves)


def read_sheet(term, route, text, options, *, item=""):
    turn(term)
    while True:
        route.selected = min(route.selected, len(options)-1)
        pages = _draw(term,route,text,options,item)
        key = term.read_key()
        if key in ("ESC","\x1b","q"):
            return None
        if key in ("LEFT","PGUP","RIGHT","PGDN"):
            step = 1 if key in ("RIGHT","PGDN") else -1
            page = max(0,min(pages-1,route.scroll+step))
            if page != route.scroll:
                route.scroll = page
                turn(term)
        elif key in ("UP","DOWN","\t"):
            route.selected = (route.selected+(-1 if key=="UP" else 1))%len(options)
        elif key in ("\r","\n"):
            return options[route.selected][0]
        elif key.startswith("UI_SELECT:") and key[10:].isdigit():
            index = int(key[10:])
            if index < len(options):
                route.selected = index
                return options[index][0]

"""The player's bound manual. Artwork and page motion never own gameplay data."""
from dataclasses import dataclass
from math import cos, pi, sin

from .book_spread import _label
from .field_style import diamond

PAPER = (239,218,173)
GILT = (216,173,103)
INK = (61,44,31)
FAINT = (111,76,49)
RED = (138,48,34)
GREEN = (27,79,73)
RULE = (168,123,75)
MID = (127,85,43)


def _leaf(pg,surface,x,y,dx,dy,width,color):
    length = max(1, (dx*dx+dy*dy)**.5)
    a, b = round(width*dy/length), round(width*dx/length)
    pg.draw.polygon(surface,color,[(x,y),(x+dx//2+a,y+dy//2-b),
                                   (x+dx,y+dy),(x+dx//2-a,y+dy//2+b)])


def _corner(pg, surface, x, y, sx, sy):
    """Gold rules and a two-tone foliate press in the four margin corners."""
    pg.draw.lines(surface,RULE,False,[(x,y+sy*38),(x,y),(x+sx*55,y)])
    for sign in (0,1):
        for d in (8,18,28):
            a,b=(0,d) if sign else (d,0)
            _leaf(pg,surface,x+sx*(4+a),y+sy*(4+b),sx*7,sy*7,2, MID if d==8 else RULE)
    diamond(pg,surface,x,y,4,RED)
    diamond(pg,surface,x,y,2,GILT)


def _paper(term, size):
    """One cached spread. Curved edges follow the height of each stacked folio."""
    cached = getattr(term,'_skill_binding',None)
    if cached is not None and cached.get_size()==size:
        return cached
    pg = term.pg
    sheet = term._skill_binding = pg.Surface(size,pg.SRCALPHA)
    cover = sheet.get_rect()
    w,h = size
    mid = w//2
    for inset,c in ((0,(44,21,17)),(2,(160,93,45)),(3,(90,45,27)),(6,(63,31,22))):
        pg.draw.rect(sheet,c,cover.inflate(-2*inset,-2*inset),border_radius=14-inset)
    for x in range(15,w-14,8):
        for y in (6,h-7):
            pg.draw.line(sheet,(206,151,91),(x,y),(x+4,y))
    for sign in (-1,1):
        total = mid-17
        for column in range(total+6):
            ratio = min(1,column/total)
            x = mid+sign*column
            rise = round(3*sin(ratio*pi))
            edge = max(0,column-total)
            top = 22-rise
            bottom = h-32-rise//2
            # Deckle at the outer edge and individual shadow lines under the sheet.
            for dy,c in ((14,(67,35,20)),(12,(177,131,72)),(10,(116,73,36)),
                         (9,(205,161,100)),(7,(153,111,62)),(6,(226,188,129)),
                         (4,(145,102,59)),(3,(240,210,155)),(1,(165,121,72))):
                y = bottom+dy
                pg.draw.line(sheet,c,(x,top+dy+edge),(x,y))
            if edge:
                continue
            shade = int(105*(1-ratio)**29 + 23*(1-ratio)**7 + 23*ratio**9 -
                        9*sin(ratio*pi) - 4*sin(ratio*pi*3))
            pg.draw.line(sheet,tuple(min(255,c-shade) for c in PAPER),(x,top),(x,bottom))
            pg.draw.line(sheet,(220,181,122),(x,top),(x,top+1))
            pg.draw.line(sheet,(253,233,187),(x,bottom-1),(x,bottom))
        for y in range(36,h-40,23):
            pg.draw.line(sheet,(83,51,30),(mid+sign*4,y),(mid,y+10),3)
            pg.draw.line(sheet,(203,156,97),(mid+sign*4,y),(mid,y+8))
        for y,d in ((35,1),(h-48,-1)):
            _corner(pg,sheet,mid+sign*(total-13),y,-sign,d)
    # Repeated warm fibres and water stains on a small tile keep resize cost bounded.
    fibre = pg.Surface((223,191),pg.SRCALPHA)
    state = 73411
    for i in range(2050):
        # Fixed paper grain. Never touch the simulation random stream.
        state = (1664525*state+1013904223)&0xffffffff
        x,y = (state>>16)%223,state%191
        tone=(142,91,52,8+i%17) if i%3 else (255,251,234,51)
        pg.draw.line(fibre,tone,(x,y),(x+i%3,y))
    for y in range(22,h-40,191):
        for x in range(18,w-18,223):
            sheet.blit(fibre,(x,y),(0,0,w-18-x,h-40-y))
    return sheet


def _tabs(term,bounds,active,labels,height):
    pg,s=term.pg,term.screen
    w=min(164,(bounds.w-74)//len(labels))
    start=bounds.centerx-w*len(labels)//2-7
    for i,label in enumerate(labels):
        raised=label==active
        from .fieldbook import tab
        rect=pg.Rect(start+w*i,bounds.y+5,w-2,height-4)
        tab(term,rect,label,raised,'BOOK:tab:'+label,size=16 if w>=120 else 13)


def seal(term,center,token):
    pg,s=term.pg,term.screen
    r=pg.Rect(0,0,32,32)
    r.center=center
    for n,c,dy in ((16,(69,28,21),2),(16,(228,174,98),0),(14,(110,34,27),0),
                   (12,(186,64,39) if r.collidepoint(term._last_mouse) else RED,0)):
        pg.draw.circle(s,c,(center[0],center[1]+dy),n)
    for side in (-5,5):
        pg.draw.line(s,PAPER,(center[0]-5,center[1]+side),(center[0]+5,center[1]-side),2)
    term._ui_target(r,token)


def spread(term,active,labels,*,journal=False):
    panel='lore_book' if journal else 'skill_folio'
    x,y,w,h,*_=term._floating_feature_shell(panel,'Player','',show_heading=False)
    term._current_presentation=panel
    term._static_atlas_view=False
    pg=term.pg
    pitch=32 if h<545 else 40
    cover=pg.Rect(x,y+pitch,w,h-pitch)
    from .fieldbook import frame
    frame(term,pg.Rect(x,y,w,h))
    marker=pg.Rect(cover.right-51,y,43,pitch)
    _tabs(term,pg.Rect(x,y,w,h),active,labels,pitch)
    term.screen.blit(_paper(term,cover.size),cover)
    seal(term,(marker.centerx,y+pitch//2+1),'ESC' if journal else 'BOOK:close')
    pad = 36 if w<955 else 51
    top = 41 if h<565 else 50
    left=pg.Rect(x+pad,cover.y+top,w//2-2*pad,cover.h-top-54)
    right=left.move(w//2,0)
    return cover,left,right


def flourish(term,box,y):
    pg,s=term.pg,term.screen
    x=box.centerx
    for sign in (-1,1):
        pg.draw.line(s,RULE,(x+sign*10,y),(x+sign*(box.w//2-5),y))
        _leaf(pg,s,x+sign*8,y,sign*17,-3,2,MID)
        _leaf(pg,s,x+sign*8,y,sign*13,4,1,MID)
    diamond(pg,s,x,y,5,RED)
    diamond(pg,s,x,y,2,GILT)


def plate(term,center,size,iid,*,wreath=True):
    """An engraved sunburst and gilded laurel surround the illustrated tool."""
    pg,s=term.pg,term.screen
    x,y=center
    r=size//2
    for n,c in ((r,RULE),(r-3,(211,175,115)),(r-7,(230,204,151))):
        pg.draw.circle(s,c,center,n,1)
    def pt(t,rad):
        return x+round(rad*sin(t)),y+round(rad*cos(t))
    if r>39:
        for i in range(72):
            angle=pi*i/36
            pg.draw.line(s,(211,175,117),pt(angle,r-10),pt(angle,int(r*(.48 if i%3 else .24))))
        for i in range(8):
            diamond(pg,s,*pt(i*pi/4,r-1),3,RED if i%2==0 else RULE)
    if wreath:
        # Curving fronds are drawn into the margins, away from item pixels.
        for side in (-1,1):
            pg.draw.lines(s,MID,False,[pt(side*i/18,r+12) for i in range(35)],2)
            for i in range(1,12):
                angle=side*i/6
                p=pt(angle,r+12)
                for d in (-1,1):
                    nx,ny=pt(angle+side*.19,r+12+d*9)
                    _leaf(pg,s,*p,nx-p[0],ny-p[1],3 if r<68 else 4,
                          (129,117,61) if d<0 else (84,104,70))
    img=pg.Rect(0,0,size,size)
    img.center=center
    ref=term._visuals.ref('items',iid)
    pixels=max(8,round(.92*size))
    rendered=term._load_sprite(term._visuals.resolve(ref),pixels,pixels,smooth=True)
    if rendered is not None:
        s.blit(rendered,rendered.get_rect(center=img.center))


def link(term,rect,token,label,*,main=False,size=15):
    pg,s=term.pg,term.screen
    hot=rect.collidepoint(term._last_mouse)
    if main:
        pg.draw.rect(s,(54,103,86) if hot else GREEN,rect,border_radius=4)
        pg.draw.rect(s,GILT,rect.inflate(-4,-4),1,border_radius=3)
    elif hot:
        pg.draw.rect(s,(230,201,142),rect,border_radius=4)
    _label(term,label,rect.center,size,PAPER if main else RED if hot else GREEN,rect.w-3,
           center=True,bold=True)
    term._ui_target(rect,token)


@dataclass
class Turn:
    old: object
    direction: int
    start: int | None
    leaves: int = 1


def turn_frame(term,cover,motion,now):
    """Curve the moving recto into its verso, keeping the opposite leaf stationary."""
    if not motion or motion.old.get_size()!=cover.size or getattr(term,'_reduced_motion',False):
        return False
    # First use can load a chapter's artwork. Start the clock on its first frame.
    if motion.start is None:
        motion.start = now
    leaves = motion.leaves
    elapsed = max(0,now-motion.start)
    period = 270 if leaves==1 else 198
    if elapsed >= period*leaves:
        return False
    page,within = divmod(elapsed,period)
    phase = within / period
    pg,s=term.pg,term.screen
    half=cover.w//2
    sign=motion.direction
    # The old page on the fixed side stays visible until the turning sheet covers it.
    left=0 if sign>0 else half
    old=motion.old
    fresh=s.subsurface(cover).copy() if phase>=.5 else None
    # Keep intermediate sheets continuous as they turn. Only the last
    # sheet reveals the new text, so the two headings never alternate.
    if leaves > 1:
        sheet = pg.Surface(cover.size)
        sheet.fill((243,225,188))
        for y in range(68,cover.h-40,21):
            for x in (0,half):
                pg.draw.line(sheet,(224,201,163),(x+28,y),(x+half-28,y))
        if page:
            old = sheet
        if page+1 < leaves:
            fresh = sheet
            x = half-left
            s.blit(sheet,(cover.x+x,cover.y+20),(x,20,half,cover.h-52))
    s.blit(old,(cover.x+left,cover.y+(20 if page else 0)),
           (left,20 if page else 0,half,cover.h-(52 if page else 0)))
    if phase>=.5:
        sign=-sign
    source=old if phase<.5 else fresh
    amount=sin(pi*phase)
    scale=abs(cos(pi*phase))
    # A narrow shadow travels with the gutter and falls on the underlying page.
    # Turn the paper only. The leather edge stays under the moving leaf.
    leaf=half-18
    width=max(1,round(leaf*scale))
    shadow=pg.Surface((max(1,round(42*amount)),cover.h-51),pg.SRCALPHA)
    for i in range(shadow.get_width()):
        px=i if sign>0 else shadow.get_width()-1-i
        pg.draw.line(shadow,(60,34,16,int(82*amount*(1-i/shadow.get_width()))),
                     (px,0),(px,shadow.get_height()))
    edge=cover.centerx+sign*width
    s.blit(shadow,(edge if sign>0 else edge-shadow.get_width(),cover.y+20))
    segments=min(width,65)
    for i in range(segments):
        a,b=i/segments,(i+1)/segments
        x0,x1=round(a*width),round(b*width)
        y=round(amount*(a*13+sin(a*pi)*16))
        u0,u1=round(a*leaf),round(b*leaf)
        local_x=half+u0 if sign>0 else half-u1
        strip=source.subsurface((local_x,21,u1-u0,cover.h-53))
        z=pg.transform.smoothscale(strip,(x1-x0,strip.get_height()+y))
        shade=int(amount*(32+23*cos(a*pi)))
        z.fill((shade,shade,shade),special_flags=pg.BLEND_RGB_SUB)
        s.blit(z,(cover.centerx+(x0 if sign>0 else -x1),cover.y+21-y))
    return True

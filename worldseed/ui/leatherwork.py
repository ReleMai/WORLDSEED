"""Hand-stitched leather, brass and dyed canvas for the player's field kit."""
from __future__ import annotations

from .field_style import face, GOLD, CREAM

SHADE = (31, 18, 16)
THREAD = (188, 130, 72)
LINING = (47, 34, 29)
HONEY = (239, 188, 107)
MOSS = (42, 71, 63)


def _stitch(pg, dst, r, color=THREAD, pad=5):
    for x in range(r.x+pad+5, r.right-pad-8, 9):
        for y in (r.y+pad, r.bottom-pad):
            pg.draw.line(dst, color, (x,y), (x+4,y))
    for y in range(r.y+pad+6, r.bottom-pad-7, 9):
        for x in (r.x+pad, r.right-pad):
            pg.draw.line(dst, color, (x,y), (x,y+4))


def _rivet(pg, dst, x, y, size=4):
    for tone, radius, dy in ((SHADE,size+1,1), ((136,81,33),size,0),
                              (HONEY,size-1,-1), ((255,230,164),1,-2)):
        pg.draw.circle(dst,tone,(x,y+dy),radius)


def _flap(pg, dst, w, y, h, tone):
    points=[(10,y+10),(22,y),(w-22,y),(w-10,y+10),(w-6,y+h-13),
            (w-25,y+h-4),(w*3//4,y+h),(w//2,y+h-3),(w//4,y+h),(24,y+h-4),(6,y+h-13)]
    for dy,color in ((5,SHADE),(2,(87,44,25)),(0,tone)):
        pg.draw.polygon(dst,color,[(x,v+dy) for x,v in points])
    pg.draw.lines(dst,(173,104,51),False,points[:4],2)
    pg.draw.lines(dst,(181,112,61),False,points[4:],2)


def _strap(pg, dst, cx, top, length):
    r=pg.Rect(cx-14,top,28,length)
    pg.draw.rect(dst,SHADE,r.move(2,3),border_radius=5)
    pg.draw.rect(dst,(96,49,27),r,border_radius=5)
    pg.draw.rect(dst,(165,93,47),r.inflate(-4,-4),border_radius=4)
    _stitch(pg,dst,r,(218,157,86))
    b=pg.Rect(cx-19,top+length//2-11,38,23)
    pg.draw.rect(dst,(94,52,21),b.inflate(2,3),6,border_radius=5)
    pg.draw.rect(dst,(199,136,53),b,4,border_radius=4)
    pg.draw.line(dst,(255,224,144),(b.x+3,b.y),(b.right-3,b.y),2)
    pg.draw.line(dst,(248,199,108),(cx,b.y+7),(cx,b.bottom),3)
    _rivet(pg,dst,cx,top+length-10,3)


def _back(pg, size, gear):
    w,h=size
    surface=pg.Surface(size,pg.SRCALPHA)
    # Small, deterministic grain tile. Reuse while the player moves the bag.
    grain=pg.Surface((96,96),pg.SRCALPHA)
    for i in range(5200):
        code=(i*1103515245+12345)&0xffffffff
        x,y=(code>>16)%96,(code>>8)%96
        color=(255,216,137,12) if code&1 else (9,2,1,23)
        pg.draw.line(grain,color,(x,y),(x+(code>>3)%3,y))
    r=pg.Rect(2,19,w-4,h-22)
    pg.draw.rect(surface,(14,8,5,173),r.move(0,4),border_radius=35)
    pg.draw.rect(surface,(88,45,26),r,border_radius=32)
    pg.draw.rect(surface,(123,69,41),r.inflate(-8,-7),border_radius=28)
    pg.draw.rect(surface,(75,42,30),r.inflate(-21,-17),border_radius=26)
    pg.draw.rect(surface,(61,37,28),r.inflate(-27,-26),border_radius=20)
    _stitch(pg,surface,r.inflate(-5,-4))
    # Raised folded handle, then the top of the satchel and its side clasps.
    handle=pg.Rect(w//2-83,0,166,43)
    for d,c in ((0,SHADE),(3,(158,91,45)),(6,(94,47,28))):
        pg.draw.rect(surface,c,handle.inflate(-d,-d),7,border_radius=18)
    _flap(pg,surface,w,14,66 if not gear else 54,(100,52,32) if not gear else (46,75,67))
    # Rolled leather lip with a tooled seam and brass attachment studs.
    for x in range(48,w-50,10):
        pg.draw.line(surface,(171,119,59),(x,17),(x+5,17))
    for x in (31,w-31):
        _strap(pg,surface,x,11,70 if not gear else 59)
        _rivet(pg,surface,x,h-18)
    # Apply grain only to opaque hide, leaving the silhouette transparent.
    noise=pg.Surface(size,pg.SRCALPHA)
    for x in range(0,w,96):
        for y in range(0,h,96):
            noise.blit(grain,(x,y))
    noise.blit(pg.mask.from_surface(surface).to_surface(setcolor=(255,255,255,255),
               unsetcolor=(0,0,0,0)),(0,0),special_flags=pg.BLEND_RGBA_MULT)
    surface.blit(noise,(0,0))
    if w>=870:
        # A rising seed pressed into the flap, nestled between the title and belt.
        cx=(w-330)//2 if not gear else w//2
        for dy,color in ((1,(31,15,12)),(0,(142,170,139) if gear else (201,135,70))):
            pg.draw.line(surface,color,(cx,39+dy),(cx,66+dy),2)
            for side in (-1,1):
                for k in (0,9):
                    y=48+k+dy
                    pg.draw.polygon(surface,color,[(cx,y),(cx+side*11,y-10),(cx+side*10,y-3),(cx,y+4)])
            pg.draw.polygon(surface,color,[(cx,42+dy),(cx-4,35+dy),(cx,27+dy),(cx+4,35+dy)])
            for side in (-1,1):
                pg.draw.line(surface,color,(cx+side*16,47+dy),(cx+side*45,47+dy))
                pg.draw.circle(surface,color,(cx+side*48,47+dy),2)
    return surface


def button(term, rect, label, token, *, enabled=True, prominent=False, destructive=False):
    pg,screen=term.pg,term.screen
    r=pg.Rect(rect)
    hover=enabled and r.collidepoint(term._last_mouse)
    top,base,ink=((252,213,143),(212,156,76),SHADE) if prominent else (
        ((186,91,59),(119,49,33),CREAM) if destructive else
        ((114,86,60),(79,53,39),CREAM))
    if hover:
        base,top=((252,217,148),(255,237,183)) if prominent else ((50,90,77),(134,176,132))
    if not enabled:
        top,base,ink=(83,56,43),(59,39,30),(175,149,125)
    pg.draw.rect(screen,SHADE,r.move(0,2),border_radius=7)
    pg.draw.rect(screen,top,r,border_radius=7)
    pg.draw.rect(screen,base,r.inflate(-3,-4).move(0,1),border_radius=6)
    if r.w>71:
        for x in (r.x+6,r.right-7):
            pg.draw.circle(screen,(125,76,30) if prominent else THREAD,(x,r.centery),2)
    font=face(term,14,bold=bool(prominent or hover))
    text=font.render(term._fit_ui_text(label,font,r.w-(20 if r.w>71 else 6)),True,ink)
    screen.blit(text,text.get_rect(center=r.center))
    if enabled:term._ui_target(r,token)


def pocket(term, rect, active=False, *, hover=False, raised=False, well=False):
    pg,screen=term.pg,term.screen
    fill=MOSS if active else (88,59,41) if hover else (69,45,33) if raised else LINING
    line=term._theme['accent'] if active else (179,113,62) if hover else (116,75,50)
    pg.draw.rect(screen,SHADE,rect.move(0,2),border_radius=10)
    pg.draw.rect(screen,line,rect,border_radius=10)
    pg.draw.rect(screen,fill,rect.inflate(-3,-3),border_radius=9)
    if well:
        _stitch(pg,screen,rect,(128,85,54))
    elif rect.h>76:
        seam=pg.Rect(rect.x+2,rect.bottom-52,rect.w-4,50)
        pg.draw.rect(screen,(39,64,55) if active else (93,56,33),seam,border_radius=7)
        pg.draw.line(screen,line,(seam.x,seam.y+3),(seam.right,seam.y+3),2)
        for x in (seam.x+5,seam.right-6):_rivet(pg,screen,x,seam.y+4,2)


def frame(term, panel_id, title, rect, gear):
    """Provide the same move, close and resize targets as a floating window."""
    pg,screen=term.pg,term.screen
    x,y,w,h=rect
    term._ui_target(pg.Rect(x+14,y+8,w-68,40),'UI_WINDOW_DRAG:'+panel_id)
    if panel_id=='lore_book':
        # The open book already owns a leather cover and paper edges.
        label=face(term,18,display=True).render(title,True,CREAM)
        pg.draw.rect(screen,(80,42,30),(x+31,y+12,label.get_width()+38,40),border_radius=7)
        screen.blit(label,(x+49,y+20))
        pg.draw.rect(screen,(58,34,24),(x+24,y+h-58,w-58,47),border_radius=8)
        close=pg.Rect(x+w-54,y+18,32,28)
    else:
        key=(rect.size,gear)
        cache=term.__dict__.setdefault('_field_kit_art',{})
        if key not in cache:
            if len(cache)>=2:cache.clear()
            cache[key]=_back(pg,rect.size,gear)
        screen.blit(cache[key],rect)
        text='Gear' if gear else 'Satchel'
        if w>=785 and gear:text+='   ·   '+title
        font=face(term,19 if w>710 else 15,display=True)
        limit=w//2-126 if gear and w>=870 else w-80-(279 if gear else 481)
        words=font.render(term._fit_ui_text(text,font,limit),True,CREAM)
        screen.blit(words,words.get_rect(midleft=(x+62,y+35)))
        close=pg.Rect(x+w-87,y+20,30,28)
    button(term,close,'×','ESC',destructive=True)
    grip=pg.Rect(rect.right-25,rect.bottom-24,18,18)
    for n in (6,11,16):
        pg.draw.line(screen,HONEY,(grip.right-n,grip.bottom),(grip.right,grip.bottom-n),2)
    term._ui_target(grip,'UI_WINDOW_RESIZE:'+panel_id)
    return x,y,w,h,x+16,y+(50 if panel_id=='lore_book' else 70 if gear else 54),w-32

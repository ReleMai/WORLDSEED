"""Shield fronts and their foreshortened backs sit on the off-hand grip."""
from functools import lru_cache

from .character_attire import INK, METAL, HIDE, BRASS, WOOL, ramp, held_art

# Face shape, width and height in model pixels, finish.
SHIELDS = {
    'core:horn_faced_buckler': ('horn',19,19,(212,180,132)),
    'core:rawhide_buckler': ('hide',18,18,(175,119,65)),
    'core:wicker_shield': ('wicker',28,28,(153,95,54)),
    'core:wood_round_shield': ('wood',29,29,(140,83,44)),
    'core:pitch_laminated_shield': ('pitch',29,29,(154,92,42)),
    'core:ribbed_wood_shield': ('ribbed',26,30,(150,92,44)),
    'core:hide_kite_shield': ('kite',26,35,(168,105,58)),
    'core:iron_heater_shield': ('heater',29,31,METAL),
    'core:laminated_paper_shield': ('paper',27,32,(220,189,147)),
    'core:steel_tower_shield': ('tower',27,42,(107,125,138)),
}


@lru_cache(maxsize=96)
def face(pg, iid, width, reverse):
    kind,w,h,color=SHIELDS[iid]
    image=pg.Surface((w,h),pg.SRCALPHA)
    d=pg.draw
    x,y=w//2,h//2
    p=ramp(color)
    if w==h:
        d.ellipse(image,p[3],image.get_rect())
    else:
        foot=(w-1,h-3),(x,h-1),(0,h-3)
        if kind in ('heater','ribbed','kite','paper'):
            foot=((w-4,h*3//4),(x,h-1),(3,h*3//4))
        d.polygon(image,p[3],((0,3),(x,0),(w-1,3),(w-1,y),*foot,(0,y)))
    mask=pg.mask.from_surface(image)
    edge=mask.outline()
    if kind=='tower':
        # Convex steel face with a brushed highlight and a reinforced rim.
        for u in range(w):
            value=30+max(0,82-abs(u-x+3)*18)-abs(u-x)*5
            shade=tuple(min(255,c+value) for c in p[2])
            d.line(image,shade,(u,0),(u,h))
        for v in (4,h-6):
            d.lines(image,p[1],False,((0,v+2),(x,v),(w,v+2)),3)
            d.lines(image,p[4],False,((0,v+1),(x,v-1),(w,v+1)))
        for u in (3,w-4):
            d.line(image,p[1],(u,0),(u,h))
            for v in (6,y,h-5):
                d.circle(image,INK,(u,v),2)
                d.circle(image,BRASS,(u,v),1)
    elif kind in ('wood','ribbed','pitch'):
        for u in range(x%6,w,6):
            d.line(image,p[1],(u,0),(u,h),2)
            d.line(image,p[4],(u+1,0),(u+1,h))
        if kind=='pitch':
            d.rect(image,(47,34,30),(x,0,x+1,h))
            d.line(image,BRASS,(x,0),(x,h))
    elif kind=='wicker':
        for i in range(3,x,3):
            d.circle(image,p[1],(x,y),i,1)
            d.circle(image,p[4],(x,y),i+1,1)
        for u,v in edge[::9]:
            d.line(image,p[2],(x,y),(u,v),2)
            d.line(image,p[4],(x+1,y),(u+1,v))
    elif kind in ('horn','hide'):
        d.circle(image,p[2],(x,y),x-3,1)
        if kind=='horn':
            for u in (0,8):
                d.line(image,WOOL,(u,0),(u+12,h),3)
    elif kind=='heater':
        d.rect(image,(161,54,39),(x,0,x+1,y))
        d.rect(image,(161,54,39),(0,y,x,h-y))
        d.line(image,WOOL,(x,0),(x,h))
        d.line(image,WOOL,(0,y),(w,y))
        d.lines(image,p[5],False,((2,y+3),(2,4),(x,2),(w-3,4)))
        d.line(image,(225,117,82),(3,y+2),(x-2,y+2))
    elif kind=='paper':
        for v in range(5,h,7):
            d.lines(image,p[2],False,((0,v-2),(x,v),(w,v-2)),2)
            d.lines(image,p[5],False,((0,v-3),(x,v-1),(w,v-3)))
        d.line(image,HIDE,(x,0),(x,h),2)
    elif kind=='kite':
        d.polygon(image,p[2],((0,1),(x,10),(x,h),(0,h)))
        d.polygon(image,p[4],((x,10),(w,1),(w,h),(x,h)))
        d.line(image,p[1],(x,0),(x,h))
        d.lines(image,p[5],False,((1,3),(x,10),(w-1,3)))
        d.line(image,p[4],(x-1,10),(x-1,h))
        d.line(image,p[3],(w-4,8),(w-6,y+5))
    if reverse:
        # Two leather bindings on the inside. Retain material at the rim.
        d.rect(image,p[2],(x-6,4,12,h-8))
        for v in (y-5,y+4):
            d.line(image,INK,(x-6,v),(x+6,v),5)
            d.line(image,HIDE,(x-5,v),(x+5,v),3)
            for u in (x-5,x+5):
                d.circle(image,BRASS,(u,v),1)
    elif kind not in ('heater','paper','kite','tower'):
        size=4 if w<20 else 5
        d.circle(image,INK,(x,y),size)
        d.circle(image,METAL,(x,y),size-1)
        d.circle(image,(210,216,202),(x-1,y-1),2)
    d.lines(image,p[1],True,edge,3)
    d.lines(image,INK,True,edge)
    for u,v in edge[::6]:
        d.circle(image,p[5] if v<y else p[4],(u+(u<x)-(u>x),v+(v<y)-(v>y)),1)
    alpha=mask.to_surface(setcolor=(255,255,255,255),unsetcolor=(0,0,0,0))
    image.blit(alpha,(0,0),special_flags=pg.BLEND_RGBA_MULT)
    return pg.transform.scale(image,(width,h))


def _width(f, iid):
    incidence = f.y - .6*f.x
    return round(SHIELDS[iid][1]*(.48 + .52*min(1., abs(incidence))))


def shield_hand(f, hand):
    """Place the wrist first, so the rim clears the jaw and follows the arm."""
    iid = f.gear.get('offhand')
    if iid not in SHIELDS or f.prone:
        return hand
    w, h = _width(f, iid)//2, SHIELDS[iid][2]//2
    x = max(2+w, min(94-w, hand[0]))
    # The shield can rise above the shoulder once it is clear of the head.
    jaw_x, jaw_y = f.chin
    clear = max(0, abs(x - jaw_x) - w - 10)
    y = max(hand[1], jaw_y + h + 2 - 2*clear)
    return x, min(92-h, y)


def wear_shield(f, hand, iid):
    material = f.look.material('offhand')
    if iid not in SHIELDS:
        shield=held_art(f.pg,iid,True,material=material)
        inside=False
    else:
        # Circular shield seen edge-on when facing east. An angled wrist
        # still shows some of its surface even in the narrowest profile.
        incidence=f.y-.6*f.x
        inside=incidence<0
        width=_width(f, iid)
        from .field_gear import panel
        shield=panel(f.pg,iid,width,SHIELDS[iid][2],inside,material)
        if shield is None:
            shield=face(f.pg,iid,width,inside)
    if shield is None:
        return
    cx,cy=hand
    box=shield.get_rect(center=(cx,cy)).clamp((1,1,94,93))
    f.image.blit(shield,box)
    if inside:
        # The forearm passes behind a leather strap on the inner face.
        f.line(INK,(cx-4,cy-2),(cx+4,cy+2),w=5)
        f.line(HIDE,(cx-4,cy-2),(cx+4,cy+2),w=3)
    return inside

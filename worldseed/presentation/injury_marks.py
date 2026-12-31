"""Layered local injury illustrations from recorded wounds and treatment flags."""
from worldseed.systems.trauma import REGIONS

# Coordinates are clinical diagram markers, not a new injury-location model.
LOCI={
    'head':((0,20),(-8,32),(9,22)),
    'neck':((0,55),(-5,57),(4,54)),
    'chest':((-14,87),(14,92),(0,101)),
    'abdomen':((0,133),(11,142),(-12,121)),
    'arm':((43,100),(55,134),(36,78)),
    'hand':((63,172),(68,182),(58,166)),
    'leg':((17,211),(21,274),(18,248)),
    'foot':((30,340),(22,332),(38,344)),
}
ORGANS={'brain':(1,15),'airway':(0,57),'lung':(-14,89),'gut':(2,136)}
CRIMSON=(170,36,35)
SCARLET=(255,100,63)
ALERT=(255,189,103)
PALE=(254,223,166)
DARK=(65,29,29)


def internal_injury(w):
    return bool(w.get('fracture') or w.get('organ_damage') or w.get('tissue') in ('bone','organ'))


def priority(w):
    return (bool(w.get('bleeding')),bool(w.get('organ_damage')),
            bool(w.get('fracture') and not w.get('splinted')),w.get('severity',0),w.get('infection',0))


def grouped(wounds,internal):
    result={}
    for wound in wounds:
        part=wound.get('part','')
        if part in REGIONS and (not internal or internal_injury(wound)):
            result.setdefault(part,[]).append(wound)
    return result


def _dressing(b,x,y,r,splint):
    if splint:
        for side in (-1,1):
            a=x+r*side*.6
            b.stroke(DARK,3.8,(a-2,y-r*1.65),(a+2,y+r*1.65))
            b.stroke((196,132,67),2.2,(a-2,y-r*1.65),(a+2,y+r*1.65))
    for i in ((-1,1) if splint else (-1,0,1)):
        a=y+i*r*(.8 if splint else .41)
        b.stroke((125,98,70),4,(x-r,a+1),(x+r,a-1))
        b.stroke(PALE,3,(x-r,a+.7),(x+r,a-1.3))
        b.stroke((255,244,208),1,(x-r,a),(x+r,a-2))


def position(key,w,number,internal):
    x,y=LOCI[key.split('_')[-1]][number]
    if key.startswith('right_'):x=-x
    if internal and w.get('organ') in ORGANS:return ORGANS[w['organ']]
    if key=='head' and not internal and number==0:return (-7,29)
    return x,y


def _swell(b,x,y,r,color,opacity):
    # Irregular washes of color follow the limb. Preserve the original
    # highlight and skin tone under the edge of each swollen area.
    from .anatomy_plate import SCALE
    pg=b.pg
    d=round(r*SCALE*2)
    sheet=pg.Surface((d*2,d*2),pg.SRCALPHA)
    perimeter=((-1,-.5),(-.45,-.72),(-.21,-.94),(.37,-.82),(.58,-.54),
               (.78,-.47),(1,-.2),(.88,.23),(.41,.67),(.14,.74),
               (-.18,.63),(-.56,.77),(-.91,.42),(-.79,.08))
    for k in range(10):
        extent=r*SCALE*(1.5-k*.10)
        pg.draw.polygon(sheet,(*color,round(opacity*(k+1)/10)),
                        [(d+round(a*extent),d+round(c*extent)) for a,c in perimeter])
    b.canvas.blit(sheet,sheet.get_rect(center=b.point(x,y)))


def _mark(b,w,key,number,internal):
    x,y=position(key,w,number,internal)
    kind=w.get('type')
    bruised=kind in ('bruise','blunt','crush','impact')
    r=min(12,5+max(0,w.get('severity',0))//10)
    if key.endswith(('hand','neck','foot')):r=min(6,r)
    if key=='head':r=min(8,r)
    if w.get('scar') and not w.get('severity'):
        b.stroke((145,69,49),2,(x-r,y+3),(x-1,y),(x+2,y+.3),(x+r,y-3))
        b.stroke((233,173,137),1,(x-r,y+4),(x-1,y+1),(x+2,y+1),(x+r,y-2))
        return
    infected=w.get('infection',0)
    _swell(b,x,y,r,(146,104,32) if infected else (183,44,37),156)
    if internal and w.get('fracture'):
        path=((x-3,y-r),(x+4,y-3),(x-4,y+1),(x+3,y+r))
        b.stroke((230,90,48),5,*path)
        b.stroke((60,26,30),3,*path)
        b.stroke((255,223,175),1,(x+1,y-2),(x-6,y+1),(x-2,y+6))
        b.stroke(DARK,1.6,(x+2,y-3),(x+6,y+1),(x+8,y-4))
        if w.get('splinted'):b.stroke(PALE,2,(x+r*.8,y-r),(x+r*.8,y+r))
    elif internal and (w.get('organ_damage') or w.get('tissue')=='organ'):
        _swell(b,x,y,r*.75,(78,22,47),211)
        for i in (-1,1):
            b.stroke(CRIMSON,2,(x+i*r,y-5),(x+i*3,y-2),(x,y),(x+i*2,y+3),(x+i*r*.8,y+6))
            b.stroke(DARK,.9,(x+i*3,y-2),(x+i*5,y-7))
        b.oval((251,126,96),x-1,y-2,1.4,1.3)
    elif w.get('splinted') or w.get('bandaged'):
        _dressing(b,x,y,r,w.get('splinted'))
        if w.get('bleeding'):_swell(b,x-1,y,3,(174,54,42),210)
    elif bruised or kind=='burn':
        burn=kind=='burn'
        old=w.get('age_hours',0)>=36
        _swell(b,x-1,y+1,r*.9,(92,77,59) if old else (161,40,23) if burn else (65,29,62),199)
        _swell(b,x+r*.29,y-1,r*.72,(232,93,49) if burn else (111,34,63),182)
        if key=='head' and not number and not burn:
            # Narrow the eyelid on the injured side, keeping the face readable.
            b.stroke((60,31,34),1.8,(x-5,y),(x-.5,y+1),(x+4,y))
            b.stroke((223,129,107),1,(x-4,y+2),(x-1,y+3),(x+2,y+2))
            b.stroke((86,43,39),2,(x-6,y-4),(x-2,y-6),(x+3,y-4))
        for u,v,s in ((-.48,-.29,1.2),(.55,.18,1.6),(.23,.46,.9),(-.56,.53,1),(.64,-.36,.8)):
            b.oval((236,130,65) if burn else (132,47,54),x+r*u,y+r*v,s,s*.8)
            b.oval((250,162,95),x+r*u-.35,y+r*v-.7,s*.6,s*.32)
        b.stroke((123,43,44),1,(x+.07*r,y-.6*r),(x+.58*r,y-.87*r))
        b.stroke((237,137,109),.8,(x+.15*r,y-.47*r),(x+.58*r,y-.74*r))
    elif kind in ('pierce','bite','puncture'):
        for dx,dy in (((-4,-.7),(-1,-3),(2,-3),(5,-1),(2,4),(-3,3)) if kind=='bite' else ((0,0),)):
            b.oval((234,128,95),x+dx,y+dy,1.7,2.6)
            b.oval((77,24,33),x+dx,y+dy-.5,1.45,2.1)
            b.oval((201,46,40),x+dx,y+dy+.5,.8,1.4)
    else:
        _swell(b,x,y,r*.7,(127,36,45),140)
        slash=((x-r*.69,y+r),(x-1,y),(x+2,y),(x+r*.68,y-r))
        b.stroke((240,135,103),3.8,*slash)
        b.stroke((87,24,34),2.7,*slash)
        b.stroke((201,43,40),1.2,*slash)
        b.stroke((158,36,35),1.2,(x-2,y-2),(x+2,y-7))
    if w.get('bleeding') and not internal:
        b.stroke((157,24,34),1.7,(x,y+1),(x-2,y+7),(x-.5,y+11))
        b.oval((162,24,31),x-.5,y+11,1.9,2.4)
        b.oval((255,142,120),x-1,y+10.3,.7,.8)
    if infected:
        for i,j in ((-6,-4),(-3,-7),(3,-6)):
            b.oval((131,91,21),x+i,y+j,1.9,1.6)
            b.oval((245,211,101),x+i,y+j-.4,1.1,1)


def visible_marks(records, focus):
    """Keep marks still on selection. Paging can expose one additional injury."""
    ordered = sorted(records, key=priority, reverse=True)
    visible = ordered[:3]
    if focus is not None and any(record is focus for record in ordered[3:]):
        visible[-1] = focus
    return visible


def add_marks(b,wounds,internal,focus=None):
    groups=grouped(wounds,internal)
    if not groups:return
    # Draw on the actual plate and restore transparent edges. This keeps
    # bruising on the fingers, neck, and feet within their silhouettes.
    pg=b.pg
    outline=pg.mask.from_surface(b.canvas,threshold=0)
    for part,records in groups.items():
        ordered=visible_marks(records, focus)
        for number in reversed(range(len(ordered))):
            _mark(b,ordered[number],part,number,internal)
    b.canvas.blit(outline.to_surface(setcolor=(255,255,255,255),unsetcolor=(0,0,0,0)),
                  (0,0),special_flags=pg.BLEND_RGBA_MULT)

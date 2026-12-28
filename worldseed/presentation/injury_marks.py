"""Symbolic localized injuries from recorded wounds and treatment flags."""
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


def _mark(b,w,key,number,internal):
    pg=b.pg
    part=key.split('_')[-1]
    x,y=LOCI[part][number]
    if key.startswith('right_'):
        x=-x
    if internal and w.get('organ') in ORGANS:
        x,y=ORGANS[w['organ']]
    r=5+min(4,max(0,w.get('severity',0))//18)
    if part in ('hand','foot','neck'):
        r=min(5,r)
    spot=pg.Surface((r*12,r*12),pg.SRCALPHA)
    center=spot.get_rect().center
    tone=(180,129,50) if w.get('infection') else (193,41,31)
    for k in range(11):
        pg.draw.circle(spot,(*tone,8+k*15),center,round((5.6-.33*k)*r))
    b.canvas.blit(spot,spot.get_rect(center=b.point(x,y)))
    t=w.get('type')
    if w.get('splinted') and not internal:
        _dressing(b,x,y,r,True)
    elif w.get('bandaged') and not internal:
        _dressing(b,x,y,r,False)
    elif internal and w.get('fracture'):
        crack=((x+r*.48,y-r),(x-r*.48,y-1),(x+r*.48,y+1),(x-r*.48,y+r))
        b.stroke(DARK,4,*crack)
        b.stroke(SCARLET,2.7,*crack)
        b.stroke(PALE,.9,*crack)
        if w.get('splinted'):
            b.stroke(PALE,2,(x+r*.95,y-r),(x+r*.95,y+r))
    elif internal and (w.get('organ_damage') or w.get('tissue')=='organ'):
        b.oval(CRIMSON,x,y,r*.9,r)
        b.stroke(SCARLET,1.8,(x-r,y),(x-3,y),(x-1,y-r*.75),
                 (x+2,y+r*.7),(x+4,y),(x+r,y))
        b.stroke(PALE,1,(x-1,y-r*.6),(x+2,y+r*.6))
    elif w.get('scar') and not w.get('severity'):
        b.stroke((163,70,49),2.3,(x-r,y+r*.4),(x+r,y-r*.4))
        b.stroke(PALE,1,(x-r,y+r*.4),(x+r,y-r*.4))
    elif t in ('bruise','blunt','crush','impact','burn') or (w.get('fracture') and not t):
        bruise=(107,54,78) if t!='burn' else (180,55,27)
        b.oval(bruise,x,y,r*.86,r)
        b.oval((199,89,64) if t!='burn' else (244,135,43),x-2,y-2,r*.55,r*.61)
        b.oval((232,155,94),x+1,y-3,1.4,1.4)
    elif t in ('pierce','bite','puncture'):
        for dx in ((-3.5,3.5) if t=='bite' else (0,)):
            b.oval(DARK,x+dx,y,2.7,3)
            b.oval(SCARLET,x+dx,y,1.4,2)
    else:
        slash=((x-r*.68,y+r*.8),(x-.8,y-1),(x+2,y),(x+r*.7,y-r))
        b.stroke(DARK,4,*slash)
        b.stroke(CRIMSON,2.7,*slash)
        b.stroke((255,132,85),.95,*slash)
    if w.get('bleeding') and not internal:
        b.fill(CRIMSON,(x-3,y+1),(x,y+8),(x-2,y+11),(x-4,y+9))
        b.oval(SCARLET,x-2.4,y+8.6,.9,1.5)
    if w.get('infection'):
        for i,j in ((-6,-4),(-3,-7),(3,-6)):
            b.oval((228,212,75),x+i,y+j,1,1)
    # Broken ring preserves underlying wound art while keeping it legible
    # at reduced chart scale. The legend supplies its description.
    c=(118,223,202) if (w.get('bandaged') or w.get('splinted')) and not w.get('bleeding') else ALERT
    for i in range(4):
        corners=pg.Rect(0,0,round(r*8.2),round(r*8.2))
        corners.center=b.point(x,y)
        start=i*1.5708
        pg.draw.arc(b.canvas,c,corners,start+.18,start+1.36,3)


def add_marks(b,wounds,internal,focus=None):
    for part,records in grouped(wounds,internal).items():
        ordered=sorted(records,key=lambda w:(w is focus,priority(w)),reverse=True)
        for number in reversed(range(min(3,len(ordered)))):
            _mark(b,ordered[number],part,number,internal)

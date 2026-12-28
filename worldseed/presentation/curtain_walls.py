"""Connect admitted timber and stone courses, without querying unseen plans."""
from dataclasses import replace

from .civic_art import GILT, INK, block, curtain, oak, shade

NORTH,EAST,SOUTH,WEST = 1,2,4,8
DIRECTIONS = ((0,-1,NORTH),(1,0,EAST),(0,1,SOUTH),(-1,0,WEST))


def join_walls(rows,admitted,neighbors=frozenset()):
    """Keep gate lane/material selection in the low three variant bits."""
    walls={r.foot.cell for r in rows if r.content_id.startswith('core:town_') and r.foot.cell in admitted}
    if not walls:
        return rows
    connections=walls|neighbors
    result=[]
    for r in rows:
        if r.content_id.startswith('core:town_') and r.foot.cell in walls:
            x,y,z=r.foot.cell
            mask=sum(bit for dx,dy,bit in DIRECTIONS if (x+dx,y+dy,z) in connections)
            r=replace(r,variant=(r.variant&7)|(mask<<3))
        result.append(r)
    return tuple(result)


def _parapet(pg,s,stone,x,y,h,variant):
    """Coping, walkway and crenels seen along the north/south axis."""
    d=pg.draw
    dark=(77,69,64) if stone else (74,44,31)
    base=(157,148,131) if stone else (151,86,47)
    d.rect(s,INK,(x,y,48,h))
    d.rect(s,dark,(x+1,y,45,h))
    for v in range(y,y+h,8):
        tone=(variant*7+v*17)%14-7
        if stone:
            block(pg,s,(x+11,v,26,7),shade(base,tone-24))
        else:
            block(pg,s,(x+5,v,38,7),shade(base,tone))
            for a in (x+12,x+32):
                d.circle(s,INK,(a,v+3),1)
    for off in (1,36):
        for v in range(y,y+h,16):
            block(pg,s,(x+off,v,11,12),shade(base,10 if off==1 else -12))
            block(pg,s,(x+off,v,11,7),shade(base,28 if off==1 else 12))
            if not stone:
                d.circle(s,INK,(x+off+5,v+3),3)
                d.circle(s,GILT,(x+off+5,v+3),2)


def connected(pg,s,stone,mask,variant):
    h=s.get_height()
    face=(164,151,130) if stone else (149,90,49)
    turning=mask & (EAST|WEST)
    if turning:
        # A corner stops at the outside of the perpendicular coping.
        left=0 if mask & WEST else 8
        right=64 if mask & EAST else 56
        s.set_clip((left,0,right-left,h))
        curtain(pg,s,stone,False,variant)
        s.set_clip(None)
    if not turning and not mask & SOUTH:
        # A south-facing end cap stands on the gate sill below it.
        s.set_clip((8,0,48,h))
        curtain(pg,s,stone,False,variant)
        s.set_clip(None)
        for x in (8,46):
            for y in range(21,h,11):
                block(pg,s,(x,y,10,10),face)
    if mask & SOUTH:
        _parapet(pg,s,stone,8,0,h,variant)
    elif mask & NORTH:
        _parapet(pg,s,stone,8,0,24,variant)
    if turning and mask & (NORTH|SOUTH):
        for x in (7,45):
            block(pg,s,(x,0,12,17),face)
            block(pg,s,(x-1,0,14,7),shade(face,23))
        if mask & SOUTH:
            block(pg,s,(6,17,52,7),face)
    # Isolated exposed ends retain a solid buttress against the fog edge.
    if not mask & (NORTH|SOUTH):
        for x,bit in ((8,WEST),(46,EAST)):
            if not mask & bit:
                for y in range(8,h,12):
                    if stone:
                        block(pg,s,(x,y,10,12),face)
                    else:
                        oak(pg,s,x,y,10,12)


def side_gate(pg,s,stone):
    """Raised portcullis viewed end-on. Keep the crossed road visible."""
    y=s.get_height()-64
    d=pg.draw
    face=(165,151,125) if stone else (151,87,45)
    for x in (9,47):
        d.rect(s,INK,(x-1,y,10,64))
        for v in range(y,y+64,16):
            block(pg,s,(x,v,8,16),face)
            d.circle(s,INK,(x+4,v+7),3)
            d.circle(s,GILT,(x+4,v+6),2)
    for v in range(y,y+64,8):
        d.line(s,(48,39,30,92),(17,v),(46,v))
    for x in (20,42):
        d.line(s,(231,202,155,140),(x,y),(x,y+63))
    d.polygon(s,INK,[(23,y+32),(32,y+20),(41,y+32),(32,y+44)])
    d.polygon(s,(31,83,82),[(25,y+32),(32,y+23),(39,y+32),(32,y+41)])
    d.polygon(s,GILT,[(28,y+32),(32,y+26),(36,y+32),(32,y+38)])

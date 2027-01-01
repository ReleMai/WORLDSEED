"""Joined rails, gates and yard equipment drawn from detached public pieces."""
from dataclasses import replace


def is_rail(row):
    return row.kind == 'settlement_piece' and ('fence' in row.tags or (
        'gate' in row.tags and row.category == 'agriculture'))


def rail_mask(point, occupies):
    """Bits W E N S then NW NE SW SE. Only join isolated diagonal spans.
    A right angle already connected through a post needs no chord.
    """
    x,y,z = point
    sides = sum(1 << i for i,(dx,dy) in enumerate(((-1,0),(1,0),(0,-1),(0,1)))
                if occupies((x+dx,y+dy,z)))
    for bit,spoke,dx,dy in ((16,5,-1,-1),(32,6,1,-1),(64,9,-1,1),(128,10,1,1)):
        if not sides & spoke and occupies((x+dx,y+dy,z)):
            sides |= bit
    return sides


def join_rails(rows, admitted, neighbors=frozenset()):
    """Join admitted pieces. Unseen posts cannot change a visible rail."""
    rails = {r.foot.cell for r in rows if is_rail(r) and r.foot.cell in admitted}
    if not rails:
        return rows
    rails.update(neighbors)
    joined = []
    for row in rows:
        if is_rail(row):
            mask = rail_mask(row.foot.cell,rails.__contains__)
            row = replace(row,variant=mask,width=1.,height=1.)
        joined.append(row)
    return tuple(joined)


def timber(pg, s, start, end, width=10):
    """Hewn timber with a dark end cut and a sunlit upper face."""
    x,y=start
    a,b=end
    pg.draw.line(s,(42,28,23),start,end,width+3)
    pg.draw.line(s,(132,82,45),start,end,width)
    dx,dy = (-width//3,0) if abs(y-b)>abs(x-a) else (0,-width//3)
    pg.draw.line(s,(219,161,90),(x+dx,y+dy),(a+dx,b+dy),max(1,width//5))
    pg.draw.line(s,(85,49,31),(x-dx,y-dy),(a-dx,b-dy),max(1,width//5))


def fence(pg, mask, gate):
    s=pg.Surface((96,96),pg.SRCALPHA)
    if gate:
        # A passable entrance has two posts and an open leaf on one side.
        for side in (1,2,4,8):
            if not mask & side:continue
            x,y = {1:(11,50),2:(84,50),4:(48,10),8:(48,85)}[side]
            edge = {1:(0,y),2:(95,y),4:(x,0),8:(x,95)}[side]
            timber(pg,s,edge,(x,y),11)
            timber(pg,s,(x,max(0,y-20)),(x,min(y+18,95)),15)
            pg.draw.circle(s,(218,171,109),(x,max(5,y-18)),7)
        if mask&3:
            x = 11 if mask&1 else 84
            timber(pg,s,(x,51),(x,7),9)
        else:
            y = 11 if mask&4 else 84
            timber(pg,s,(50,y),(6,y),9)
        return s
    for bit,x,y in ((16,0,0),(32,95,0),(64,0,95),(128,95,95)):
        if mask&bit:timber(pg,s,(48,48),(x,y),14)
    if mask&4: timber(pg,s,(48,0),(48,72),16)
    if mask&8: timber(pg,s,(48,62),(48,95),16)
    left,right=(0 if mask&1 else 48),(95 if mask&2 else 48)
    if left<right:
        for y in (40,66):
            timber(pg,s,(left,y),(right,y),11)
    x=48
    pg.draw.ellipse(s,(25,17,15,95),(x-17,78,34,10))
    timber(pg,s,(x,23),(x,84),17)
    pg.draw.polygon(s,(79,48,29),((x-10,23),(x-2,14),(x+10,19),(x+10,26),(x-10,26)))
    pg.draw.polygon(s,(230,173,103),((x-9,22),(x-2,16),(x+8,20),(x,25)))
    for y in (40,66):
        pg.draw.circle(s,(45,35,30),(x,y),4)
        pg.draw.circle(s,(201,185,150),(x-1,y-1),2)
    return s


def yard_surface(pg, tags):
    s=pg.Surface((96,96),pg.SRCALPHA)
    rect, line, oval = pg.draw.rect, pg.draw.line, pg.draw.ellipse
    oval(s,(13,18,23,120),(10,77,78,16))
    if 'chopping_block' in tags:
        # Flared bark, split end grain, axe sunk edge-first in the cut.
        ink=(47,29,19)
        oval(s,ink,(13,62,63,28))
        rect(s,ink,(14,46,60,31))
        for x in range(17,73,6):
            y=85-(x-43)**2//65
            line(s,(96+x%34,55+x%19,27),(x,44),(x+(x-40)//9,y),5)
            line(s,(166,97+x%19,48),(x-2,48),(x-2,y-6),2)
        oval(s,ink,(10,30,67,33))
        oval(s,(225,168,90),(13,33,61,27))
        for k in (1,5,9):
            oval(s,(153,91,41),(14+2*k,34+k,59-4*k,25-2*k),2)
        for x,y in ((15,44),(51,59),(61,36)):
            line(s,(103,59,28),(x,y),((x+41)//2,46),2)
        line(s,ink,(35,33),(89,8),10)
        line(s,(157,86,35),(35,33),(90,7),6)
        line(s,(238,172,91),(40,29),(89,5),2)
        for x in (68,74,80):
            y=47-x//2
            line(s,(93,45,22),(x,y),(x+3,y+7),3)
        blade=((24,30),(40,22),(48,32),(60,40),(39,51),(34,40))
        pg.draw.polygon(s,(88,94,94),blade)
        pg.draw.polygon(s,(35,34,30),blade,3)
        line(s,(220,224,210),(39,47),(56,39),4)
        line(s,(151,153,135),(27,30),(40,24),3)
        for x,y in ((15,78),(12,84),(69,79),(73,83),(62,86),(84,78)):
            pg.draw.polygon(s,(211,151,84),((x,y),(x-5,y+5),(x+4,y+4)))
    elif 'barrel' in tags:
        rect(s,(48,28,18),(19,20,58,67),border_radius=8)
        for x in range(22,75,6):
            line(s,(143+(x%13)*2,83+(x%11),41),(x,22),(x,81),5)
        for y in (29,63):
            rect(s,(45,46,38),(17,y,62,9),border_radius=3)
            line(s,(157,154,132),(20,y+1),(74,y+1),2)
            for x in (25,55,70):pg.draw.circle(s,(202,177,129),(x,y+4),1)
        oval(s,(210,154,82),(17,7,62,24))
        oval(s,(51,33,23),(21,10,54,19))
        oval(s,(50,99,113),(24,15,48,13))
        line(s,(184,218,217),(31,21),(48,19),2)
    elif 'well' in tags:
        rect(s,(62,50,40),(11,59,74,24))
        for k in range(2):
            for x in range(13,83,14):
                rect(s,(111+x%31,102+x%31,86+x%31),(x,61+k*11,12,10),border_radius=2)
        oval(s,(188,172,141),(10,44,76,25))
        oval(s,(45,43,39),(19,48,58,17))
        for x in (21,75):timber(pg,s,(x,14),(x,56))
        timber(pg,s,(11,36),(89,36),6)
        line(s,(223,193,123),(47,37),(47,59),2)
        for y,x in ((29,3),(21,13),(13,25)):
            pg.draw.polygon(s,(79,47,30),((x,y),(48,1),(95-x,y)))
            line(s,(207,124,62),(x,y),(95-x,y),5)
    elif 'trade_sign' in tags:
        timber(pg,s,(21,12),(21,89))
        timber(pg,s,(13,16),(89,16))
        for x in (40,76):line(s,(52,42,33),(x,14),(x,36),4)
        rect(s,(47,31,24),(29,30,61,39),border_radius=6)
        rect(s,(179,118,55),(32,33,55,33),border_radius=5)
        rect(s,(51,86,76),(35,36,49,27),border_radius=4)
        pg.draw.polygon(s,(239,190,95),((59,37),(69,50),(59,62),(49,50)))
    else:
        return None
    return s

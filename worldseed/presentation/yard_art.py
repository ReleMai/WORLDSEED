"""Joined rails, gates and yard equipment drawn from detached public pieces."""
from dataclasses import replace


def is_rail(row):
    return row.kind == 'settlement_piece' and ('fence' in row.tags or (
        'gate' in row.tags and row.category == 'agriculture'))


def join_rails(rows, admitted, neighbors=frozenset()):
    """Join admitted pieces. Unseen posts cannot change a visible rail."""
    rails = {r.foot.cell for r in rows if is_rail(r) and r.foot.cell in admitted}
    if not rails:
        return rows
    rails.update(neighbors)
    joined = []
    for row in rows:
        if is_rail(row):
            x,y,z = row.foot.cell
            mask = sum(1 << i for i,(dx,dy) in enumerate(((-1,0),(1,0),(0,-1),(0,1)))
                       if (x+dx,y+dy,z) in rails)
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
    if mask==0: mask=3
    if mask&4: timber(pg,s,(48,0),(48,72),16)
    if mask&8: timber(pg,s,(48,62),(48,95),16)
    left,right=(0 if mask&1 else 48),(95 if mask&2 else 48)
    if left<right:
        for y in (40,66):
            timber(pg,s,(left,y),(right,y),11)
        if gate:
            timber(pg,s,(left+3,69),(right-3,39),8)
    posts=(12,83) if gate and mask&3==3 else (48,)
    for x in posts:
        pg.draw.ellipse(s,(25,17,15,95),(x-17,78,34,10))
        timber(pg,s,(x,23),(x,84),17)
        pg.draw.polygon(s,(79,48,29),((x-10,23),(x-2,14),(x+10,19),(x+10,26),(x-10,26)))
        pg.draw.polygon(s,(230,173,103),((x-9,22),(x-2,16),(x+8,20),(x,25)))
        for y in (40,66):
            if gate: pg.draw.rect(s,(47,47,44),(x-9,y-4,20,9))
            pg.draw.circle(s,(45,35,30),(x,y),4)
            pg.draw.circle(s,(201,185,150),(x-1,y-1),2)
    if gate:
        pg.draw.circle(s,(73,42,19),(67,38),9)
        pg.draw.circle(s,(248,194,96),(67,38),8,3)
    return s


def yard_surface(pg, tags):
    s=pg.Surface((96,96),pg.SRCALPHA)
    rect, line, oval = pg.draw.rect, pg.draw.line, pg.draw.ellipse
    oval(s,(13,18,23,120),(10,77,78,16))
    if 'barrel' in tags:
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

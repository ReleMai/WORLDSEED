"""Carved trade emblems and enamelled hanging shop plaques."""
from functools import lru_cache

GOLD = (249,195,87)
LIGHT = (255,234,161)
OAK = (95,51,34)
INK = (43,28,24)

COLORS = {
    'prison':(62,68,82),'stockade':(95,52,40),'armory':(63,80,95),
    'treasury':(36,82,75),'mayoral_manor':(106,47,38),'meeting_hall':(87,57,47),
    'scout_lodge':(56,79,54),'command_post':(99,40,30),'guardhouse':(53,74,94),
    'smithy':(131,45,32), 'bakery':(161,65,37), 'inn':(94,48,78), 'school':(41,81,106),
    'market':(32,104,90), 'fishery':(36,93,124), 'brewery':(84,98,45), 'clinic':(121,32,47),
    'weavery':(106,61,102), 'pottery':(144,62,41), 'butcher':(127,52,46), 'shrine':(28,103,107),
    'barracks':(110,32,36), 'archive':(40,65,98), 'tannery':(89,56,36),
}


@lru_cache(maxsize=48)
def plaque(pg,job):
    out = pg.Surface((52,60), pg.SRCALPHA)
    d = pg.draw
    for x in (12,39):
        d.line(out,INK,(x,1),(x,15),4)
        d.line(out,GOLD,(x,3),(x,12))
    for y,h,w,c in [(0,6,52,INK),(1,3,50,OAK),(8,52,50,INK),(10,48,46,OAK),
                    (12,44,42,GOLD),(14,40,38,COLORS.get(job,(47,71,81)))]:
        d.rect(out,c,((52-w)//2,y,w,h),border_radius=min(8,h//2))
    for x in (8,43):
        for y in (16,51):
            d.circle(out,LIGHT,(x,y),2)

    def stroke(x,y,u,v,width=3,c=GOLD):
        d.line(out,c,(x,y),(u,v),width)
    if job in ('prison','stockade'):
        d.circle(out,GOLD,(21,28),6,3)
        stroke(24,32,34,44)
        stroke(32,42,36,38)
        stroke(28,38,32,34)
    elif job=='armory':
        for a in (-1,1):
            stroke(26-9*a,44,26+10*a,22,3,LIGHT)
            stroke(26-10*a,33,26-a,41)
    elif job=='treasury':
        for x,y in ((15,41),(15,36),(25,41),(25,36),(25,31),(25,26)):
            d.rect(out,GOLD,(x,y,12,4),border_radius=1)
            stroke(x+1,y,x+9,y,1,LIGHT)
    elif job=='mayoral_manor':
        d.polygon(out,GOLD,[(12,26),(20,33),(26,21),(32,33),(40,26),(37,40),(15,40)])
        stroke(15,43,37,43,2,LIGHT)
    elif job=='meeting_hall':
        d.polygon(out,LIGHT,[(11,30),(26,20),(41,30)])
        for x in (16,26,36):
            stroke(x,32,x,41)
        stroke(13,44,39,44)
    elif job=='scout_lodge':
        d.polygon(out,GOLD,[(26,19),(34,32),(30,32),(37,41),(15,41),(22,32),(18,32)])
        stroke(26,37,26,46)
    elif job=='command_post':
        stroke(17,20,17,46)
        d.polygon(out,LIGHT,[(20,22),(40,22),(33,28),(40,34),(20,34)])
    elif job=='guardhouse':
        d.polygon(out,GOLD,[(15,23),(37,23),(36,37),(26,45),(16,37)],3)
        stroke(26,25,26,42,2,LIGHT)
    elif job=='smithy':
        d.polygon(out,GOLD,[(9,26),(40,26),(39,32),(32,34),(30,39),(36,43),(36,45),
                            (18,45),(23,39),(22,34),(15,33)])
        stroke(10,26,40,26,2,LIGHT)
    elif job in ('inn','brewery'):
        d.rect(out,GOLD,(15,28,17,17),border_radius=2)
        d.rect(out,GOLD,(28,29,11,12),3,3)
        for x in (20,25,30):
            stroke(x,30,x,42,2,OAK)
        for x,y in [(17,27),(22,24),(27,25),(31,27)]:
            d.circle(out,LIGHT,(x,y),4)
    elif job in ('bakery','barn','mill'):
        for x in (19,26,33):
            dy = abs(26-x)//2
            stroke(x,24+dy,x,45,2)
            for y in (25,30,35):
                stroke(x-3,y+dy,x,y+3+dy,2,LIGHT)
                stroke(x+3,y+dy,x,y+3+dy,2)
    elif job=='clinic':
        stroke(26,21,26,46,8,LIGHT)
        stroke(14,34,38,34,8,LIGHT)
    elif job in ('archive','school'):
        for x in (14,27):
            d.rect(out,LIGHT,(x,24,11,19),border_radius=2)
            for y in (29,33,37):
                stroke(x+2,y,x+8,y,1,OAK)
    elif job=='fishery':
        d.ellipse(out,LIGHT,(12,28,20,11))
        d.polygon(out,GOLD,[(29,33),(39,26),(39,42)])
        d.circle(out,INK,(17,32),2)
    elif job=='pottery':
        d.ellipse(out,GOLD,(15,27,23,18))
        stroke(20,24,32,24,4,LIGHT)
        stroke(18,34,34,34,2,OAK)
    elif job in ('barracks','guardhouse','watchhouse'):
        d.polygon(out,GOLD,[(15,23),(37,23),(35,37),(26,46),(17,37)])
        d.polygon(out,OAK,[(26,26),(34,26),(32,36),(26,42)])
    elif job=='shrine':
        for dx,dy in [(12,0),(9,9),(0,12),(9,-9)]:
            stroke(26-dx,34-dy,26+dx,34+dy,2)
        d.circle(out,LIGHT,(26,34),6)
    elif job=='weavery':
        for y in (24,43):
            stroke(15,y,36,y,3,LIGHT)
        for x in range(18,36,4):
            stroke(x,25,x,42,2)
    elif job=='market':
        stroke(26,22,26,44)
        stroke(20,44,32,44)
        stroke(15,26,37,26,2)
        for x in (17,35):
            stroke(x,26,x,35,1,LIGHT)
            d.polygon(out,GOLD,[(x-6,35),(x+6,35),(x,40)])
    elif job=='tannery':
        d.polygon(out,GOLD,[(13,24),(21,20),(26,25),(32,20),(39,24),(34,35),(38,42),
                            (31,46),(26,42),(20,46),(14,42),(18,34)])
    else:
        stroke(17,45,33,23,4)
        d.polygon(out,LIGHT,[(20,25),(25,19),(39,30),(34,37 if job=='butcher' else 34)])
    return out

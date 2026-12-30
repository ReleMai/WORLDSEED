"""Small masonry, split oak, bronze and heraldry studies for civic pieces."""
from functools import lru_cache

CAMP = {
    **{'core:camp_wall_'+side:(1.01,1.50) for side in ('ew','ns','se','sw','ne','nw')},
    'core:camp_gate':(1.01,1.85), 'core:camp_bonfire':(1.,1.2),
    'core:camp_cage':(1.,1.48), 'core:camp_sleep_tent':(1.16,1.12),
    'core:camp_trash':(.84,.42), 'core:bounty_board':(1.14,1.35),
}
SIZES = {
    **CAMP,
    "core:market_stall_piece": (1.60, 1.60),
    "core:town_tower_stone": (1.22, 2.85), "core:town_tower_wood": (1.16, 2.54),
    "core:town_rampart": (1.01, 1.69), "core:town_gate_stone": (1.03, 2.10),
    "core:town_palisade": (1.01, 1.44), "core:town_gate_wood": (1.03, 1.81),
    "core:street_lantern": (.86, 1.88), "core:training_dummy": (.94, 1.32),
    "core:archery_target": (.92, 1.16), "core:cobble_road_piece": (1., 1.),
}
INK = (44, 36, 38)
GILT = (228, 168, 76)


def shade(rgb, amount):
    return tuple(max(0, min(255, c+amount)) for c in rgb)


def block(pg, s, box, color, edge=2):
    x, y, w, h = box
    pg.draw.rect(s, color, box, border_radius=edge)
    pg.draw.line(s, shade(color, 34), (x+1,y), (x+w-2,y))
    pg.draw.line(s, shade(color, -28), (x,y+h-2), (x+w-1,y+h-2), 2)
    pg.draw.line(s, shade(color, -17), (x+w-1,y+1), (x+w-1,y+h-2))


def stonework(pg, s, y0, y1, variant, street=False):
    h = 8 if street else 11
    w = 16 if street else 24
    for y in range(y0, y1, h):
        for x in range(-w if (y-y0)//h % 2 == 0 else -w//2, 64, w):
            noise = ((x+73)*7919 ^ y*71 ^ variant*877) % 27 - 13
            color = shade((125,116,99) if street else (157,158,151), noise)
            block(pg,s,(x,y,w-1,h-1),color)
            for i in range(5):
                dot = (x+(noise*3+i*7)%(w-3)+1, y+1+(noise+i*3)%(h-4))
                pg.draw.line(s,shade(color, 16 if i%2 else -15),dot,(dot[0]+1,dot[1]))


def oak(pg,s,x,y,w,h):
    block(pg,s,(x,y,w,h),(130,76,46))
    for i in (2,5,8):
        pg.draw.line(s,(82,49,34),(x+i,y+3),(x+i-1,y+h-3),1)
    pg.draw.line(s,(182,118,65),(x+2,y+2),(x+2,y+h-5))


def curtain(pg,s,stone,gate,variant):
    d = pg.draw
    bottom = s.get_height()
    if stone:
        d.rect(s,(71,67,64),(0,17,64,bottom))
        stonework(pg,s,18,bottom,variant)
        for x in range(0,64,16):
            d.rect(s,INK,(x,3,13,17))
            block(pg,s,(x+1,4,11,16),(158,151,133))
            block(pg,s,(x,1,13,6),(182,169,145))
        for y in (17,24,bottom-9):
            block(pg,s,(-1,y,66,7),(166,152,129))
        if not gate:
            for x in (12,48):
                d.rect(s,INK,(x,37,3,13))
                d.line(s,(200,181,152),(x+3,38),(x+3,50))
    else:
        for x in range(0,64,8):
            rise=1+(x*3+variant)%5
            d.polygon(s,INK,[(x,14),(x+4,rise),(x+8,14)])
            d.polygon(s,(210,153,92),[(x+1,14),(x+4,rise+2),(x+7,14)])
            oak(pg,s,x,13,8,bottom-13)
        for y in (20,bottom-22):
            block(pg,s,(-1,y,66,9),(84,52,38))
            for x in range(3,64,8):
                d.circle(s,INK,(x,y+4),2)
                d.circle(s,(169,151,127),(x,y+3),1)
    if gate:
        y = 36 if stone else 30
        for r, color in ((25,INK),(23,(175,149,105) if stone else (107,60,33)),(19,INK)):
            d.circle(s,color,(32,y+19),r)
            d.rect(s,color,(32-r,y+19,2*r,bottom))
        d.circle(s,(0,0,0,0),(32,y+19),16)
        d.rect(s,(0,0,0,0),(16,y+19,32,bottom))
        for x in (7,49):
            oak(pg,s,x,y+15,8,bottom-y-15)
            for offset in (16,34,55):
                block(pg,s,(x-1,y+offset,10,6),(87,83,73))
        for x in range(19,48,6):
            d.polygon(s,INK,[(x,y+5),(x+4,y+5),(x+2,y+18)])
        d.polygon(s,INK,[(20,12),(44,12),(43,30),(32,39),(21,30)])
        d.polygon(s,(29,77,87),[(22,14),(42,14),(41,29),(32,36),(23,29)])
        d.polygon(s,GILT,[(32,16),(37,23),(32,31),(27,23)])


def tower(pg, s, stone, variant):
    """Projecting gatehouse with a high watch platform and a split pennant."""
    d = pg.draw
    height = s.get_height()
    face = (176, 158, 133) if stone else (144, 87, 49)
    d.rect(s, INK, (4, 40, 56, height-40))
    if stone:
        stonework(pg, s, 53, height, variant)
        for x in (0, 53):
            for y in range(54, height, 12):
                block(pg, s, (x, y, 11, 11), face)
    else:
        for x in range(5, 58, 9):
            oak(pg, s, x, 48, 9, height-48)
        for x in (7, 57):
            d.line(s, INK, (x, 75), (64-x, height-6), 9)
            d.line(s, face, (x, 75), (64-x, height-6), 6)
    for y in (48, 56, height-11):
        block(pg, s, (0, y, 64, 9), face)
    for x in (11, 32, 53):
        block(pg, s, (x-10, 30, 19, 21), face)
        block(pg, s, (x-11, 27, 21, 7), shade(face, 22))
    for x in (21, 43):
        d.rect(s, INK, (x-3, 70, 6, 15))
        d.rect(s, GILT, (x-2, 73, 2, 10))
    d.polygon(s, INK, [(18,90),(46,90),(46,118),(32,128),(18,118)])
    d.polygon(s, (19,69,71), [(20,92),(44,92),(44,117),(32,125),(20,117)])
    d.polygon(s, GILT, [(32,95),(40,105),(32,118),(24,105)])
    d.line(s, INK, (23, 4), (23, 30), 3)
    d.circle(s, GILT, (23, 4), 3)
    d.polygon(s, (19,63,65), [(24,5),(40,8),(62,4),(53,13),(62,21),(39,24),(24,20)])
    d.lines(s, GILT, False, [(24,5),(40,8),(61,4)], 2)
    d.polygon(s, GILT, [(33,9),(38,14),(33,19),(28,14)])


def portal(pg, s, stone, span):
    # A multi-lane gate has one crossbeam between its towers. Side gates
    # leave the road open, with inlaid paving marking the threshold.
    d = pg.draw
    if span == 4:
        from .curtain_walls import side_gate
        side_gate(pg,s,stone)
        return
    face = (170,155,128) if stone else (160,97,52)
    d.rect(s, INK, (0,13,64,25))
    for y in (12, 24):
        block(pg, s, (-2,y,68,10), face)
    for x in range(3,64,8):
        d.polygon(s, INK, [(x,35),(x+5,35),(x+2,45)])
        d.line(s, (140,137,118), (x,36), (x+1,41))
    if span in (1,3):
        left = span == 1
        x = 0 if left else 64
        side = 1 if left else -1
        d.polygon(s, INK, [(x,30),(x+side*40,30),(x,72)])
        d.line(s, face, (x,63), (x+side*29,34), 6)
        oak(pg,s,0 if left else 56,24,8,s.get_height()-24)
    if span == 2:
        d.polygon(s, INK, [(14,6),(50,6),(50,34),(32,48),(14,34)])
        d.polygon(s, (27,76,81), [(17,9),(47,9),(47,33),(32,44),(17,33)])
        d.polygon(s, GILT, [(32,12),(42,24),(32,38),(22,24)])


@lru_cache(maxsize=128)
def civic_surface(pg, piece_id, variant=0):
    if piece_id == "core:market_stall_piece":
        from .exchange_art import stall
        return stall(pg, variant)
    width,height = SIZES[piece_id]
    mask = 0
    if piece_id.startswith("core:town_"):
        mask,variant = divmod(variant,8)
    h = round(64*height/width)
    s = pg.Surface((64,h),pg.SRCALPHA)
    d = pg.draw
    if piece_id in CAMP:
        from .camp_art import draw
        return draw(pg,s,piece_id,variant)
    if piece_id == "core:cobble_road_piece":
        s.fill((89,81,72))
        stonework(pg,s,0,64,variant,True)
    elif piece_id.startswith("core:town_tower_"):
        tower(pg, s, piece_id.endswith("stone"), variant)
    elif piece_id.startswith("core:town_gate_") and (variant or mask==5):
        portal(pg, s, piece_id.endswith("stone"), variant or 4)
    elif piece_id in ("core:town_rampart","core:town_palisade") and mask not in (0,10):
        from .curtain_walls import connected
        connected(pg,s,piece_id.endswith("rampart"),mask,variant)
    elif piece_id.startswith("core:town_"):
        curtain(pg,s,piece_id.endswith(("stone","rampart")),"gate" in piece_id,variant)
    elif piece_id == "core:street_lantern":
        for r in range(31,12,-1):
            d.circle(s,(255,174,54,3*(32-r)),(32,31),r)
        block(pg,s,(27,43,10,h-44),INK)
        d.line(s,(144,111,77),(29,45),(29,h-10),2)
        for y,w in ((h-13,21),(h-20,15),(h-29,12),(50,16),(41,25)):
            block(pg,s,(32-w//2,y,w,8),(91,72,54))
            d.line(s,GILT,(32-w//2,y+2),(31+w//2,y+2))
        d.polygon(s,INK,[(15,18),(49,18),(43,43),(21,43)])
        d.polygon(s,(253,179,60),[(18,20),(46,20),(41,41),(23,41)])
        d.ellipse(s,(255,246,168),(24,22,16,17))
        for x in (24,40):
            d.line(s,(90,66,38),(x,19),(x,41),2)
        d.polygon(s,INK,[(11,19),(32,4),(53,19)])
        d.polygon(s,(67,100,95),[(15,17),(31,7),(27,17)])
        d.circle(s,GILT,(32,5),3)
    elif piece_id == "core:archery_target":
        for x in (11,53):
            d.line(s,INK,(32,14),(x,h-3),9)
            d.line(s,(148,89,49),(32,14),(x,h-3),5)
        for r,c in ((29,INK),(27,(174,120,55)),(23,(243,222,167)),(17,(56,85,88)),
                    (13,(244,221,169)),(9,(165,57,37)),(4,GILT)):
            d.circle(s,c,(32,31),r)
        d.line(s,INK,(34,30),(59,15),3)
        d.line(s,(239,204,140),(34,29),(59,14))
        d.polygon(s,(169,53,35),[(47,19),(57,10),(62,16),(50,21)])
    else:
        oak(pg,s,27,17,10,h-17)
        block(pg,s,(3,24,58,9),(135,80,48))
        d.ellipse(s,INK,(14,16,36,46))
        d.ellipse(s,(159,87,48),(16,18,32,41))
        d.ellipse(s,INK,(20,0,24,23))
        d.ellipse(s,(183,132,78),(22,2,20,19))
        for y in (7,14,34,40,51):
            x=21 if y<20 else 15
            d.line(s,(217,167,99),(x,y),(64-x,y+2),3)
        d.line(s,(97,52,32),(21,23),(41,53),4)
        block(pg,s,(10,h-8,44,7),(109,73,45))
    return s

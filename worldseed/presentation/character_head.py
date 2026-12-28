"""Hand-pixelled head, hair and headwear layers for full-length actors."""
from .character_attire import Half, INK, WOOL, BRASS, FABRIC, ramp, mix


def _face(s, female, skin, hair, eyes):
    jaw = 4 if female else 6
    s.shape(skin[2], (0, 5), (5, 6), (8, 10), (8, 15), (9, 14), (9, 18),
            (7, 19), (jaw, 22), (2, 25), (0, 25))
    s.line(INK, (0, 5), (5, 6), (8, 10), (8, 15), (9, 14), (9, 18),
           (7, 19), (jaw, 22), (2, 25), (0, 25))
    s.shape(skin[3], (0, 7), (4, 7), (6, 11), (5, 17), (6, 19),
            (jaw-1, 21), (1, 24), (0, 24))
    if not s.right:
        s.shape(skin[4], (0, 8), (4, 9), (5, 11), (3, 12), (0, 12))
        s.line(skin[4], (5, 18), (3, 18))
        s.line(skin[5], (0, 16), (1, 18))
        s.line(skin[4], (0, 22), (1, 22))
    else:
        s.line(skin[2], (0, 16), (1, 18), (0, 19))
    s.line(skin[2], (1, 14), (5, 13), (6, 15))
    s.line(hair[1], (1, 13), (4, 12), (5, 13))
    s.line(INK, (2, 15), (5, 15), (6, 14))
    if female:
        s.line(INK, (4, 14), (6, 14))
    s.line((247, 230, 212), (2, 16), (5, 16))
    s.line(eyes, (3, 16), (4, 16))
    s.dot(INK, 3, 15)
    s.dot((255, 247, 229), 4, 15)
    s.line(mix(skin[3], (165, 56, 44), .35), (4, 18), (5, 18))
    s.line(mix(skin[1], (155, 46, 47), .56 if female else .1), (0, 21), (2, 21))
    if female:
        s.line(mix(skin[3], (184, 59, 55), .7), (0, 22), (1, 22))


def _hair(s, style, p):
    if style == "bald":
        return
    if style in ("coils", "waves"):
        for x, y in ((10, 13), (9, 9), (5, 6), (1, 5)):
            s.draw.circle(s.surface, p[0], s.xy(x, y), 5)
            s.draw.circle(s.surface, p[2], s.xy(x, y), 4)
            s.draw.circle(s.surface, p[3], s.xy(x-1, y-1), 3)
            s.line(p[4], (x-2, y-1), (x, y-3), (x+2, y-2))
    if style == "topknot":
        s.shape(p[2], (0, 0), (3, 0), (5, 2), (4, 6), (0, 7))
        s.line(INK, (0, 0), (3, 0), (5, 2), (4, 6))
        s.line(p[4], (0, 1), (2, 2), (2, 4))
        s.line(BRASS, (0, 5), (4, 5))
    if style in ("waves", "bob", "long", "braid"):
        end = {"waves": 33, "long": 42, "bob": 24, "braid": 22}[style]
        s.shape(p[2], (7, 12), (10, 9), (11, 17), (10, 22), (12, end-3),
                (8, end), (9, end-5), (6, end-1), (8, 19), (6, 15), border=INK)
        s.line(p[3], (9, 13), (9, 23), (8, end-3))
        s.line(p[4], (8, 14), (9, 16), (9, 18))
        s.line(p[3], (9, 22), (10, end-4))
        if style == "braid" and not s.right:
            for i in range(6):
                x, y = 9-i//2, 20+i*3
                s.shape(p[3], (x, y), (x+3, y+2), (x, y+5), (x-3, y+2), border=INK)
                s.line(p[4], (x-1, y+1), (x+1, y+3))
            s.line(BRASS, (6, 39), (8, 39))
    crest = 5 if style in ("crop", "buzz") else 3
    s.shape(p[2], (0, crest), (5, crest), (9, 7), (9, 13), (7, 16),
            (6, 11), (4, 9), (0, 10))
    s.line(INK, (0, crest), (5, crest), (9, 7), (9, 13), (7, 16), (6, 11))
    s.shape(p[3], (0, crest+1), (4, crest+1), (8, 8), (7, 11), (4, 8), (0, 9))
    s.line(p[4], (1, crest+1), (4, crest+1), (6, crest+3))
    s.line(p[1], (6, 10), (4, 8), (1, 10))
    if style not in ("crop", "topknot", "braid", "coils"):
        if not s.right:
            s.shape(p[3], (-3, 6), (2, 5), (9, 9), (6, 14), (6, 10),
                    (0, 12), (1, 10), (-2, 9))
            s.line(p[4], (-1, 6), (3, 7), (7, 10))
            s.line(p[1], (-3, 7), (1, 9), (5, 9))
            s.line(p[5], (3, 5), (5, 6))
        else:
            s.line(p[1], (2, 5), (4, 8), (8, 11))


def _headwear(s, head):
    p = ramp(FABRIC.get(head, (119, 103, 85)))
    hood = head.endswith(("hood", "coif"))
    s.shape(p[2], (0, 2), (6, 3), (10, 8), (10, 14), (7, 15), (6, 11), (0, 10))
    s.line(INK, (0, 2), (6, 3), (10, 8), (10, 14))
    s.shape(p[3], (0, 3), (5, 4), (8, 9), (0, 8))
    s.line(p[4], (1, 4), (5, 5), (7, 8))
    if hood:
        s.shape(p[2], (8, 10), (10, 11), (10, 19), (14, 29), (6, 32),
                (0, 27), (7, 22), border=INK)
        s.line(WOOL if head == "core:fur_lined_hood" else p[4],
               (0, 9), (6, 10), (8, 14), (7, 23), (1, 27))
        s.line(p[3], (10, 22), (11, 27), (6, 30))
        s.dot(BRASS, 1, 28)
    else:
        s.line(p[1], (0, 11), (10, 12))
        s.line(BRASS, (0, 10), (9, 11))
        s.line(p[5], (0, 3), (0, 9))
        s.line(p[1], (1, 4), (1, 9))
        if head.endswith("helmet"):
            s.shape(p[3], (8, 12), (10, 13), (9, 22), (5, 24), (7, 16), border=INK)
            s.line(p[4], (8, 14), (7, 21))
            s.line(p[3], (0, 10), (0, 18))
            s.dot(BRASS, 8, 20)


def draw_head(pg, surface, look, head):
    for right in (False, True):
        side = Half(pg, surface, right)
        hair = ramp(look.hair_color)
        _face(side, look.sex == "female", ramp(look.skin), hair, look.eyes)
        if head:
            _headwear(side, head)
        else:
            _hair(side, look.hair, hair)

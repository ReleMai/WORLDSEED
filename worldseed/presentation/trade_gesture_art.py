"""Small hand props attached to the projected wrists. No world fixtures or stock."""
from .character_attire import INK, HIDE, BRASS, WOOL
from .character_tailoring import fingers
from .work_art import EDGE, EMBER, FOAM, GRAIN, STEEL, TIMBER, WATER, _shaft

TEAL = (52, 123, 126)
PAPER = (247, 226, 169)
CORD = (196, 142, 65)


def _pail(f, p, contents):
    f.poly(TIMBER, p(-8,0), p(8,0), p(6,12), p(-6,12), border=INK)
    for x in (-4,0,4):
        f.line(HIDE, p(x,2), p(x,10))
    f.line(STEEL, p(-6,9), p(6,9), w=2)
    f.line(INK, p(-7,1), p(-2,-6), p(2,-6), p(7,1), w=2)
    f.line(contents, p(-6,1), p(6,1), w=2)


def _livestock(f, rig, main, off):
    a, d, w = rig.action, rig.drive, rig.wave
    def m(x,y):
        return rig.offset(main,x,y)
    def o(x,y):
        return rig.offset(off,x,y)
    if a == 'tend_livestock':
        # A short, thick-bristled grooming brush.
        for x in range(-5,6,2):
            f.line(WOOL, m(x,1), m(x+2*w,7), w=2)
        f.line(INK, m(-6,1), m(6,1), w=6)
        f.line(TIMBER, m(-6,1), m(6,1), w=3)
    elif a == 'feed_livestock':
        f.poly(CORD, o(-6,0), o(5,0), o(8,10), o(5,13), o(-7,13), border=INK)
        f.line(PAPER, o(-5,1), o(5,1), w=2)
        for i in range(6):
            f.dot(GRAIN, m(2+i*d*2, 3+(i%3)*d*4+i), 1+i%2)
    elif a == 'water_livestock':
        # Roll the bucket around the lifting hand. The rim stays on the pour.
        def tip(x,y):
            return m(x*(1-.4*d)-y*.8*d, y*(1-.4*d)+x*.8*d)
        _pail(f,tip,WATER)
        if d > .4:
            rim = tip(8,0)
            for i in (0,2):
                f.line(WATER if i else FOAM, rim, rig.offset(rim,5+i,4),
                       rig.offset(rim,7+i,11+8*d), w=2)
    elif a == 'lead_livestock':
        f.line(INK, main, o(6,2), off, o(-4,13), o(5,16), o(8,7), off, w=4)
        f.line(CORD, main, o(6,2), off, o(-4,13), o(5,16), o(8,7), off, w=2)
        f.line(HIDE, main, m(9,4), m(13,4+3*w), w=3)
    elif a == 'milk':
        bucket = rig.point(0 if rig.front else 14, 81)
        _pail(f,lambda x,y: rig.offset(bucket,x,y),EDGE)
        active = main if w < 0 else off
        f.line(EDGE, rig.offset(active,0,3), bucket)
    elif a == 'shear':
        gap = 1+5*abs(rig.reach)
        f.dot(WOOL, o(-1,3), 6)
        for i in (-1,1):
            f.line(INK, m(1,3*i), m(7,0), m(16,-gap*i), w=3)
            f.line(EDGE, m(1,3*i), m(7,0), m(16,-gap*i))
        f.dot(BRASS,m(7,0),2)


def _workshop(f, rig, main, off):
    a, w, r, d = rig.action, rig.wave, rig.reach, rig.drive
    def m(x,y):
        return rig.offset(main,x,y)
    def o(x,y):
        return rig.offset(off,x,y)
    if a == 'saw':
        _shaft(f,o(-22,2),o(6,2),8)
        f.line(INK, m(0,2), m(1,-7), m(19,-6), m(20,6), w=4)
        f.line(STEEL, m(0,2), m(1,-7), m(19,-6), m(20,6), w=2)
        f.line(EDGE, m(0,5), m(20,6), w=2)
        for x in range(1,20,3):
            f.line(STEEL, m(x,5), m(x+1,8))
    elif a == 'plane':
        _shaft(f,m(-3,4),o(5,4),8)
        f.line(STEEL,m(-2,7),o(5,7),w=2)
        f.poly(STEEL, m(1,-5), m(5,-5), m(10,4), m(7,4), border=INK)
        f.line(GRAIN, o(3,7), o(8,2-5*d), o(12,4-5*d), o(10,7-5*d), w=2)
    elif a == 'weave':
        def p(x,y):
            return rig.point(x+(0 if rig.front else 14), y)
        for x in range(-10,11,2):
            f.line(WOOL, p(x,43), p(x,65))
        for y in range(54,65,2):
            f.line(TEAL if y%4 else GRAIN, p(-11,y), p(11,y), w=2)
        for y in (42,66):
            _shaft(f,p(-12,y),p(12,y))
        f.poly(HIDE, p(w*8-7,52), p(w*8,49), p(w*8+7,52), p(w*8,54), border=INK)
    elif a == 'sew':
        f.poly(TEAL, o(-8,-1), o(3,-3), o(6,9), o(-6,12), border=INK)
        f.line(WOOL, main, m(4,6), o(-3,3))
        f.line(EDGE, m(-2,-3), m(3,4))
        for y in (3,6,9):
            f.line(WOOL,o(-3,y),o(-2,y+1))
    elif a == 'tan':
        f.poly(HIDE,o(-15,-4),o(1,-6),o(-2,4),o(2,15),o(-19,14),o(-15,4),border=INK)
        f.line(GRAIN,o(-14,-3),o(-13,5),o(-17,13))
        f.line(INK,m(-5,3),m(6,1),w=5)
        f.line(EDGE,m(-5,3),m(6,1),w=2)
    elif a in ('brew','grind'):
        lip = 1 if a == 'grind' else -1
        def bowl(x,y):
            return o(x*lip,y)
        f.poly(STEEL if a=='grind' else HIDE,bowl(-2,-2),bowl(19,-2),
               bowl(14,8),bowl(3,8),border=INK)
        f.line(WOOL if a=='grind' else GRAIN,bowl(0,-1),bowl(17,-1),w=2)
        _shaft(f, m(0,-5), bowl(9+4*w,0), 7 if a=='grind' else 4)
        if a=='brew':
            for i in (2,6,12):
                f.dot(WOOL,bowl(i+2*r,-4-(i+rig.phase)%9),2)
    elif a == 'smelt':
        f.line(INK,main,off,o(7,2),w=5)
        f.line(STEEL,main,off,o(7,2),w=2)
        f.poly(HIDE,o(0,-4),o(13,-2),o(8,6),o(1,6),border=INK)
        f.line(EMBER,o(2,-3),o(12,-2),w=3)
        if d > .4:
            f.line(EMBER,o(12,-2),o(16,3),o(16,4+11*d),w=3)
            f.dot(PAPER,o(16,5+11*d),2)
    elif a == 'pump':
        pivot = rig.point(20 if rig.front else 30, 51)
        f.line(INK, pivot, main, w=6)
        f.line(STEEL, pivot, main, w=3)
        f.dot(INK,pivot,5)
        f.dot(BRASS,pivot,3)
        f.dot(INK,pivot)
    elif a == 'survey':
        f.poly(STEEL, o(-4,2), o(3,-4), o(8,0), o(5,5), o(-3,6), border=INK)
        f.line(EDGE, o(-3,2), o(3,-3), o(6,-1))
        f.line(INK,m(-3,-3),m(5,7),w=4)
        f.line(GRAIN,m(-3,-3),m(5,7),w=2)
        f.line(STEEL,m(1,9),m(9,4),w=4)


def finish(f, rig):
    a = rig.action
    main, off = rig.hands[-1], rig.hands[1]
    def m(x,y):
        return rig.offset(main,x,y)
    def o(x,y):
        return rig.offset(off,x,y)
    if a in ('sit','kneel','mourn','warm'):
        return
    if a == 'pray':
        for x in range(-3,7,2):
            f.dot(BRASS,m(x,7-abs(x-2)),1)
        f.dot(BRASS,m(2,10),2)
    elif a == 'write':
        f.poly(PAPER,o(-17,-8),o(1,-9),o(3,4),o(-15,6),border=INK)
        for y in (-4,-1,2):
            f.line(HIDE,o(-13,y),o(-5+rig.phase%4,y-1))
        f.line(INK,m(3,5),m(-4,-8),w=2)
        f.poly(EDGE,m(-3,-4),m(-8,-12),m(-3,-11),m(-1,-7))
    elif a == 'trade':
        f.dot(INK,o(1,4),7)
        f.dot(HIDE,o(1,4),6)
        f.line(BRASS,o(-4,1),o(5,1),w=2)
        f.dot(INK,m(4,-2),5)
        f.dot(BRASS,m(4,-2),4)
        f.dot(PAPER,m(3,-3),2)
    elif a == 'eat_meal':
        f.poly(TIMBER,o(-10,-2),o(5,-2),o(2,5),o(-7,5),border=INK)
        f.line(EMBER,o(-9,-2),o(4,-2),w=2)
        f.line(STEEL,m(-4,1),m(5,-2),w=2)
        f.dot(EDGE,m(5,-2),2)
    elif a == 'bandage':
        f.line(WOOL,o(0,0),o(6,0),w=8)
        for i in (0,3,6):
            f.line(EDGE,o(i,-4),o(i-1,3))
        f.line(WOOL,o(4,0),main,w=3)
        f.dot(EDGE,m(0,1),4)
    elif a.endswith('_livestock') or a in ('milk','shear'):
        _livestock(f,rig,main,off)
    else:
        _workshop(f,rig,main,off)
    fingers(f,main)
    fingers(f,off)

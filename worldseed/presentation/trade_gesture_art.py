"""Small hand props attached to the projected wrists. No world fixtures or stock."""
from .character_attire import INK, HIDE, BRASS, WOOL
from .character_tailoring import fingers
from . import trade_rig
from .work_art import EDGE, EMBER, FOAM, GRAIN, STEEL, TIMBER, WATER, _shaft, _tool_color

TEAL = (52, 123, 126)
PAPER = (247, 226, 169)
CORD = (196, 142, 65)


def _pail(f, p, contents):
    f.poly(TIMBER, p(-8,0), p(8,0), p(6,12), p(-6,12), border=INK)
    for x in (-4,0,4):
        f.line(HIDE, p(x,2), p(x,10))
    f.line(_tool_color(f,'bucket'), p(-6,9), p(6,9), w=2)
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
        f.line(_tool_color(f,'brush',fallback=TIMBER), m(-6,1), m(6,1), w=3)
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
            f.line(_tool_color(f,'shears',fallback=EDGE), m(1,3*i), m(7,0), m(16,-gap*i))
        f.dot(BRASS,m(7,0),2)


def _loom_frame(f, p):
    for side in (-1,1):
        _shaft(f,p(side*17,-29),p(side*17,27),6)
        _shaft(f,p(side*13,26),p(side*21,26))
    for y in (-26,8,20):
        _shaft(f,p(-19,y),p(19,y))
        for side in (-1,1):
            f.dot(BRASS,p(side*17,y))


def _warp(f, p, i):
    for x in range(-12,13,3):
        f.line(WOOL,p(x,-23),p(x,-7))
    f.poly(TEAL,p(-14,-8),p(14,-8),p(14,6),p(-14,6),border=INK)
    for y in (-6,4):
        f.line(PAPER,p(-13,y),p(13,y))
    for x in (-10,-5,0,5,10):
        f.line(GRAIN,p(x-2,-1),p(x,-4),p(x+2,-1),p(x,2),p(x-2,-1))
    # Thread passes through the warp, then the batten packs it into the cloth.
    y = -19 + trade_rig.BEATER[i]
    _shaft(f,p(-15,y),p(15,y),4)


def _weave(f, p, rig):
    i = rig.phase
    x = trade_rig.SHUTTLE[i]
    if rig.at_target:
        # Only a shuttle, yarn and bobbin travel with the weaver. The warp
        # and textile belong to the actual loom already visible in the scene.
        spool = -11 if x > 0 else 11
        y = -19 + trade_rig.BEATER[i]
        _shaft(f, p(spool-6,y), p(spool+6,y), 4)
        f.line(TEAL,p(spool-3,y),p(spool+3,y),w=8)
        f.line(PAPER,p(spool-3,y-3),p(spool+3,y-3))
        f.line(TEAL,p(spool,y+2),p((x+spool)/2,-7),p(x,-12),p(21,-8),w=2)
    else:
        _loom_frame(f,p)
        _warp(f,p,i)
        f.line(TEAL,p(-14 if i<4 else 14,-10),p(x,-12),w=2)
    f.poly(CORD,p(x-6,-12),p(x,-15),p(x+6,-12),p(x,-9),border=INK)
    f.line(PAPER,p(x-2,-12),p(x+2,-12),w=2)


def _bench(f, rig):
    def p(x,y):
        return trade_rig.station(rig,x,y)
    i = rig.phase
    if rig.action == 'weave':
        _weave(f,p,rig)
        return
    if not rig.at_target:
        _shaft(f,p(-17,19),p(17,19))
        for side in (-1,1):
            _shaft(f,p(14*side,6),p(19*side,27),6)
            f.dot(INK,p(side*17,19))
        _shaft(f,p(-20,7),p(20,7),7)
    if not rig.at_target or rig.action == 'plane':
        f.poly(CORD,p(-22,0),p(22,0),p(22,5),p(-22,5),border=INK)
        f.line(PAPER,p(-21,1),p(21,1))
        for x in (-16,16):
            f.line(INK,p(x,4),p(x,9),w=4)
            f.line(STEEL,p(x,4),p(x,8),w=2)

    if rig.action == 'saw':
        metal = _tool_color(f, 'saw')
        x = trade_rig.SAW_GRIP[i]
        end = x + trade_rig.SAW_SPAN
        frame = p(x,-1),p(x,-13),p(end,-13),p(end,-1)
        f.line(INK,*frame,w=4)
        f.line(metal,*frame,w=2)
        f.line(EDGE,p(x,-14),p(end,-14))
        f.line(INK,p(x,-2),p(end,-2),w=3)
        f.line(EDGE,p(x,-2),p(end,-2))
        for t in range(x+1,end,3):
            f.line(metal,p(t,-1),p(t+1,0))
        contact = end-2 if rig.at_target else 2
        f.line(HIDE,p(contact,0),p(contact,3),w=2)
        if 0<i<=4:
            for stride in (-1,1,2):
                f.dot(GRAIN,p(contact+stride*i,2+i*i//2+stride))
    else:
        x, lift = trade_rig.PLANE_GRIP[i], trade_rig.PLANE_LIFT[i]
        def plane(dx,dy):
            return p(x+dx,dy-lift)
        for dx in (-6,6):
            _shaft(f,plane(dx,-9),plane(dx,-3))
        metal = _tool_color(f, 'plane')
        f.poly(metal,plane(-5,-11),plane(-2,-11),plane(3,-1),plane(0,-1),border=INK)
        f.line(EDGE,plane(-4,-10),plane(0,-3))
        _shaft(f,plane(-10,-3),plane(10,-3),6)
        f.line(metal,plane(-10,0),plane(10,0))
        if 0<i<=4:
            f.line(PAPER,plane(1,-2),plane(0,-6-i),plane(4,-8-i),
                   plane(5,-5-i),plane(3,-5-i),w=2)


def _workshop(f, rig, main, off):
    a, w, r, d = rig.action, rig.wave, rig.reach, rig.drive
    def m(x,y):
        return rig.offset(main,x,y)
    def o(x,y):
        return rig.offset(off,x,y)
    if a in ('saw','plane','weave'):
        _bench(f,rig)
    elif a == 'sew':
        f.poly(TEAL, o(-8,-1), o(3,-3), o(6,9), o(-6,12), border=INK)
        f.line(WOOL, main, m(4,6), o(-3,3))
        f.line(_tool_color(f,'needle','awl',fallback=EDGE), m(-2,-3), m(3,4))
        for y in (3,6,9):
            f.line(WOOL,o(-3,y),o(-2,y+1))
    elif a == 'tan':
        f.poly(HIDE,o(-15,-4),o(1,-6),o(-2,4),o(2,15),o(-19,14),o(-15,4),border=INK)
        f.line(GRAIN,o(-14,-3),o(-13,5),o(-17,13))
        f.line(INK,m(-5,3),m(6,1),w=5)
        f.line(_tool_color(f,'scraper','stripper','knife',fallback=EDGE),m(-5,3),m(6,1),w=2)
    elif a in ('brew','grind'):
        lip = 1 if a == 'grind' else -1
        def bowl(x,y):
            return o(x*lip,y)
        f.poly(STEEL if a=='grind' else HIDE,bowl(-2,-2),bowl(19,-2),
               bowl(14,8),bowl(3,8),border=INK)
        f.line(WOOL if a=='grind' else GRAIN,bowl(0,-1),bowl(17,-1),w=2)
        handle = _tool_color(f,'pestle',fallback=TIMBER) if a=='grind' else TIMBER
        _shaft(f, m(0,-5), bowl(9+4*w,0), 7 if a=='grind' else 4, handle)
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
        f.line(_tool_color(f,'hammer'),m(1,9),m(9,4),w=4)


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

"""Pixel implements on the working figure's wrists. No extra scene objects."""
from math import cos, sin, tau

from .character_attire import INK
from .material_finishes import color
from .trade_motion import CYCLES as TRADE_CYCLES

STEEL = (122,150,158)
EDGE = (225,241,232)
TIMBER = (171,98,47)
GRAIN = (243,183,99)
FOAM = (204,249,235,230)
WATER = (83,172,181,193)
EMBER = (255,178,62)


def _tool_color(f, *names, fallback=STEEL):
    """Tint only the moving prop in use, never a fixture or an unrelated weapon."""
    material = f.look.material()
    if material and (f.pose.implement or dict(f.look.gear).get('hand', '').endswith(names)):
        return color(material)
    return fallback


def _shaft(f, base, tip, width=5, handle=TIMBER):
    f.line(INK,base,tip,w=width)
    f.line(handle,base,tip,w=width-2)
    f.line(GRAIN,(base[0]-1,base[1]),(tip[0]-1,tip[1]))


def _chips(f, rig, contact, color):
    if rig.phase not in (5,6,7):
        return
    dt = rig.phase-5
    for dx,dy in ((-3,-5),(-6,-2),(2,-4)):
        point = rig.offset(contact,dx*(dt+1),dy*(dt+1)+dt*dt)
        f.line(color,point,rig.offset(point,dx*.45,dy*.45),w=2 if dt<2 else 1)


def _impact(f, rig):
    a, h = rig.action, rig.handle
    tool=f.pose.implement
    hammer = a in ('build','craft')
    length = 15 if hammer else 20 if a == 'chop' else 23
    def blade(x,y):
        return h(length+x,y)
    if hammer:
        # The workpiece stays in the off hand while the hammer head meets
        # the far end. A board and a hot billet read differently at map size.
        p = rig.point
        y = 62 if a == 'build' else 76
        metal = a == 'craft'
        f.poly(STEEL if metal else TIMBER,p(15,y-4),p(40,y-1),p(41,y+4),
               p(16,y+2),border=INK)
        f.line(EDGE if metal else GRAIN,p(17,y-3),p(38,y),w=2)
        if metal:
            f.line(EMBER,p(29,y),p(39,y+1),w=3)
            f.line((255,236,151),p(32,y-1),p(39,y))
        else:
            f.line(STEEL,p(34,y-5),p(34,y+1),w=2)
            f.line(EDGE,p(32,y-5),p(36,y-5))
    if tool and a in ('chop','mine') and tool!='core:tensioned_timber_saw':
        from .field_gear import held
        if held(f,tool,h(0),blade(2,0),12,24,facing=rig.direction,material=f.look.material()):
            _chips(f,rig,blade(0,7),EMBER if a=='mine' else GRAIN)
            return
    _shaft(f,h(-5 if hammer else -13),blade(1,0))
    f.line(INK,h(7),h(3),w=4)
    f.line(GRAIN,h(6),h(5),w=3)
    if a == 'chop':
        if tool=='core:tensioned_timber_saw':
            f.line(INK,h(-10,0),h(-10,9),h(20,9),h(20,0),w=5)
            f.line(TIMBER,h(-10,0),h(-10,9),h(20,9),h(20,0),w=3)
            f.line(_tool_color(f,'saw'),h(-10,10),h(20,10),w=3)
            for x in range(-9,20,3):
                f.line(EDGE,h(x,10),h(x+1,12))
        elif tool=='core:stone_axe':
            f.poly((131,116,105),blade(-5,-4),blade(2,-4),blade(5,7),
                   blade(-2,10),blade(-6,6),border=INK)
            f.line(EDGE,blade(-5,6),blade(-2,9),blade(4,7))
            for x in (-4,-2,0):
                f.line(GRAIN,blade(x,-3),blade(x+2,3))
        elif tool=='core:splitting_maul':
            f.poly(STEEL,blade(-5,-7),blade(4,-7),blade(4,10),blade(-5,10),border=INK)
            f.line(EDGE,blade(-4,-5),blade(3,-5),blade(3,9))
        else:
            f.poly(STEEL,blade(-3,-5),blade(3,-5),blade(3,0),blade(6,8),
                   blade(3,11),blade(-6,12),blade(-3,3),border=INK)
            f.line(EDGE,blade(4,8),blade(2,10),blade(-5,11),w=2)
            f.line(EDGE,blade(-2,-4),blade(2,-4))
    elif a == 'mine':
        iron = (131,116,105) if tool=='core:stone_pick' else EDGE if tool=='core:steel_pick' else STEEL
        f.poly(iron,blade(-6,-12),blade(1,-7),blade(3,-2),blade(3,3),
               blade(-1,9),blade(-7,12),blade(-2,4),blade(-2,-5),border=INK)
        f.line(EDGE,blade(-3,-9),blade(1,-5),blade(1,4),blade(-3,9))
    elif a == 'till':
        f.poly(_tool_color(f,'hoe','spade','fork','mattock'),blade(-3,-3),blade(2,-3),blade(3,9),blade(-6,11),border=INK)
        f.line(EDGE,blade(-5,10),blade(2,8),w=2)
    else:
        f.poly(_tool_color(f,'hammer','sledge','mallet'),blade(-5,-6),blade(4,-6),blade(4,7),blade(-5,7),border=INK)
        f.line(EDGE,blade(-4,-5),blade(3,-5),blade(3,5))
        f.line(INK,blade(-4,4),blade(3,4))
        f.line(EDGE,blade(-4,6),blade(3,6))
    f.dot(INK,blade(0,0),2)
    f.dot(GRAIN,blade(0,0))
    _chips(f,rig,blade(0,7),EMBER if a in ('mine','craft') else GRAIN)


def _salvage(f, rig):
    h = lambda x,y: rig.offset(rig.hands[-1],x,y)
    p = rig.point
    f.poly((140,72,42),p(9,70),p(30,70),p(29,78),p(8,78),border=INK)
    f.line(GRAIN,p(10,71),p(29,71),w=2)
    f.line(STEEL,p(26,71),p(25,77),w=3)
    f.poly(_tool_color(f,'driver','saw'),h(2,-3),h(23,1),h(22,6),h(2,5),border=INK)
    for dx in range(4,22,3):
        f.line(EDGE,h(dx,4),h(dx+1,6))
    f.line(EDGE,h(4,-1),h(21,2))
    f.line(INK,h(-1,-4),h(2,6),w=6)
    f.line(GRAIN,h(-1,-3),h(2,6),w=3)
    _chips(f,rig,p(24,70),GRAIN)


def _ripples(f, rig, center, width):
    x,y = center
    for i in range(2):
        wave = (rig.phase/8+.5*i) % 1
        w = round(width*(.67+.33*wave))
        h = round(3+4*wave)
        color = (*FOAM[:3],round(226-124*wave))
        f.d.arc(f.image,color,(x-w,y-h,w*2,h*2),3.3,5.75,2)
        f.d.arc(f.image,WATER,(x-w,y-h,w*2,h*2),.05,1.02,1)
    for dx in (-.78,.4):
        ox = x+round(width*dx)
        f.line(FOAM,(ox,y+1),(ox+5,y+1))


def _casting_line(f, rig, tip):
    bob = rig.bobber()
    # The loop of slack follows the float overhead, then straightens on landing.
    control = rig.point(*((40,56),(39,21),(28,8),(-4,-4),
                          (9,-4),(42,8),(42,43),(39,52))[rig.phase])
    def arc(t):
        return tuple(round((1-t)**2*a + 2*t*(1-t)*b + t*t*c)
                     for a,b,c in zip(tip,control,bob))
    f.line((229,238,206,223),tip,*(arc(i/8) for i in range(1,8)),bob)
    if rig.phase in (0,7):
        _ripples(f,rig,bob,7)
    if rig.phase == 7:
        for x,y in ((-6,-7),(-4,-4),(6,-5)):
            f.line(FOAM,rig.offset(bob,x,y),rig.offset(bob,x*.7,y+2),w=2)
    f.dot(INK,bob,3)
    f.dot((229,70,43),bob,2)
    f.line(EDGE,rig.offset(bob,-1,-2),rig.offset(bob,1,-2))


def _fishing(f, rig):
    h, p = rig.handle, rig.point
    tool=f.pose.implement
    if rig.action == 'fish':
        rod = rig.rod
        shaft = tuple(rod(x) for x in (9,14,19,23,27))
        _shaft(f,h(-12),h(10),4)
        f.line(INK,*shaft,w=3)
        f.line(_tool_color(f,'rod',fallback=GRAIN),*shaft)
        if tool=='core:reed_rod':
            for x in (8,14,20):
                f.line((114,135,73),rod(x,-1),rod(x,2))
        else:
            f.dot(INK,h(-1,5),4)
            f.dot(_tool_color(f,'rod'),h(-1,5),3)
            f.dot(EDGE,h(-1,5))
            if tool in ('core:jointed_fishing_rod','core:spring_tension_fishing_rod'):
                f.dot(INK,rod(15),2)
                f.dot(GRAIN,rod(15))
            if tool=='core:spring_tension_fishing_rod':
                f.line(_tool_color(f,'rod'),h(-9,-1),h(11,-1),w=2)
                f.dot(GRAIN,h(-1,5),2)
        _casting_line(f,rig,shaft[-1])
    elif rig.action in ('spear','net'):
        _shaft(f,h(-19),h(18),4)
        if rig.action == 'spear':
            metal = _tool_color(f,'spear','trident')
            if tool=='core:barbed_fishing_trident':
                f.line(INK,h(17,-5),h(17,5),w=4)
                f.line(metal,h(17,-5),h(17,5),w=2)
                for tine in (-5,0,5):
                    f.line(INK,h(17,tine),h(28,tine),w=3)
                    f.line(EDGE,h(17,tine),h(28,tine))
                    f.line(EDGE,h(26,tine),h(24,tine-2))
            else:
                f.poly(metal,h(16,-4),h(29,0),h(16,4),border=INK)
                f.line(EDGE,h(17,-2),h(27,0))
        else:
            for i in range(-6,7,3):
                f.line(GRAIN,h(14,i),h(25,i*.6))
                f.line(_tool_color(f,'net'),h(19+i,-6),h(19+i,6))
            f.line(INK,h(13,-9),h(24,-6),h(27,0),h(24,6),h(13,9),h(13,-9),w=2)
        _ripples(f,rig,p(35,87),11)
    else:
        _ripples(f,rig,p(14,85),19)


def _swimmer(f, rig):
    # The water plane cuts the body, never the transparent bottom of a
    # resized standing sprite. A moving meniscus follows the active stroke.
    y = round(83+rig.reach*2)
    f.image.fill((0,0,0,0),(0,y,96,96-y))
    f.d.ellipse(f.image,(37,98,113,164),(18,y-3,60,10))
    _ripples(f,rig,(48,y),36)
    for side, hand in rig.hands.items():
        if hand[1] < 74:
            continue
        _ripples(f,rig,(hand[0],y),9)
        for i in range(3):
            x = hand[0]+side*(2+i*3)
            height = round(5+3*i+3*sin(tau*rig.phase/8+i))
            f.line(FOAM,(x,y-height),(x+1,y-height-2),w=2)
    f.line(WATER,(40,94),(50,94),(53,93),w=2)


def _details(f, rig):
    p, a = rig.point, rig.action
    main, off = rig.hands[-1], rig.hands[1]
    h = lambda x,y: rig.offset(main,x,y)
    if a == 'cut':
        f.poly(_tool_color(f,'knife','sickle','cleaver','flake'),h(0,1),h(4,-3),h(17,2),h(10,6),h(2,5),border=INK)
        f.line(EDGE,h(4,4),h(11,5),h(15,3))
    elif a in ('read','carry'):
        x,y = ((main[0]+off[0])//2,(main[1]+off[1])//2)
        q = lambda i,j: (x+i,y+j)
        if a == 'read':
            for sign in (-1,1):
                f.poly((145,64,35),q(0,-3),q(11*sign,-6),q(11*sign,4),q(0,7),border=INK)
                f.line((252,229,170),q(0,-2),q(9*sign,-5),w=2)
                f.line(GRAIN,q(3*sign,3),q(9*sign,1))
        else:
            f.poly(TIMBER,q(-9,-6),q(9,-6),q(9,7),q(-9,7),border=INK)
            f.line(GRAIN,q(-8,-5),q(8,-5),w=2)
            f.line(INK,q(-8,1),q(8,1))
            for dx in (-6,6):
                f.line(STEEL,q(dx,-5),q(dx,6),w=2)
    elif a in ('eat','drink'):
        f.dot(INK,main,5)
        f.dot(GRAIN if a=='eat' else STEEL,main,4)
        f.line(EDGE,h(-3,-3),h(3,-3))
    elif a == 'treat':
        f.line((229,216,184),off,main,w=4)
        f.dot(INK,main,4)
        f.dot(EDGE,main,3)
        f.dot(TIMBER,main)
    elif a == 'cook':
        f.line(TIMBER,h(1,-5),p(17,61),w=3)
        f.poly((62,76,81),p(6,56),p(29,56),p(25,66),p(11,66),border=INK)
        f.line(STEEL,p(7,57),p(28,57),w=2)
        for i in (0,8):
            x = 14+i
            f.line((229,227,211,173),p(x,54),p(x+3*rig.wave,49),p(x,44+2*rig.reach))
    elif a == 'water':
        f.poly(TIMBER,h(-6,2),h(6,2),h(5,12),h(-5,12),border=INK)
        f.line(_tool_color(f,'bucket'),h(-6,9),h(5,9),w=2)
        f.line(FOAM,h(-5,3),h(5,3),w=2)
    elif a == 'plant':
        f.line((138,164,82),p(11,89),p(11,78),p(16,76),w=2)
        f.poly((177,202,88),p(11,84),p(5,78),p(10,79))
    elif a == 'cast':
        for hand in (main,off):
            for i in range(3):
                angle = tau*(i/3+rig.phase/8)
                f.dot((200,236,247),rig.offset(hand,8*cos(angle),8*sin(angle)),2)


def _binding(f, rig):
    pull, brace = rig.hands[-1], rig.hands[1]
    end = rig.offset(brace, -11, -4)
    _shaft(f, end, rig.offset(brace, 9, 4), 7)
    for i in range(3):
        p = rig.offset(end, i*3+1, i-3)
        f.line(INK, p, rig.offset(p, -2, 7), w=3)
        f.line((237,207,138), p, rig.offset(p, -2, 6))
    knot = rig.offset(end, 6, 2)
    mid = rig.offset(knot, (pull[0]-knot[0])*rig.direction*.5-3*rig.drive,
                     (pull[1]-knot[1])*.5+4*rig.drive)
    f.line(INK, pull, mid, knot, w=3)
    f.line((255,227,158), pull, mid, knot)


def finish_work(f, rig):
    if rig.action in TRADE_CYCLES:
        from .trade_gesture_art import finish
        finish(f,rig)
    elif rig.action in ('chop','mine','till','build','craft'):
        _impact(f,rig)
    elif rig.action == 'handcraft':
        _binding(f,rig)
    elif rig.action == 'salvage':
        _salvage(f,rig)
    elif rig.action in ('fish','handfish','net','spear'):
        _fishing(f,rig)
    elif rig.action == 'swim':
        _swimmer(f,rig)
    else:
        _details(f,rig)

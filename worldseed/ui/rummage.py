"""A chestful of loose objects. Only the ordinary theft command can transfer a good."""
from dataclasses import dataclass
from math import cos, hypot, sin
from time import monotonic

from worldseed.core.rng import hash_u64
from worldseed.sim.commands import StealContainerCommand, StealMarketCommand
from worldseed.systems import rummage, skills
from .field_style import ART
from .pointer import WindowCloseRequested

SIZE = 720,564
MOUTH = 284,436
BAG = 360,493


def risk(speed):
    return min(100,max(0,round((speed-210)/5)))


@dataclass(frozen=True)
class Loose:
    item: str
    xy: tuple
    radius: int
    variant: int
    depth: int = 0


def scatter(sim,source,ids):
    """Stack scraps over and under the goods, leaving room for a steady lift."""
    def roll(*keys):
        return hash_u64(sim.seed,"rummage.layout.v3",source,sim.clock.minute,sim.turn,*keys)
    ids = sorted(ids,key=lambda iid:roll(iid))[:6]
    cells = sorted(range(15),key=lambda i:roll(i,"slot"))
    piles = []
    for i,cell in enumerate(cells):
        variation = roll(i,"style")
        iid = ids[i] if i<len(ids) else ""
        volume = sim.registry.items[iid].volume_ml if iid else variation%2400
        radius = min(23,16+round(volume**.333/2))
        x = 101 + (cell%5)*129 + variation%29-14
        y = 106 + (cell//5)*87 + (variation//29)%31-15
        piles.append(Loose(iid,(x,y),radius,variation))

    pieces = piles.copy()
    # Flat scraps can be picked by mistake, but the lifted piece passes
    # above them. Scatter them independently across the entire lining.
    flat = (3,5,7,8,10,12,15)
    for i in range(57):
        v = roll(i,"lining")
        a,b = 77+v%566,101+(v//577)%226
        if any(hypot(a-q.xy[0],b-q.xy[1])<21 for q in pieces):
            continue
        style = (v//1584)*1584+flat[v%len(flat)]*99+v%99
        pieces.append(Loose("",(a,b),0,style,-2))
    for i,center in enumerate(piles):
        x,y = center.xy
        if center.item:
            # Drape one loose scrap over the edge of each actual good.
            side = -1 if x>590 or (x>140 and roll(i,"edge")%2) else 1
            dy = 14 if y<130 else -14
            pieces.append(Loose("",(x+side*18,y+dy),9,roll(i,"cover"),1))
        for j in range(5+roll(i,"count")%4):
            v = roll(i,j,"scrap")
            # Broad silhouettes, smaller hard cores. A scrap that rests on
            # a good is already in contact and stays behind on lifting.
            angle = v%628/100 + j*2.4
            gap = 21+(v//701)%20
            a = max(69,min(651,round(x+cos(angle)*gap)))
            b = max(82,min(316,round(y+sin(angle)*gap)))
            radius = 7+(v//177)%6
            if min(abs(a-lane) for lane in (166,295,424,553))<radius+32 or b>315-radius:
                continue
            if any(q.radius and hypot(a-q.xy[0],b-q.xy[1])<19 for q in pieces):
                continue
            # Keep a route from every item into its nearest vertical aisle.
            if any(q.item and radius+q.radius<=hypot(a-q.xy[0],b-q.xy[1])
                   and abs(q.xy[0]-a)<92 and abs(q.xy[1]-b)<radius+q.radius+4 for q in piles):
                continue
            pieces.append(Loose("",(a,b),radius,v,1 if j%2==0 else -1))
    yield from sorted(pieces,key=lambda p:p.depth)


def pick(pieces,images,point):
    """The top visible pixel wins, including a scrap lying over real cargo."""
    for piece in reversed(pieces):
        icon = images[piece]
        box = icon.get_rect(center=piece.xy)
        if box.collidepoint(point) and icon.get_at((point[0]-box.x,point[1]-box.y)).a>=48:
            return piece


def collision(start, end, held, pieces):
    """Sweep along every movement, including a single fast release event."""
    dx,dy = end[0]-start[0],end[1]-start[1]
    n = max(1,round(hypot(dx,dy)/3))
    r = held.radius
    for i in range(n+1):
        x,y = start[0]+dx*i/n,start[1]+dy*i/n
        if (x<44+r or x>676-r or y<54+r or
                y>374-r and y<428+r and not MOUTH[0]+r<x<MOUTH[1]-r):
            return "rim"
        if y>546 or y>411 and not 252+r<x<468-r:
            return "drop"
        if any(p.radius and p!=held and (x-p.xy[0])**2+(y-p.xy[1])**2 < (r+p.radius)**2
               and (not p.depth or hypot(p.xy[0]-held.xy[0],p.xy[1]-held.xy[1])>=r+p.radius)
               for p in pieces):
            return "clutter"
    return ""


def artwork(t,pieces):
    pg = t.pg
    base = pg.Surface(SIZE,pg.SRCALPHA)
    base.blit(pg.transform.scale(pg.image.load(str(ART/"gatehouse/coffer.png")),(720,432)),(0,0))
    scrap = pg.image.load(str(ART/"gatehouse/clutter.png"))
    bag = pg.image.load(str(ART/"sprites/ui/gpu_controls/inventory.png"))
    base.blit(pg.transform.smoothscale(bag,(154,154)),(283,407))
    pg.draw.rect(base,(50,29,23),(284,367,152,80),border_radius=15)
    # The opening physically interrupts the front rail of the chest.
    for y in range(373,424,7):
        pg.draw.line(base,(63,37,26),(290,y),(429,y+4),2)
    for x in MOUTH:
        pg.draw.line(base,(96,55,30),(x,372),(x,438),11)
        for y in (376,402,425):
            pg.draw.circle(base,(232,184,102),(x,y),4)
        pg.draw.line(base,(194,144,74),(x,373),(x,437),4)
    pg.draw.ellipse(base,(181,116,53),(276,415,168,48))
    pg.draw.ellipse(base,(28,16,18),(282,420,156,35))
    # The glint from the lid shifts over the lining with each new search.
    light = pg.Surface((612,298),pg.SRCALPHA)
    for r in range(310,9,-10):
        pg.draw.circle(light,(251,153,89,(310-r)//14),(pieces[0].variant%612,119),r)
    base.blit(light,(54,64))
    images = {}
    for piece in pieces:
        side = 2*piece.radius+(17 if piece.depth else 15)
        if not piece.radius:
            side = 32+piece.variant%21
        j = (piece.variant//99)%16
        image = t._panel_item_sprite(piece.item,(0,0,side+8,side+8)) if piece.item else None
        if image is None:
            image = scrap.subsurface(((j%4)*64,(j//4)*64,64,64))
        image = pg.transform.rotate(image,int(piece.variant%121)-60)
        image = image.subsurface(image.get_bounding_rect(min_alpha=15))
        size = image.get_rect().fit(0,0,side,side).size
        images[piece] = pg.transform.smoothscale(image,size)
    return base,images


def play(ctx,t,goods,*,town=None,container=None,market_uid=""):
    pg,sim = t.pg,ctx.sim
    ids = sorted(i for i,count in goods.items() if count>0 and i in ctx.registry.items)
    if not ids:
        return "Nothing left here."
    if sim.state.player_hunting_stance!="stalk":
        return "Select Sneak mode before stealing."
    source = market_uid or (town or container).uid
    pieces = list(scatter(sim,source,ids))
    base,images = artwork(t,pieces)
    saved = t.screen.copy()
    area = t.screen.get_rect().inflate(-16,-16)
    box = pg.Rect(0,0,*SIZE).fit(area)
    if box.w>936:
        box.size = 936,733
    box.center = area.center
    sound = getattr(t,"_local_sound",None)
    held = None
    cursor = (0,0)
    peak = distance = 0
    title = "Lift goods through the gap into your pack   ·   Esc to leave"
    status = ""
    def shade(images):
        shadows = {p:icon.copy() for p,icon in images.items()}
        for shadow in shadows.values():
            shadow.fill((14,5,7,120),special_flags=pg.BLEND_RGBA_MULT)
        return shadows

    shadows = shade(images)

    def paint():
        canvas = base.copy()
        for piece in pieces:
            if piece==held:
                continue
            icon = images[piece]
            rect = icon.get_rect(center=piece.xy)
            canvas.blit(shadows[piece],rect.move(1,3))
            canvas.blit(icon,rect)
        label = t.small_font.render(title,True,(254,231,186))
        if label.get_width()>620:
            label = pg.transform.smoothscale(label,(620,max(12,round(label.get_height()*620/label.get_width()))))
        rect = label.get_rect(center=(360,28))
        pg.draw.rect(canvas,(19,37,32),rect.inflate(30,14),border_radius=6)
        canvas.blit(label,rect)
        if held:
            icon = images[held]
            canvas.blit(icon,icon.get_rect(center=tip))
            pg.draw.circle(canvas,(252,217,146),tip,held.radius+4,1)
        t.screen.fill((0,0,0,0),box)
        t.screen.blit(saved,box,box)
        t.screen.blit(pg.transform.scale(canvas,box.size),box)
        pg.display.flip()

    def fail(reason):
        nonlocal held,title,status
        loud = reason=="drop"
        if sound:
            sound.play("rattle",.8 if loud else .38)
        before_xp = sim.state.player_experience
        rummage.bump(sim,held.item or "scraps",reason)
        held = None
        message = {"drop":"It falls back with a crash!", "rim":"You knock the side of the chest.",
                "clutter":"The loose pieces clatter together."}[reason]
        title = status = f"{message}   ·   +{sim.state.player_experience-before_xp} XP"
        paint()

    try:
        paint()
        while True:
            event = pg.event.wait(16 if held else 0)
            if event.type in (pg.WINDOWCLOSE,pg.QUIT):
                raise WindowCloseRequested
            if event.type in (pg.WINDOWFOCUSLOST,pg.WINDOWRESIZED,pg.VIDEORESIZE):
                pg.event.post(event)
                return ""
            if (event.type==pg.KEYDOWN and event.key==pg.K_ESCAPE or
                    event.type==pg.MOUSEBUTTONDOWN and event.button==3):
                if held:
                    fail("drop")
                return status
            if event.type in (pg.MOUSEBUTTONDOWN,pg.MOUSEMOTION,pg.MOUSEBUTTONUP):
                cursor = tuple(max(-100,min(w+100,round((v-o)*w/n)))
                               for v,o,w,n in zip(event.pos,box.topleft,SIZE,box.size))
            now = monotonic()
            if not held:
                if event.type!=pg.MOUSEBUTTONDOWN or event.button!=1:
                    continue
                if not any(p.item for p in pieces):
                    continue
                held = pick(pieces,images,cursor)
                if not held:
                    continue
                if not held.item:
                    fail("clutter")
                    continue
                item = sim.registry.items[held.item]
                limit,amplitude,pace = rummage.control(sim.state,item,bool(sim.interiors.player_presence()),
                    skills.score(sim,"strength"),skills.score(sim,"dexterity"),sim.player_skill("stealing"))
                if item.mass_g>limit:
                    fail("drop")
                    continue
                title = f"{item.name}   ·   {item.mass_g} g / {limit} g"
                offset = held.xy[0]-cursor[0],held.xy[1]-cursor[1]
                peak = distance = 0
                start,tip,last = now,held.xy,cursor
                if sound:
                    sound.play("box",.19)
            age = now-start
            tremor = amplitude*min(1,age*7)
            point = (round(cursor[0]+offset[0]+tremor*sin(age*27)),
                     round(cursor[1]+offset[1]+tremor*cos(age*34)))
            if reason:=collision(tip,point,held,pieces):
                fail(reason)
                continue
            distance += hypot(last[0]-cursor[0],last[1]-cursor[1])
            peak = max(peak,distance/max(.11,age))
            last,tip = cursor,point
            if event.type==pg.MOUSEBUTTONUP and event.button==1:
                if not (295<=tip[0]<=425 and 424<=tip[1]<=546):
                    fail("drop")
                    continue
                noise = risk(peak-pace)
                before = goods.get(held.item,0)
                command = (StealMarketCommand(ctx.player_id,town.uid,held.item,noise=noise,
                                             via_minigame=True,market_uid=market_uid) if town else
                           StealContainerCommand(ctx.player_id,container.uid,held.item,noise=noise,via_minigame=True))
                before_xp = sim.state.player_experience
                sim.execute(command)
                if sound:
                    sound.play("rattle" if noise>50 else "box",.27)
                if goods.get(held.item,0)==before-1:
                    gained = sim.state.player_experience-before_xp
                    status = f"{item.name} added to pack   ·   Stolen   ·   +{gained} XP"
                    pieces.remove(held)
                    if not any(p.item for p in pieces):
                        remaining = [i for i in ids if goods.get(i,0)>0]
                        if remaining:
                            pieces = list(scatter(sim,source,remaining))
                            base,images = artwork(t,pieces)
                            shadows = shade(images)
                        else:
                            status += "   ·   Empty   ·   Esc to leave"
                else:
                    status = sim.log[-1].message if sim.log else "Could not take that item."
                title = status
                held = None
            if not pg.event.peek(pg.MOUSEMOTION):
                paint()
    finally:
        t.screen.fill((0,0,0,0))
        t.screen.blit(saved,(0,0))

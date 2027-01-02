"""A single, noisy lift. Only the ordinary theft command can transfer a good."""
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


def scatter(sim,source,ids):
    """All slots share spacing, visual scale, rotations and shadow treatment."""
    def roll(*keys):
        return hash_u64(sim.seed,"rummage.layout.v2",source,sim.clock.minute,sim.turn,*keys)
    ids = sorted(ids,key=lambda iid:roll(iid))[:6]
    cells = sorted(range(15),key=lambda i:roll(i,"slot"))
    for i,cell in enumerate(cells):
        variation = roll(i,"style")
        iid = ids[i] if i<len(ids) else ""
        volume = sim.registry.items[iid].volume_ml if iid else variation%2400
        radius = min(23,16+round(volume**.333/2))
        # Keep clear paths down each aisle even for the widest cargo.
        x = 101 + (cell%5)*129 + variation%21-10
        y = 103 + (cell//5)*88 + (variation//21)%29-14
        yield Loose(iid,(x,y),radius,variation)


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
        if any(p!=held and (x-p.xy[0])**2+(y-p.xy[1])**2 < (r+p.radius)**2 for p in pieces):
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
        side = 2*piece.radius+6
        j = (piece.variant//99)%16
        image = t._panel_item_sprite(piece.item,(0,0,side+8,side+8)) if piece.item else None
        if image is None:
            image = scrap.subsurface(((j%4)*64,(j//4)*64,64,64))
        image = pg.transform.rotate(image,int(piece.variant%121)-60)
        image = image.subsurface(image.get_bounding_rect(min_alpha=15))
        size = image.get_rect().fit(0,0,side,side).size
        images[piece] = pg.transform.smoothscale(image,size)
    return base,images


def play(ctx,t,goods,*,town=None,container=None):
    pg,sim = t.pg,ctx.sim
    ids = sorted(i for i,count in goods.items() if count>0 and i in ctx.registry.items)
    if not ids:
        return "Nothing left here."
    if sim.state.player_hunting_stance!="stalk":
        return "Select Sneak mode before stealing."
    pieces = tuple(scatter(sim,(town or container).uid,ids))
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
    title = "Guide a piece through the opening to your pack"
    def paint():
        canvas = base.copy()
        for piece in pieces:
            if piece==held:
                continue
            icon = images[piece]
            canvas.blit(icon,icon.get_rect(center=piece.xy))
        label = t.small_font.render(title,True,(254,231,186))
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
        loud = reason=="drop"
        if sound:
            sound.play("rattle",.8 if loud else .38)
        rummage.bump(sim,held.item or "scraps",reason)
        return {"drop":"It falls back with a crash!", "rim":"You knock the side of the chest.",
                "clutter":"The loose pieces clatter together."}[reason]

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
                return fail("drop") if held else ""
            if event.type in (pg.MOUSEBUTTONDOWN,pg.MOUSEMOTION,pg.MOUSEBUTTONUP):
                cursor = tuple(max(-100,min(w+100,round((v-o)*w/n)))
                               for v,o,w,n in zip(event.pos,box.topleft,SIZE,box.size))
            now = monotonic()
            if not held:
                if event.type!=pg.MOUSEBUTTONDOWN or event.button!=1:
                    continue
                held = next((p for p in pieces if hypot(p.xy[0]-cursor[0],p.xy[1]-cursor[1])<=p.radius+4),None)
                if not held:
                    continue
                if not held.item:
                    return fail("clutter")
                item = sim.registry.items[held.item]
                limit,amplitude,pace = rummage.control(sim.state,item,bool(sim.interiors.player_presence()),
                    skills.score(sim,"strength"),skills.score(sim,"dexterity"),sim.player_skill("stealing"))
                if item.mass_g>limit:
                    return fail("drop")
                title = f"{item.name}   ·   {item.mass_g} g / {limit} g"
                offset = held.xy[0]-cursor[0],held.xy[1]-cursor[1]
                start,tip,last = now,held.xy,cursor
                if sound:
                    sound.play("box",.19)
            age = now-start
            tremor = amplitude*min(1,age*7)
            point = (round(cursor[0]+offset[0]+tremor*sin(age*27)),
                     round(cursor[1]+offset[1]+tremor*cos(age*34)))
            if reason:=collision(tip,point,held,pieces):
                return fail(reason)
            distance += hypot(last[0]-cursor[0],last[1]-cursor[1])
            peak = max(peak,distance/max(.11,age))
            last,tip = cursor,point
            if event.type==pg.MOUSEBUTTONUP and event.button==1:
                if hypot(tip[0]-BAG[0],tip[1]-BAG[1])>56:
                    return fail("drop")
                noise = risk(peak-pace)
                command = (StealMarketCommand(ctx.player_id,town.uid,held.item,noise=noise) if town else
                           StealContainerCommand(ctx.player_id,container.uid,held.item,noise=noise))
                sim.execute(command)
                if sound:
                    sound.play("rattle" if noise>50 else "box",.27)
                return sim.log[-1].message if sim.log else ""
            if not pg.event.peek(pg.MOUSEMOTION):
                paint()
    finally:
        t.screen.fill((0,0,0,0))
        t.screen.blit(saved,(0,0))

"""Render progress on the SDL thread while one worker prepares the world."""
from concurrent.futures import ThreadPoolExecutor
from math import cos, sin
from time import monotonic

from worldseed.config import PACKAGE_ROOT
from .arrival_landscape import Painting, blend
from .pointer import WindowCloseRequested

CREATING = (
    "Teaching the rivers to run downhill.",
    "Convincing the hills to stay put.",
    "Counting trees. One of them moved.",
    "Putting a bend in the long road.",
    "Convincing the wolves to take turns.",
    "Fitting the last stone into the bridge.",
    "Giving every baker a secret recipe.",
    "Asking the innkeeper for directions.",
    "Checking the market scales. Twice.",
    "Hanging fresh gossip on the town board.",
    "Untangling the fishing lines.",
    "Waking the rooster before he wakes us.",
)
RETURNING = (
    "Finding your place in the story.",
    "Shaking the dust out of your boots.",
    "Checking who still owes you a favor.",
    "Putting the kettle back on.",
    "Finding the page you dog-eared.",
    "Asking the crows what you missed.",
)


def message(creating, elapsed, value):
    if value >= 1:
        return "The road is yours."
    lines = CREATING if creating else RETURNING
    return lines[int(elapsed/3.8) % len(lines)]


GOLD, IVORY, INK = (245,199,118), (255,244,212), (9,23,30)


def ornament(pg, canvas, x, y, extent, radius):
    for side in (-1,1):
        pg.draw.line(canvas, (174,130,81), (x+side*radius*3,y), (x+side*extent,y))
    pg.draw.polygon(canvas, GOLD, [(x-radius,y),(x,y-radius),(x+radius,y),(x,y+radius)])


def mosaic(world=None, center=None, *, survey=None):
    """Private loader snapshot of already completed cells, never a world read by the renderer."""
    from worldseed.core.coords import split_world
    rows = []
    for i in range(-13,14):
        for j in range(-13,14):
            color = survey.get((i,j)) if survey else None
            if world is not None:
                key,x,y = split_world(center.moved(i*6,j*6))
                chunk = world.cache.peek(key)
                if chunk is not None:
                    tid = world.registry.terrain_id(chunk.get(x,y))
                    color = terrain_ink(tid)
            rows.append((max(abs(i),abs(j)),i,j,color))
    return tuple(sorted(rows, key=lambda row: (row[3] is None, *row[:3])))


def terrain_ink(tid):
    for names, ink in (
        (('deep','ocean'),(30,68,102)), (('river','water','lake','sea','stream'),(63,150,182)),
        (('ice','snow','glacier'),(225,237,222)), (('desert','sand','beach','dune'),(222,183,114)),
        (('forest','wood','pine','jungle'),(45,91,69)), (('marsh','swamp'),(69,113,104)),
        (('mountain','stone','rock','cliff','cave'),(143,134,123)), (('road','path'),(166,122,83)),
        (('hill','shrub'),(108,130,71)), (('steppe','savanna'),(191,168,86))):
        if any(name in tid for name in names):
            return ink
    return (143,172,92)


class LoadingArt:
    def __init__(self, term, creating):
        self.term = term
        self.creating = creating
        self.start = monotonic()
        self.plates = {}
        self.fonts = {}
        self.cells = mosaic()
        self.logo = term.pg.image.load(str(PACKAGE_ROOT / "assets" / "worldseed.png"))

    def text(self, canvas, text, x, y, size, color, serif=False, width=0):
        key = size, serif
        if key not in self.fonts:
            source = PACKAGE_ROOT / 'assets' / ('title.ttf' if serif else 'body.ttf')
            self.fonts[key] = self.term.pg.font.Font(str(source), size)
        font = self.fonts[key]
        label = self.term._fit_ui_text(text, font, width or canvas.get_width())
        surface = font.render(label, True, color)
        canvas.blit(surface,surface.get_rect(center=(x,y)))

    def painting(self, mode, seconds):
        if mode not in self.plates:
            self.plates[mode] = Painting(self.term.pg,mode)
        return self.plates[mode].frame(seconds)

    def draw(self, value, *, elapsed=None):
        term = self.term
        screen, pg = term.screen, term.pg
        w,h = screen.get_size()
        elapsed = monotonic()-self.start if elapsed is None else elapsed
        still = term._reduced_motion
        t = 0 if still else elapsed
        if "firstlight" not in self.plates:
            dawn = pg.image.load(str(PACKAGE_ROOT/"assets"/"gatehouse"/"firstlight.png"))
            for i in range(265):
                veil = pg.Surface((1,288),pg.SRCALPHA)
                veil.fill((6,17,25,round(226*min(1,(265-i)/85))))
                dawn.blit(veil,(i,0))
            self.plates["firstlight"] = dawn
        scene = self.plates["firstlight"].copy()
        if not still:
            for k in range(64):
                x = 220+int((k*79+5*sin(k+t))%292)
                y = int((k*43+t*(6+k%8))%288)
                scene.set_at((x,y), (202,225,236))
        if screen.get_masks()==scene.get_masks():
            pg.transform.scale(scene,(w,h),screen)
        else:
            screen.blit(pg.transform.scale(scene,(w,h)),(0,0))

        scale = min(w/1280,h/720)
        def n(a):
            return max(1,round(a*scale))
        cx,cy = round(w*.248), round(h*.49)
        self.text(screen,"Worldseed",cx,cy-n(244),n(58),IVORY,True)
        ornament(pg,screen,cx,cy-n(200),n(135),n(5))
        pitch = n(10)
        r = pitch*13 + pitch//2
        dim = r*2+1
        cy -= n(16)
        edge = pg.Rect(cx-r-n(7),cy-r-n(7),dim+n(14),dim+n(14))
        pg.draw.rect(screen,INK,edge)
        pg.draw.rect(screen,(141,115,75),edge,1)
        for x,y in (edge.topleft,edge.topright,edge.bottomleft,edge.bottomright):
            pg.draw.rect(screen,GOLD,(x-n(2),y-n(2),n(5),n(5)))
        from .gatehouse import border
        border(pg, screen, edge.inflate(n(48),n(42)), "land")
        cells = getattr(term, '_loading_cells', None) or self.cells
        count = min(sum(c[-1] is not None for c in cells), round(len(cells)*value))
        for k,(_,i,j,color) in enumerate(cells):
            if k >= count:
                ink = (24,48,54)
            elif not still and value<1 and k > count-21:
                ink = blend(color,IVORY,(21-count+k)/23)
            else:
                ink = color
            x,y = cx+i*pitch,cy+j*pitch
            pg.draw.rect(screen,ink,(x-pitch//2,y-pitch//2,pitch,pitch))
            if k >= count or pitch < 6:
                continue
            seed = (i*53+j*37+i*j*11)%71
            e = pitch//3
            if color == (143,172,92):
                # Meadow hatching and tufts on the fair copy of the survey.
                if seed % 3:
                    pg.draw.rect(screen,blend(ink, (71,117,66) if seed%2 else IVORY,.13),
                                 (x-pitch//2,y-pitch//2,pitch,pitch))
                if seed%5 < 2:
                    tip = round(sin(t*2+seed)*e*.36)
                    for dx in (-e,0,e):
                        pg.draw.line(screen,(71,111,60),(x,y+e//2),(x+dx+tip,y-e+(abs(dx)//2)),n(1))
            elif color in ((30,68,102),(63,150,182)):
                wave = int(e*sin(t*2+seed))
                pg.draw.line(screen,blend(ink,IVORY,.47),(x-e,y+wave),(x+e,y+wave))
            elif color == (45,91,69):
                pg.draw.polygon(screen,(16,61,52),((x,y-e-1),(x-e,y+e),(x+e,y+e)))
                pg.draw.line(screen,(114,162,100),(x,y-e),(x-e,y+e))
            elif color in ((143,134,123),(225,237,222)):
                pg.draw.polygon(screen,(86,85,87),((x,y-e),(x-e,y+e),(x+e,y+e)))
                pg.draw.line(screen,IVORY,(x,y-e),(x+e,y+e))
            elif color!=(24,48,54):
                pg.draw.line(screen,blend(ink,INK,.19),(x-e,y+seed%3),(x,y-1))
            if k == count-1 and 0 < value < 1:
                pg.draw.circle(screen,IVORY,(x,y),e,1)
        if cells is self.cells or len({c[3] for c in cells}) <= 1:
            # Until a worker supplies real terrain use surveying instruments only.
            from math import cos, pi
            for radius in (4,7,10,12):
                pg.draw.circle(screen,(62,88,82),(cx,cy),pitch*radius,1)
            for j in range(48):
                a = j*pi/24
                r = pitch*(9 if not j%12 else 11)
                tip = cx+cos(a)*r,cy+sin(a)*r
                base = 2 if not j%6 else 8.4
                pg.draw.line(screen,GOLD if not j%6 else (112,133,105),
                             (cx+cos(a)*pitch*base,cy+sin(a)*pitch*base),tip,2)
            for j in range(4):
                a = j*pi/2+(0 if still else t*.6)
                pg.draw.circle(screen,IVORY,(cx+cos(a)*pitch*10,cy+sin(a)*pitch*10),max(2,pitch//4))
        badge = pg.transform.smoothscale(self.logo,(n(52),n(52)))
        screen.blit(badge,badge.get_rect(center=(cx,cy)))
        y = edge.bottom+n(40)
        label = "Weaving the world" if self.creating else "Returning home"
        self.text(screen,label+"  ·  "+str(int(value*100))+"%",cx,y,n(22),GOLD,True)
        self.text(screen,message(self.creating,elapsed,value),cx,y+n(40),max(12,n(21)),IVORY,
                  width=round(w*.46))
        ornament(pg,screen,cx,y+n(80),n(77),n(4))
        pg.display.flip()


class Progress:
    """One replaceable immutable status, independent of the chunk count."""
    handoff = True

    def __init__(self):
        self.latest = ("Preparing world", 0., "")
        self.database = None
        self.cells = ()

    def survey(self, world, center):
        # The regional surface is available before watersheds or chunks.
        # Sample the inner rings only, on the loader thread.
        self.base = {}
        if center.z == 0:
            for radius,i,j,_ in mosaic():
                if radius > 7:
                    break
                tid = world.generator.regional_terrain(center.moved(i*6,j*6))
                self.base[i,j] = terrain_ink(tid)
                if i == j == radius:
                    self.cells = mosaic(survey=self.base)

    def terrain(self, world, center):
        self.cells = mosaic(world, center, survey=getattr(self, 'base', None))

    def __call__(self, phase, value, detail=""):
        self.latest = (phase, min(1.,max(0.,float(value))), detail)


def poll(term, *, intro=False):
    pg = term.pg
    skip = False
    for event in pg.event.get():
        if event.type==pg.QUIT:
            raise WindowCloseRequested()
        if event.type in (pg.VIDEORESIZE,pg.WINDOWRESIZED):
            term._resize(getattr(event,"w",getattr(event,"x",term.width)),
                         getattr(event,"h",getattr(event,"y",term.height)))
            skip = True
        if intro and (event.type==pg.MOUSEBUTTONDOWN and event.button==1
                      or event.type==pg.KEYDOWN and event.key in (pg.K_ESCAPE,pg.K_SPACE,pg.K_RETURN)):
            skip = True
    return skip


def load(term, selection, prepare, announce, *, on_close=None):
    """Keep GL on its owner thread. Only the loader may touch SQLite until joined."""
    status = Progress()
    closing = False
    shown = 0.
    previous = monotonic()
    try:
        with ThreadPoolExecutor(max_workers=1,thread_name_prefix="world-preparation") as pool:
            job = pool.submit(prepare,selection,status)
            while not job.done():
                try:
                    poll(term)
                except WindowCloseRequested:
                    # Don't abandon an open SQLite transaction or repeat startup.
                    closing = True
                term._loading_cells = status.cells
                phase, value, detail = status.latest
                now = monotonic()
                # Ease discrete loader updates without claiming future progress.
                shown += max(0.,value-shown)*min(1.,(now-previous)*5.)
                previous = now
                announce(phase, min(shown,.999), detail)
                term.clock.tick(20 if not term._reduced_motion else 5)
        try:
            poll(term)
        except WindowCloseRequested:
            closing = True
        if job.exception() is not None:
            if closing:
                raise WindowCloseRequested()
            announce(*status.latest)
        result = job.result()
        term._loading_cells = status.cells
        if closing:
            if on_close is not None:
                on_close(result)
            raise WindowCloseRequested()
        announce(*status.latest)
        return result
    except BaseException:
        # Exiting the pool waits for the writer first, including on SDL errors.
        if status.database is not None:
            status.database.close()
        raise
    finally:
        term._loading_art = None
        term._loading_cells = ()

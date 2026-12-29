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


def mosaic():
    """A decorative relief inlaid one tile at a time, never a location preview."""
    rows = []
    inks = ((29,71,93),(42,115,135),(83,166,169),(223,190,129),
            (141,171,97),(87,137,85),(50,98,76),(129,125,115),(203,194,167),(250,239,200))
    for i in range(-13,14):
        for j in range(-13,14):
            r = (i*i+j*j)**.5
            # Tributaries, broken coast, two snowlines and one little green basin.
            coast = r + 1.8*sin(i*.7) + 1.4*cos(j*.56) + .8*sin((i-j)*.81)
            floor = 4.8 + 1.2*sin(i*.7+j*.38) + cos(j*.87)
            hills = max(0,5-abs(i+4)-abs(j+6)) + max(0,4-abs(i-6)-abs(j+4))
            river = abs(i-1-2.4*sin(j*.44))
            level = min(9,int(floor+hills))
            if coast > 10.5:
                level = max(0,3-int((coast-10.5)*.84))
            if river < (1.6 if j>5 else .74):
                level = min(level,1 if j>4 else 2)
            ink = inks[level]
            rank = max(abs(i),abs(j)) + .72*sin(i*14.6+j*45.1) + r*.23
            rows.append((rank,i,j,ink))
    return sorted(rows)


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
        cycle = (t / 14) + (0 if self.creating else 2)
        scene = self.painting(int(cycle)%3,t)
        if cycle%1 > .9:
            dusk = self.painting((int(cycle)+1)%3,t)
            dusk.set_alpha(round(2550*(cycle%1-.9)))
            scene.blit(dusk,(0,0))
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
        count = int(len(self.cells)*value)
        for k,(_,i,j,color) in enumerate(self.cells):
            if k >= count:
                ink = (24,48,54)
            elif not still and value<1 and k > count-21:
                ink = blend(color,IVORY,(21-count+k)/23)
            else:
                ink = color
            pg.draw.rect(screen,ink,(cx+i*pitch-pitch//2,cy+j*pitch-pitch//2,
                                    max(1,pitch-1),max(1,pitch-1)))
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

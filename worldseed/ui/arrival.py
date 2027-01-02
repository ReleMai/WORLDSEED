"""A single new-world camera move on the already admitted scene, before any clock."""
from math import cos, sin
from time import monotonic

from worldseed.config import PACKAGE_ROOT
from worldseed.systems import night_start, workshop_start
from .arrival_loading import GOLD, IVORY, ornament, poll

DURATION = 8.5
STORIES = {
    "wilderness": ("The first shelter", "The last tracks disappear into the undergrowth.",
                   "Your pack is empty. Gather branches and fiber before dark."),
    "village": ("A stranger at the gate", "You arrive with empty pockets and a whole village to meet.",
                "Ask a local for directions, or look for paid work on the town board."),
    workshop_start.POTTER: ("The potter’s cottage", "You know the village tongue. Your wheel is ready.",
                            "Right-click the wheel to shape your clay, then fire your piece in the kiln."),
    "capital": ("The capital", "Wagons crowd the road to the capital. You follow on foot.",
                "Find the market and learn what the city needs."),
    "bandit": ("By the outlaw fire", "You have a place in a road company and a price on your head.",
               "The fence buys stolen goods. Keep your lockpicks out of sight."),
    night_start.ORIGIN: ("Until sunrise", "You wake in the dark, bruised and empty-handed. Something is hunting you.",
                         "Put trees between you and your pursuers. Live to see dawn."),
}


def story(sim):
    state = sim.state
    if state.player_origin == workshop_start.ORIGIN:
        plan = sim.interiors.current_plan()
        info = state.casing_intel.get(plan.building_id) if plan else None
        notes = info.household_notes if info else {}
        trade = notes.get("occupation") or workshop_start.trade_for(sim.seed).name
        return (f"The {trade.lower()}’s shop", "Your neighbors know your name. Your tools are laid out.",
                "Open Crafting at your workstation to begin your first order.")
    return STORIES.get(state.player_origin, ("A new journey", "The road stretches out before you.",
                                             "The first step is yours."))


def ease(value):
    t = max(0.,min(1.,value))
    return t*t*(3-2*t)


def framing(seconds, still, width, height, actor_height, zoom_limit=5.4):
    """Screen-space camera scale, horizontal and vertical jolt, black opacity."""
    if still:
        return 1.,0.,0.,0
    t = ease((seconds-.35)/6.9)
    # A short, damped movement at first sight, never a recurring shake.
    jolt = max(0.,1-abs(seconds-.85)/.55)**2 * min(width,height)*.009
    start = min(5.4,zoom_limit,max(1.5,height*.39/max(1,actor_height)))
    return (start**(1-t),jolt*sin(seconds*54),jolt*cos(seconds*42),round(255*(1-ease(seconds/1.35))))


def viewport(size, player, frame):
    """Anchor near the player's chest, then settle on the ordinary foot position."""
    w,h = size
    x,y,actor_height = player
    zoom,dx,dy,_ = frame
    scale = min(1.,(zoom-1)*1.3)
    cx = w*.5 + dx
    cy = h*.5 + dy + scale*(zoom*actor_height*.46-h*.07)
    return round(cx-x*zoom),round(cy-y*zoom),round(w*zoom),round(h*zoom)


def caption(pg, size, lines):
    w,h = size
    overlay = pg.Surface(size,pg.SRCALPHA)
    for y in range(round(.54*h),h):
        alpha = round(246*ease((y/h-.54)/.33))
        pg.draw.line(overlay,(4,15,21,alpha),(0,y),(w,y))
    pg.draw.rect(overlay,(2,9,14,235),(0,0,w,round(.058*h)))
    pg.draw.rect(overlay,(3,12,16,245),(0,round(.942*h),w,h))
    scale = min(w/1120,h/630)
    def text(line, y, pt, ink, *, title=False, right=False):
        source = PACKAGE_ROOT / "assets" / ("title.ttf" if title else "body.ttf")
        size = max(11,round(pt*scale))
        font = pg.font.Font(str(source),size)
        if font.size(line)[0]>w*.93:
            size = max(1,int(size*w*.93/font.size(line)[0]))
            font = pg.font.Font(str(source),size)
        label = font.render(line,True,ink)
        box = label.get_rect(center=(w//2,round(y*h)))
        if right:
            box.right = w-round(.025*w)
        overlay.blit(font.render(line,True,(0,8,12)),box.move(0,2))
        overlay.blit(label,box)
    ornament(pg,overlay,w//2,round(.66*h),round(98*scale),max(2,round(4*scale)))
    text(lines[0],.722,36,GOLD,title=True)
    text(lines[1],.807,21,IVORY)
    text(lines[2],.86,21,IVORY)
    text("Space or click to skip",.969,15,GOLD,right=True)
    return overlay


class Shot:
    def __init__(self, term, ctx):
        self.term = term
        self.size = term.screen.get_size()
        self.still = term._reduced_motion
        self.vignette = caption(term.pg,self.size,story(ctx.sim))
        self.dark = term.pg.Surface(self.size)
        self.dark.fill((0,0,0))
        # Capture once through the same visibility, pose and equipment paths
        # as gameplay. Do not present the normal HUD before fading from black.
        term._preparing_arrival=True
        try:
            term.present_game(ctx.registry,ctx.world,ctx.entities,ctx.sim,ctx.player_id)
        finally:
            term._preparing_arrival=False
        self.gpu = getattr(term,"_post",None)
        self.zoom_limit = 5.4
        if self.gpu is not None:
            from worldseed.presentation.floor_cutaway import player_projection
            self.player = player_projection(term._snapshot)
            # A 4K close-up can exceed a driver's viewport limit. Reserve one
            # logical pixel for rounding before centering the actor.
            ow,oh = getattr(self.gpu,"output_size",self.size)
            mw,mh = self.gpu.ctx.info.get("GL_MAX_VIEWPORT_DIMS",(16384,16384))
            self.zoom_limit = max(1.,min(mw/ow-1/self.size[0],mh/oh-1/self.size[1]))
        else:
            interior = term._interior_context
            self.stage = interior["snapshot"] if interior else term._hover_map_snapshot
            w,h = self.stage.get_size()
            self.player = w/2,h/2,term._tile_px*1.55

    def frame(self, seconds):
        term = self.term
        w,h = self.size
        frame = framing(seconds,self.still,w,h,self.player[2],self.zoom_limit)
        if self.gpu is not None:
            x,y,width,height = viewport(self.size,self.player,frame)
            ow,oh = getattr(self.gpu,"output_size",self.size)
            # OpenGL's origin is the lower left. The world pass zooms as a
            # whole, keeping light, visibility masks and precipitation aligned.
            self.gpu.arrival_viewport = (round(x*ow/w),round((h-y-height)*oh/h),
                                         round(width*ow/w),round(height*oh/h))
            term.screen.fill((0,0,0,0))
        else:
            view = self.stage.get_rect()
            zoom = frame[0]*max(w/view.w,h/view.h)
            crop = term.pg.Rect(0,0,max(1,round(w/zoom)),max(1,round(h/zoom)))
            crop.center = (round(view.centerx-frame[1]/zoom),
                           round(view.centery-self.player[2]*.36*(1-1/frame[0])-frame[2]/zoom))
            crop.clamp_ip(view)
            term.screen.blit(term.pg.transform.scale(self.stage.subsurface(crop),self.size),(0,0))
        alpha = 1 if self.still else ease((DURATION-seconds)/1.1)
        self.vignette.set_alpha(round(255*alpha))
        term.screen.blit(self.vignette,(0,0))
        if frame[3]:
            self.dark.set_alpha(frame[3])
            term.screen.blit(self.dark,(0,0))
        term.pg.display.flip()

    def close(self):
        if self.gpu is not None:
            self.gpu.arrival_viewport = None


def play(term, ctx):
    if poll(term,intro=True):
        return
    shot = Shot(term,ctx)
    started = monotonic()
    try:
        while True:
            seconds = monotonic()-started
            if seconds>=DURATION or poll(term,intro=True):
                break
            shot.frame(seconds)
            term.clock.tick(10 if shot.still else 30)
    finally:
        shot.close()

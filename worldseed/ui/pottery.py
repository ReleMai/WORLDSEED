"""A wheel, the player's carrying bat and a kiln. Only a confirmed lift, load or collection commits."""
from math import cos, sin, pi

from worldseed.entities.components import Inventory
from worldseed.sim.commands import UseInteriorFurnitureCommand
from worldseed.systems import pottery as clay, kilns
from .field_style import ART, INK, DEEP, GOLD, CREAM, RULE, TIDE, SELECT, diamond, face
from .pointer import WindowCloseRequested
from .pottery_art import AXIS, BASE, draw_wheel
from .kiln_panel import draw_kiln

SIZE = 932, 602
TEAL, MUTED, CORAL = (110,218,182), (181,194,166), (243,145,104)
PANEL = (22,45,38)
START_RPM = 36
DRIVE_RPM_PER_SECOND = 24
TAP_RPM = 2


def sound(term, key):
    audio = getattr(term,"_local_sound",None)
    if audio:
        audio.play(key,.4)


class Bench:
    def __init__(self, ctx, t, fire=False, uid=None):
        self.ctx, self.t, self.pg = ctx,t,t.pg
        self.sim = ctx.sim
        self.canvas = t.pg.Surface(SIZE)
        self.piece = ctx.sim.state.unfired_vessel
        self.fire = fire
        self.uid = uid if uid or not fire else next(clay.stations(self.sim,clay.KILN),None)
        self.balls = ctx.sim.entities.get(ctx.player_id,Inventory).count(clay.CLAY)
        self.items = list(clay.PATTERNS)
        self.sprites = {}
        self.point = (-1,-1)
        self.phase = 0
        self.grip = None
        if not fire:
            self.begin(self.items[0])

    def begin(self,iid):
        self.work = clay.Throw(self.sim,iid)
        self.cost = clay.clay_cost(self.sim,iid)
        self.pattern = self.work.pattern
        self.top = BASE-self.pattern.height
        self.band = clay.BANDS-1
        self.speed_milli = START_RPM*1000
        self.pull_ms = 0
        self.goal_milli = self.work.band_at(0)[1]
        self.held = set()
        self.last_point = None
        self.grip = None

    def rect(self, bounds, color, rim=None, radius=4):
        pg = self.pg
        box = pg.Rect(bounds)
        pg.draw.rect(self.canvas,color,box,border_radius=radius)
        if rim:
            pg.draw.rect(self.canvas,rim,box,1,border_radius=radius)
        return box

    def text(self, label, x,y, size=16, color=CREAM, anchor="midleft", bold=False, title=False):
        image = face(self.t,size,display=title,bold=bold).render(label,True,color)
        self.canvas.blit(image,image.get_rect(**{anchor:(x,y)}))

    def icon(self, asset, x, y, size):
        if (asset,size) not in self.sprites:
            sprite = self.pg.image.load(str(ART/"sprites/items"/(asset+".png")))
            self.sprites[asset,size] = self.pg.transform.scale(sprite,(size,size))
        sprite = self.sprites[asset,size]
        self.canvas.blit(sprite,sprite.get_rect(center=(x,y)))

    def button(self, key, box, caption, enabled=True, primary=False):
        hot = enabled and self.pg.Rect(box).collidepoint(self.point)
        color = GOLD if primary and enabled else CREAM if enabled else MUTED
        rect = self.rect(box, SELECT if hot else TIDE if enabled else DEEP,
                         GOLD if hot or primary and enabled else RULE)
        self.text(caption,*rect.center,16,color,"center",True)
        if enabled:
            self.buttons[key] = rect

    @property
    def targets(self):
        _,angle,wet = self.work.targets(self.band)
        return self.goal,angle,wet

    @property
    def rpm(self):
        return (self.speed_milli+500)//1000

    @property
    def goal(self):
        return (self.goal_milli+500)//1000

    def change_speed(self, delta):
        self.speed_milli = max(0,min(100000,self.speed_milli+delta))
        if not self.rpm:
            self.last_point = None

    def drive_key(self, key, down):
        pg = self.pg
        if self.fire or key not in (pg.K_q,pg.K_e):
            return
        if not down:
            self.held.discard(key)
        elif key not in self.held:
            self.held.add(key)
            self.change_speed(TAP_RPM*1000*(1 if key==pg.K_e else -1))

    def advance(self, milliseconds):
        # Only input and animation use elapsed time. A lift replays the sampled
        # rpm at each contact without advancing the world during a rehearsal.
        rpm = START_RPM
        if not self.fire:
            direction = (self.pg.K_e in self.held) - (self.pg.K_q in self.held)
            drag = 0
            # After the first cut the target keeps moving even with the rib lifted.
            if self.work.contacts:
                self.pull_ms = min(clay.MAX_PULL_MS,self.pull_ms+milliseconds)
                self.goal_milli = self.work.band_at(self.pull_ms)[1]
            if self.grip=="clay" and self.over_clay():
                drag = self.work.pressure_drag
            self.change_speed(milliseconds*(DRIVE_RPM_PER_SECOND*direction-drag))
            rpm = self.rpm
        self.phase = (self.phase + milliseconds*rpm*pi/30000)%(2*pi)

    @property
    def on_speed(self):
        return abs(self.rpm-self.goal) <= clay.TOLERANCE

    def vessel(self):
        draw_wheel(self)
        pg, wall, work = self.pg, self.canvas, self.work
        # Keep one face of the finished pot clear for inspecting the surface.
        side = -1 if self.point[0] < AXIS and self.over_clay() else 1
        points = [(AXIS+side*w,round(self.top+i*self.pattern.height/(clay.BANDS-1)))
                  for i,w in enumerate(work.target)]
        pg.draw.lines(wall,INK,False,points,3)
        pg.draw.aalines(wall,TEAL,False,points)
        for i,xy in enumerate(points):
            if i in work.touched or i%3==0:
                color = TEAL if i in work.steady else CORAL if i in work.touched else CREAM
                if color==CORAL:
                    diamond(pg,wall,*xy,4,color)
                else:
                    pg.draw.circle(wall,color,xy,2)
        pg.draw.circle(wall,TEAL if self.on_speed else CORAL,points[self.band],6,2)
        if self.over_clay():
            x,y = self.point
            x += side*work.jitter if self.grip=="clay" else 0
            angle = self.targets[1]*pi/180
            # A bevelled wooden rib follows the angle at the contact point.
            def edge(u,v):
                return (x+round(side*(u*cos(angle)+v*sin(angle))),
                        y+round(v*cos(angle)-u*sin(angle)*min(1,max(0,y-110)/50)))
            rib = [edge(u,v) for u,v in ((0,0),(5,-9),(32,-12),(45,-7),(50,4),(38,10),(10,7))]
            pg.draw.polygon(wall,(177,110,61),rib)
            pg.draw.polygon(wall,(71,42,26),rib,2)
            pg.draw.lines(wall,(245,199,130),False,rib[:4],2)
            pg.draw.circle(wall,(76,43,29),edge(33,0),5)
            pg.draw.circle(wall,CREAM,(x,y),3)
            if self.grip=="clay" and not self.on_speed:
                # Give the correction beside the tool so the player can follow the profile.
                cue = max(119,min(493,x+side*66)),y+17
                pg.draw.circle(wall,INK,cue,14)
                pg.draw.circle(wall,CORAL,cue,14,2)
                self.text("E" if self.rpm<self.goal else "Q",*cue,16,CREAM,"center",True)

    def _pull(self,band,radius):
        work = self.work
        previous = work.travel
        # Assist the rib and slip for each ring, including interpolated rings.
        _,angle,wet = work.targets(band)
        work.touch(band,radius,self.rpm,angle,wet,self.pull_ms)
        if work.travel != previous:
            self.change_speed(-work.ring_drag)

    def over_clay(self):
        x,y = self.point
        return abs(x-AXIS)<=170 and self.top-9<=y<=BASE+9

    def contact(self, point):
        self.point = point
        if self.fire or not self.over_clay():
            self.last_point = None
            if not self.fire:
                self.band = self.work.contacts[-1][0] if self.work.contacts else clay.BANDS-1
            return
        x,y = point
        self.band = min(clay.BANDS-1,max(0,round((y-self.top)*(clay.BANDS-1)/self.pattern.height)))
        if self.grip!="clay" or not self.rpm:
            return
        b,radius = self.band,min(156,max(14,abs(x-AXIS)))
        last = self.last_point
        if last == (b,radius):
            return
        if last and abs(b-last[0])>1:
            steps = abs(b-last[0])
            for step in range(1,steps):
                self._pull(round(last[0]+(b-last[0])*step/steps),
                           round(last[1]+(radius-last[1])*step/steps))
                if not self.rpm:
                    return
        self._pull(b,radius)
        self.last_point = (b,radius) if self.rpm else None

    def speed_gauge(self):
        pg, text = self.pg, self.text
        goal = self.goal
        color = TEAL if self.on_speed else CORAL
        status = "Steady" if self.on_speed else "Too slow" if self.rpm < goal else "Too fast"
        text("Wheel speed",554,98,18,CREAM,bold=True)
        text(f"{self.rpm} rpm",884,98,24,GOLD,"midright",True)
        text(status if self.rpm else "Stopped",554,134,16,color,bold=True)
        text(f"Target   {goal-clay.TOLERANCE}–{goal+clay.TOLERANCE} rpm",884,134,16,TEAL,"midright")

        def at(speed):
            return 559+round(320*speed/100)
        self.rect((559,173,320,12),TIDE)
        for n in range(0,101,5):
            major = n%25==0
            pg.draw.line(self.canvas,MUTED if major else RULE,(at(n),161 if major else 166),(at(n),169))
            if major:
                text(str(n),at(n),204,13,MUTED,"center")
        # Project fractional rpm to pixels, keeping integer labels for readability.
        center = at(self.goal_milli/1000)
        span = at(clay.TOLERANCE)-at(0)
        self.rect((center-span,166,span*2+1,26),(33,141,98),TEAL,4)
        pg.draw.line(self.canvas,TEAL,(center,162),(center,195),2)
        marker = at(self.speed_milli/1000)
        diamond(pg,self.canvas,marker,179,13,INK)
        diamond(pg,self.canvas,marker,179,10,GOLD)

        for x,key,letter,label in ((555,pg.K_q,"Q","Slow down"),(743,pg.K_e,"E","Speed up")):
            held = key in self.held
            box = self.rect((x,227,36,34),GOLD if held else TIDE,GOLD,6)
            text(letter,*box.center,18,INK if held else GOLD,"center",True)
            text(label,x+46,244,16,GOLD if held else CREAM,bold=held)
        self.rect((550,278,338,1),RULE)
        for i,label in enumerate(("Foot","Wall","Rim")):
            active = i==clay.zone(self.band)
            text(label,604+115*i,306,16,GOLD if active else MUTED,"center",active)
            if i<2:
                x = 659+115*i
                pg.draw.lines(self.canvas,RULE,False,[(x,301),(x+5,306),(x,311)],2)

    def draw(self):
        self.buttons = {}
        pg, text = self.pg, self.text
        pg.draw.rect(self.canvas,INK,(0,0,*SIZE))
        self.rect((3,3,926,596),PANEL,GOLD,8)
        self.rect((8,8,916,586),PANEL,RULE,6)
        self.button("close",(812,20,92,36),"Exit")
        if self.fire:
            draw_kiln(self)
            return self.canvas
        work, cost = self.work, self.cost
        name = self.ctx.registry.items[work.iid].name
        text("Potter’s wheel",30,39,24,GOLD,title=True)
        text(name,340,39,21,CREAM,"center",True)
        text(f"Clay   {self.balls} held   /   {cost} needed" if cost else "Clay already reserved",525,39,16)
        self.rect((26,69,490,383),DEEP,RULE)
        self.rect((531,69,375,383),INK,RULE)
        hover = None
        for i,iid in enumerate(self.items):
            box = pg.Rect(34,79+33*i,55,31)
            hit = box.collidepoint(self.point)
            self.rect(box,SELECT if iid==work.iid else TIDE if hit else INK,
                      GOLD if iid==work.iid else RULE if hit else None)
            self.icon(iid.removeprefix("core:"),*box.center,31)
            self.buttons[iid] = box
            if hit:
                hover = self.ctx.registry.items[iid].name
        text(hover or clay.PULLS[clay.zone(self.band)],110,87,16,GOLD,bold=True)
        text(f"{len(work.steady)} steady rings",501,87,15,TEAL,"midright")
        self.vessel()
        self.speed_gauge()
        self.rect((550,334,338,1),RULE)
        tier = clay.rank(self.sim.state,work.iid)
        _,label,color = clay.TIERS[tier]
        points = self.sim.state.craft_expertise.get(work.iid,0)
        text(f"{label}   ·   {points} expertise   ·   +{4*tier} finish",554,359,16,color,bold=True)
        text(f"Pottery {work.pottery}   ·   Dexterity {work.dexterity}   ·   Crafting {work.crafting}",
             554,393,15,MUTED)
        text(f"Shape {work.fit}%    ·    Digs {work.digs}    ·    Finish {work.quality}/100",554,425,16,TEAL)
        if len(work.contacts)>=clay.MAX_CONTACTS:
            tip = "The surface has stiffened. Lift your piece or start again."
        elif not self.rpm:
            tip = "The wheel has stopped. Hold E to spin it up, then drag the clay again."
        elif len(work.steady)==clay.BANDS:
            tip = "All rings steady. Check the silhouette, smooth any bumps or lift the piece onto your bat."
        elif not work.contacts:
            tip = "Drag up from the foot. Use Q to slow down and E to speed up as the green band moves."
        elif not self.on_speed:
            key = "E to speed up" if self.rpm < self.goal else "Q to slow down"
            tip = f"Press {key}. Once in the green, retrace orange rings to steady them."
        elif len(work.touched)==clay.BANDS:
            tip = "All rings shaped. Retrace orange marks at the right speed to steady those rings, or lift now."
        else:
            tip = "Keep tracking the green band. Lifting the rib stops the drag, but the target keeps moving."
        text(tip,31,482,16)
        text(f"Shaped {len(work.touched)} / {clay.BANDS} rings",32,542,16,MUTED)
        self.button("reset",(324,516,145,50),"Start again")
        enough = self.balls>=cost
        self.button("commit",(615,516,272,50),"Lift vessel   ·   15 min" if enough else "More clay needed",
                    enough and len(work.touched)>=clay.MIN_RINGS,True)
        return self.canvas


def order_quote(sim, inv, recipe, stations, skill_name, skill_level):
    """Wheel output is one wet vessel. Its finish depends on the player's contacts."""
    paid = clay.reserved_order(sim.state)
    missing = sim.crafting.missing_requirements(paid or recipe.id, inv, stations)
    if not missing and next(clay.stations(sim,clay.WHEEL),None) is None:
        missing = ["Stand beside a free pottery wheel."]
    inputs = [dict(id=clay.CLAY, name=sim.registry.items[clay.CLAY].name + (" (paid)" if paid else ""),
                   have=inv.count(clay.CLAY), need=clay.clay_cost(sim,clay.POT), paid=bool(paid))]
    return dict(name=recipe.name, category=recipe.category, description=recipe.description,
                wheel=True, ready=not missing, missing=missing, minutes=15, batches=1, batch_limit=1,
                max_batches=int(not missing),
                new=recipe.id in sim.state.player_unseen_recipes, skill=recipe.skill,
                skill_name=skill_name,skill_level=skill_level,difficulty=recipe.difficulty,
                station=sim.registry.structures[recipe.station].name, inputs=inputs,tools=[],
                material_preference="auto",consumed={} if paid else {clay.CLAY:inputs[0]["need"]},consumed_items=[],
                outputs=[dict(id=clay.POT,name="Unfired "+sim.registry.items[clay.POT].name,qty=1)])


def play_nearby(ctx,t,action="throw"):
    piece = clay.KILN if action == "fire" else clay.WHEEL
    nearby = clay.stations(ctx.sim,piece)
    first = next(nearby,None)
    if action=="fire" and first and ctx.sim.state.unfired_vessel and None not in kilns.slots(ctx.sim,first):
        first = next((uid for uid in nearby if None in kilns.slots(ctx.sim,uid)),first)
    return play(ctx,t,first,action)


def play(ctx,t,furniture,action):
    sim = ctx.sim
    fire = action=="fire"
    uid = getattr(furniture,"uid",furniture)
    if uid not in clay.stations(sim,clay.KILN if fire else clay.WHEEL):
        return "Stand beside a free kiln." if fire else "Stand beside a free pottery wheel."
    if not fire and sim.state.unfired_vessel:
        return "Load your unfired vessel into a kiln first."
    if not hasattr(t,"pg"):
        return "The wheel requires pointer controls."
    pg = t.pg
    bench = Bench(ctx,t,fire,uid)
    box = pg.Rect(0,0,*SIZE).fit(t.screen.get_rect().inflate(-12,-12))
    if box.w>1165:
        box.size = (1165,753)
    box.center = t.screen.get_rect().center
    saved, clock = t.screen.copy(),pg.time.Clock()
    from .live_panels import StationHud
    hud = StationHud(t, saved)
    try:
        while True:
            box = hud.fit(box, SIZE)
            bench.advance(clock.tick(45))
            canvas = bench.draw()
            t.screen.blit(pg.transform.smoothscale(canvas,box.size),box)
            pg.display.flip()
            for event in hud.events(box, clock):
                if event.type in (pg.WINDOWCLOSE,pg.QUIT):
                    raise WindowCloseRequested
                if event.type in (pg.WINDOWFOCUSLOST,pg.WINDOWRESIZED,pg.VIDEORESIZE):
                    pg.event.post(event)
                    return ""
                if event.type==pg.KEYDOWN and event.key==pg.K_ESCAPE:
                    return ""
                if event.type in (pg.KEYDOWN,pg.KEYUP):
                    bench.drive_key(event.key,event.type==pg.KEYDOWN)
                    continue
                if event.type not in (pg.MOUSEBUTTONDOWN,pg.MOUSEMOTION,pg.MOUSEBUTTONUP):
                    continue
                if event.type!=pg.MOUSEMOTION and event.button!=1:
                    continue
                point = tuple(round((v-o)*d/w) for v,o,d,w in zip(event.pos,box.topleft,SIZE,box.size))
                bench.point = point
                if event.type==pg.MOUSEBUTTONDOWN:
                    key = next((k for k,r in bench.buttons.items() if r.collidepoint(point)),None)
                    if key=="close":
                        return ""
                    if fire:
                        if key=="commit":
                            sound(t,"kiln")
                            return sim.execute(UseInteriorFurnitureCommand(ctx.player_id,uid,"fire")).chat_reply
                        if type(key) is int:
                            result = sim.execute(UseInteriorFurnitureCommand(ctx.player_id,uid,"collect",str(key)))
                            if "cracked in the kiln" in result.chat_reply:
                                sound(t,"shard")
                            if (uid in clay.stations(sim,clay.KILN) and (sim.state.unfired_vessel or
                                    any(p and not p["remaining"] for p in kilns.slots(sim,uid)))):
                                bench.notice = result.chat_reply
                                break  # Rebuild hit boxes after the clock advances.
                            return result.chat_reply
                        continue
                    if key=="commit":
                        command = UseInteriorFurnitureCommand(ctx.player_id,uid,action,
                                                              bench.work.iid,tuple(bench.work.contacts))
                        return sim.execute(command).chat_reply
                    if key=="reset" or key in clay.PATTERNS:
                        bench.begin(bench.work.iid if key=="reset" else key)
                    elif bench.over_clay():
                        bench.last_point = None
                        bench.grip = "clay"
                        sound(t,"throw")
                bench.contact(point)
                if event.type==pg.MOUSEBUTTONUP:
                    bench.grip = None
    finally:
        t.screen.blit(saved,(0,0))
        pg.display.flip()

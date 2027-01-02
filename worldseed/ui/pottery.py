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
SLIDERS = ("Wheel speed","Rib angle","Moisture")
LIMITS = (100,90,100)
UNITS = (" rpm","°","%")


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
        self.controls = [36,30,48]
        self.grip = None
        if not fire:
            self.begin(self.items[0])

    def begin(self,iid):
        self.work = clay.Throw(self.sim,iid)
        self.cost = clay.clay_cost(self.sim,iid)
        self.pattern = self.work.pattern
        self.top = BASE-self.pattern.height
        self.band = clay.BANDS-1
        self.controls = [36,30,48]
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
    def ideals(self):
        return self.work.targets(self.band)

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
        pg.draw.circle(wall,GOLD,points[self.band],5,2)
        if self.over_clay():
            x,y = self.point
            x += side*work.jitter if self.grip=="clay" else 0
            angle = self.controls[1]*pi/180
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

    def _pull(self,band,radius):
        work = self.work
        previous = work.travel
        work.touch(band,radius,*self.controls)
        self.band = band
        if work.travel != previous:
            self.controls = [min(limit,max(low,value+shift)) for value,shift,limit,low
                             in zip(self.controls,work.drift(),LIMITS,(1,0,0))]

    def over_clay(self):
        x,y = self.point
        return abs(x-AXIS)<=170 and self.top-9<=y<=BASE+9

    def contact(self, point):
        self.point = point
        if type(self.grip) is int:
            i = self.grip
            self.controls = list(self.controls)
            self.controls[i] = min(LIMITS[i],max(0,round((point[0]-570)*LIMITS[i]/314)))
        elif self.grip=="clay" and self.over_clay():
            x,y = point
            b = min(clay.BANDS-1,max(0,round((y-self.top)*(clay.BANDS-1)/self.pattern.height)))
            radius = min(156,max(14,abs(x-AXIS)))
            last = self.last_point
            if last == (b,radius):
                return
            if last and abs(b-last[0])>1:
                steps = abs(b-last[0])
                for step in range(1,steps):
                    self._pull(round(last[0]+(b-last[0])*step/steps),
                               round(last[1]+(radius-last[1])*step/steps))
            self._pull(b,radius)
            self.last_point = b,radius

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
        for i,label in enumerate(SLIDERS):
            y = 96+i*85
            goal = self.ideals[i]
            text(label,559,y,16,CREAM,bold=True)
            good = abs(self.controls[i]-goal) <= clay.TOLERANCE
            text(f"{self.controls[i]}{UNITS[i]}   /   {goal}{UNITS[i]}",887,y,16,TEAL if good else CORAL,"midright")
            self.rect((570,y+33,314,8),TIDE)
            target = 570+round(goal*314/LIMITS[i])
            span = round(clay.TOLERANCE*314/LIMITS[i])
            self.rect((target-span,y+30,2*span,14),(42,148,119))
            pg.draw.line(self.canvas,TEAL,(target,y+25),(target,y+49),2)
            diamond(pg,self.canvas,570+round(self.controls[i]*314/LIMITS[i]),y+37,10,GOLD)
            self.buttons[i] = pg.Rect(551,y+16,351,46)
        self.rect((550,334,338,1),RULE)
        tier = clay.rank(self.sim.state,work.iid)
        _,label,color = clay.TIERS[tier]
        points = self.sim.state.craft_expertise.get(work.iid,0)
        text(f"{label}   ·   {points} expertise   ·   +{4*tier} finish",554,359,16,color,bold=True)
        text(f"Pottery {work.pottery}   ·   Dexterity {work.dexterity}   ·   Crafting {work.crafting}",
             554,393,15,MUTED)
        text(f"Shape {work.fit}%    ·    Digs {work.digs}    ·    Finish {work.quality}/100",554,425,16,TEAL)
        tip = "Set the gold controls in the green bands. Drag up either side from the foot. Pause to adjust as you pull."
        if work.contacts:
            errors = [v-g for v,g in zip(self.controls,self.ideals)]
            worst = max(range(3), key=lambda i:abs(errors[i]))
            if abs(errors[worst]) > clay.TOLERANCE:
                hints = (("Speed up the wheel","Slow the wheel"),("Tilt the rib up","Lower the rib"),
                         ("Wet the clay","Sponge off water"))
                tip = hints[worst][errors[worst]>0]+". Bring the controls back into green and smooth any orange rings."
            else:
                tip = "Steady grip. Pull the wall up slowly, then ease off at the rim. Retrace orange rings to smooth them."
        if len(work.steady)==clay.BANDS:
            tip = "All rings steady. Check the silhouette, smooth any bumps or lift the piece onto your bat."
        if self.controls[0]==0:
            tip = "Raise wheel speed to start shaping."
        elif len(work.contacts)>=clay.MAX_CONTACTS:
            tip = "The surface has stiffened. Lift your piece or start again."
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
    try:
        while True:
            bench.phase = (bench.phase + clock.tick(45)*bench.controls[0]*pi/30000)%(2*pi)
            canvas = bench.draw()
            t.screen.blit(pg.transform.smoothscale(canvas,box.size),box)
            pg.display.flip()
            for event in pg.event.get():
                if event.type in (pg.WINDOWCLOSE,pg.QUIT):
                    raise WindowCloseRequested
                if event.type in (pg.WINDOWFOCUSLOST,pg.WINDOWRESIZED,pg.VIDEORESIZE):
                    pg.event.post(event)
                    return ""
                if event.type==pg.KEYDOWN and event.key==pg.K_ESCAPE:
                    return ""
                if event.type not in (pg.MOUSEBUTTONDOWN,pg.MOUSEMOTION,pg.MOUSEBUTTONUP):
                    continue
                point = tuple(round((v-o)*d/w) for v,o,d,w in zip(event.pos,box.topleft,SIZE,box.size))
                bench.point = point
                if event.type==pg.MOUSEBUTTONDOWN and event.button==1:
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
                    elif type(key) is int:
                        bench.grip = key
                    elif not fire and bench.over_clay():
                        bench.last_point = None
                        bench.grip = "clay"
                        sound(t,"throw")
                bench.contact(point)
                if event.type==pg.MOUSEBUTTONUP:
                    bench.grip = None
    finally:
        t.screen.blit(saved,(0,0))
        pg.display.flip()

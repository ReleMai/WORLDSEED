"""A wheel, the player's carrying bat and a kiln. Only a confirmed lift/fire commits."""
from math import cos, sin, pi

from worldseed.entities.components import Inventory
from worldseed.sim.commands import UseInteriorFurnitureCommand
from worldseed.systems import pottery as clay, skills
from .field_style import ART, INK, DEEP, GOLD, CREAM, RULE, TIDE, SELECT, diamond, face
from .pointer import WindowCloseRequested

SIZE = 932, 602
AXIS, BASE = 292, 387
TEAL, MUTED, CORAL = (110,218,182), (181,194,166), (243,145,104)
PANEL = (22,45,38)
SLIDERS = ("Wheel speed","Cutter angle","Moisture")
LIMITS = (100,90,100)
UNITS = (" rpm","°","%")


def sound(term, key):
    audio = getattr(term,"_local_sound",None)
    if audio:
        audio.play(key,.4)


class Bench:
    def __init__(self, ctx, t, fire=False):
        self.ctx, self.t, self.pg = ctx,t,t.pg
        self.sim = ctx.sim
        self.canvas = t.pg.Surface(SIZE)
        self.piece = ctx.sim.state.unfired_vessel
        self.fire = fire
        self.balls = ctx.sim.entities.get(ctx.player_id,Inventory).count(clay.CLAY)
        self.items = list(clay.PATTERNS)
        self.sprites = {}
        self.point = (-1,-1)
        self.phase = 0
        self.controls = [36,30,48]
        self.grip = None
        self.begin(self.piece["id"] if fire else self.items[0])

    def begin(self,iid):
        self.work = clay.Throw(self.sim,iid)
        self.cost = clay.clay_cost(self.sim,iid)
        self.pattern = self.work.pattern
        self.top = BASE-self.pattern.height
        self.ideals = self.pattern.speed,self.pattern.angle,55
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

    def icon(self, iid, x, y, size):
        if (iid,size) not in self.sprites:
            sprite = self.pg.image.load(str(ART/"sprites/items"/(iid[5:]+".png")))
            self.sprites[iid,size] = self.pg.transform.scale(sprite,(size,size))
        sprite = self.sprites[iid,size]
        self.canvas.blit(sprite,sprite.get_rect(center=(x,y)))

    def button(self, key, box, caption, enabled=True, primary=False):
        hot = enabled and self.pg.Rect(box).collidepoint(self.point)
        color = GOLD if primary and enabled else CREAM if enabled else MUTED
        rect = self.rect(box, SELECT if hot else TIDE if enabled else DEEP,
                         GOLD if hot or primary and enabled else RULE)
        self.text(caption,*rect.center,16,color,"center",True)
        if enabled:
            self.buttons[key] = rect

    def vessel(self):
        pg, wall, work = self.pg, self.canvas, self.work
        height = self.pattern.height
        top = self.top
        def oval(y,r,h,c):
            pg.draw.ellipse(wall,c,(AXIS-r,y-h,2*r,2*h))
        if self.fire:
            self.rect((46,86,450,348),(44,26,27),(120,75,53),10)
            for row in range(8):
                for col in range(5):
                    x = 55+col*88
                    y = 94+row*41
                    glow = round((row+1)*6+5*sin(2*self.phase+col))
                    self.rect((x,y,84,38),(70+glow,36+glow//3,32),radius=3)
            self.rect((68,BASE,408,14),(47,28,23),GOLD)
            for i in range(20):
                x = 66+i*21
                h = 14+round(9*sin(self.phase*5+i*7))
                pg.draw.polygon(wall,CORAL,[(x-9,419),(x,419-h),(x+9,419)])
                diamond(pg,wall,x,416,5,GOLD)
        else:
            oval(BASE+26,185,27,(12,24,21))
            oval(BASE+15,175,27,(94,60,38))
            oval(BASE+8,175,27,(198,140,78))
            oval(BASE+7,171,24,(119,84,55))
            for i in range(8):
                a = self.phase+i*pi/4
                diamond(pg,wall,AXIS+round(cos(a)*159),BASE+7+round(sin(a)*21),3,GOLD)
        widths = self.piece["profile"] if self.fire else work.widths
        oval(BASE,widths[-1],10,(138,64,41))
        # Interpolate lathe rings at pixel scale to keep the profile continuous.
        for i in range(height+1):
            b,f = divmod(i*(clay.BANDS-1),height)
            w = round(widths[b]+f*(widths[min(b+1,clay.BANDS-1)]-widths[b])/height)
            line = top+i
            glint = round(w*(-.23 if self.fire else .25*sin(self.phase+i*.004)-.23))
            for left,right,c in (
                (-w,w,(133,65,46)),(-w+4,round(.81*w),(171,84,55)),
                (round(-.89*w),round(.57*w),(201,107,72)),
                (round(-.66*w),round(.13*w),(223,137,90)),
                (glint,glint+max(2,w//9),(239,161,108))):
                if i%11==0:
                    c = tuple(v-12 for v in c)
                pg.draw.line(wall,c,(AXIS+left,line),(AXIS+right,line))
        rim = widths[0]
        oval(top,rim,12,(250,184,124))
        oval(top,rim-5,8,(100,52,41))
        oval(top+2,rim-8,6,(147,69,49))
        if self.fire:
            return
        for side in (-1,1):
            points = [(AXIS+side*w,round(top+i*height/(clay.BANDS-1))) for i,w in enumerate(work.target)]
            pg.draw.lines(wall,INK,False,points,4)
            pg.draw.lines(wall,TEAL,False,points,2)
            for xy in points[::3]:
                diamond(pg,wall,*xy,4,TEAL)
        if self.over_clay():
            x,y = self.point
            x += work.jitter if self.grip=="clay" else 0
            y += round(max(0,30-work.control)*sin(self.phase*9)/11)
            side = 1 if x>AXIS else -1
            angle = self.controls[1]*pi/180
            tip = (x+round(side*46*cos(angle)),y-round(46*sin(angle)))
            pg.draw.line(wall,INK,(x,y),tip,9)
            pg.draw.line(wall,GOLD,(x,y),tip,5)
            pg.draw.circle(wall,CREAM,(x,y),5)

    def over_clay(self):
        x,y = self.point
        return abs(x-AXIS)<=170 and self.top-9<=y<=BASE+9

    def contact(self, point):
        self.point = point
        if type(self.grip) is int:
            i = self.grip
            self.controls[i] = min(LIMITS[i],max(0,round((point[0]-570)*LIMITS[i]/314)))
        elif self.grip=="clay" and self.over_clay():
            x,y = point
            b = min(clay.BANDS-1,max(0,round((y-self.top)*(clay.BANDS-1)/self.pattern.height)))
            radius = min(156,max(14,abs(x-AXIS)))
            last = self.work.contacts[-1] if self.work.contacts else None
            if last and last[:2]==(b,radius):
                return
            if last and abs(b-last[0])>1:
                steps = abs(b-last[0])
                for step in range(1,steps):
                    self.work.touch(round(last[0]+(b-last[0])*step/steps),
                                    round(last[1]+(radius-last[1])*step/steps),*self.controls)
            self.work.touch(b,radius,*self.controls)

    def draw(self):
        self.buttons = {}
        pg, work, text = self.pg, self.work, self.text
        pg.draw.rect(self.canvas,INK,(0,0,*SIZE))
        self.rect((3,3,926,596),PANEL,GOLD,8)
        self.rect((8,8,916,586),PANEL,RULE,6)
        name = self.ctx.registry.items[work.iid].name
        text("Kiln" if self.fire else "Potter’s wheel",30,39,24,GOLD,title=True)
        text(name,295,39,21,CREAM,"center",True)
        if not self.fire:
            cost = self.cost
            text(f"Clay   {self.balls} held   /   {cost} needed" if cost else "Clay already reserved",525,39,16)
        self.button("close",(812,20,92,36),"Exit")
        self.rect((26,69,490,383),DEEP,RULE)
        self.rect((531,69,375,383),INK,RULE)
        if not self.fire:
            for y in range(111,BASE,24):
                pg.draw.line(self.canvas,(32,53,44),(108,y),(500,y))
            for i,iid in enumerate(self.items):
                box = pg.Rect(34,79+33*i,55,31)
                hit = box.collidepoint(self.point)
                self.rect(box,SELECT if iid==work.iid else TIDE if hit else INK,
                          GOLD if iid==work.iid else RULE if hit else None)
                self.icon(iid,*box.center,31)
                self.buttons[iid] = box
                if hit:
                    text(self.ctx.registry.items[iid].name,114,90,15,GOLD,bold=True)
            text("Target outline",492,90,14,TEAL,"midright")
        self.vessel()
        if self.fire:
            quality = self.piece["quality"]
            risk = clay.crack_risk(quality,skills.bonus(self.sim,"kiln_firing"))
            self.icon(work.iid,719,168,128)
            text("Unfired   ·   "+name,719,263,22,CREAM,"center",True)
            text(f"Finish   {quality} / 100",719,309,18,TEAL,"center")
            text(f"{risk}% chance of cracking",719,350,18,CORAL,"center")
            text("Finer work and firing skill reduce risk.",719,403,15,MUTED,"center")
            text("Cracked pieces yield ceramic shards for recycling.",34,501,17)
            self.button("commit",(632,485,257,55),"Fire vessel   ·   35 min",primary=True)
            return self.canvas
        for i,label in enumerate(SLIDERS):
            y = 96+i*85
            goal = self.ideals[i]
            text(label,559,y,16,CREAM,bold=True)
            text(f"{self.controls[i]}{UNITS[i]}   /   {goal}{UNITS[i]}",887,y,16,TEAL,"midright")
            self.rect((570,y+33,314,8),TIDE)
            self.rect((554+round(goal*314/LIMITS[i]),y+30,32,14),(42,148,119))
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
        tip = "Drag the gold controls to the green marks. Trace either outline from rim to foot."
        if self.controls[0]==0:
            tip = "Raise wheel speed to start shaping."
        elif len(work.contacts)>=clay.MAX_CONTACTS:
            tip = "The surface has stiffened. Lift your piece or start again."
        text(tip,31,482,16)
        text(f"Shaped {len(work.touched)} / {clay.BANDS} rings",32,542,16,MUTED)
        self.button("reset",(324,516,145,50),"Start again")
        enough = self.balls>=cost
        self.button("commit",(615,516,272,50),"Lift vessel   ·   15 min" if enough else "More clay needed",
                    enough and len(work.touched)>=clay.BANDS//2,True)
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
    return play(ctx,t,next(clay.stations(ctx.sim,piece),None),action)


def play(ctx,t,furniture,action):
    sim = ctx.sim
    fire = action=="fire"
    uid = getattr(furniture,"uid",furniture)
    if uid not in clay.stations(sim,clay.KILN if fire else clay.WHEEL):
        return "Stand beside a free kiln." if fire else "Stand beside a free pottery wheel."
    if fire and not sim.state.unfired_vessel:
        return "Throw a vessel at a wheel first."
    if not fire and sim.state.unfired_vessel:
        return "A vessel is ready. Fire it at a kiln first."
    if not hasattr(t,"pg"):
        return "The wheel requires pointer controls."
    pg = t.pg
    bench = Bench(ctx,t,fire)
    box = pg.Rect(0,0,*SIZE).fit(t.screen.get_rect().inflate(-12,-12))
    if box.w>1165:
        box.size = (1165,753)
    box.center = t.screen.get_rect().center
    saved, clock = t.screen.copy(),pg.time.Clock()
    try:
        while True:
            bench.phase = (bench.phase + clock.tick(45)*bench.controls[0]*pi/30000)%(2*pi)
            canvas = bench.draw()
            t.screen.blit(pg.transform.scale(canvas,box.size),box)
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
                    if key=="commit":
                        if fire:
                            sound(t,"kiln")
                        command = UseInteriorFurnitureCommand(ctx.player_id,uid,action,
                                                              bench.work.iid,tuple(bench.work.contacts))
                        result = sim.execute(command)
                        if "cracked in the kiln" in result.chat_reply:
                            sound(t,"shard")
                        return result.chat_reply
                    if key=="reset" or key in clay.PATTERNS:
                        bench.begin(bench.work.iid if key=="reset" else key)
                    elif type(key) is int:
                        bench.grip = key
                    elif not fire and bench.over_clay():
                        bench.grip = "clay"
                        sound(t,"throw")
                bench.contact(point)
                if event.type==pg.MOUSEBUTTONUP:
                    bench.grip = None
    finally:
        t.screen.blit(saved,(0,0))
        pg.display.flip()

"""Local rehearsal. Only a completed pourable melt returns a command payload."""
from worldseed.entities.components import Inventory
from worldseed.systems import ore_quality, smelting as mix
from .field_style import ART, INK, DEEP, GOLD, CREAM, RULE, TIDE, diamond
from .pointer import WindowCloseRequested
from .pottery import Bench, SIZE, TEAL, MUTED, CORAL, PANEL, sound
from .smelter_art import hearth
from .smith_art import banner
from worldseed.systems import draft


NAMES = ("Iron ore", "Washed iron", "Copper ore", "Copper granules", "Tin ore", "Coal",
         "Charcoal", "Metal scraps")
ICONS = ("iron_ore","craft_washed_ore_fragments","copper_ore","craft_copper_granules","tin_ore",
         "coal","charcoal","component_metal_scraps")
SCRAP = mix.INPUTS.index("core:metal_scraps")


class Smelter(Bench):
    def __init__(self, ctx, t):
        self.ctx,self.t,self.pg,self.sim = ctx,t,t.pg,ctx.sim
        self.canvas = t.pg.Surface(SIZE)
        inv = ctx.sim.entities.get(ctx.player_id,Inventory)
        self.available = tuple(inv.count(iid) for iid in mix.INPUTS)
        self.effort = draft.Effort(self.sim)
        self.sprites = {}
        self.point = (-1,-1)
        self.phase = 0
        self.buttons = {}
        self.reset()

    def reset(self):
        self.quantities = [0]*len(mix.INPUTS)
        self.samples = []
        self.firing = False
        self.held = set()
        self.pending = self.vent = False
        self.pumped = -1.0
        self.drag = None
        self.elapsed = 0

    @property
    def done(self):
        return self.firing and self.charge.steady>=draft.HOLD

    @property
    def charge(self):
        return draft.assess(self.sim,mix.preview(self.sim,self.quantities),self.samples)

    def sprite(self, index):
        if index not in self.sprites:
            tag = ICONS[index]
            self.sprites[index] = self.pg.image.load(str(ART/"sprites/items"/(tag+".png")))
        return self.sprites[index]

    def advance(self, dt):
        self.phase += dt/1000
        inv = self.sim.entities.get(self.ctx.player_id,Inventory)
        self.available = tuple(inv.count(k) for k in mix.INPUTS)
        if any(n>a for n,a in zip(self.quantities,self.available)):
            self.reset()
        self.effort.breathe(dt)
        if not self.firing or self.done:
            return
        self.elapsed += dt
        while self.elapsed>=mix.TICK and len(self.samples)<draft.MAX_TICKS:
            self.elapsed -= mix.TICK
            self.samples.append(int(self.pending)+2*int(self.vent))
            self.pending = False
            if self.done:
                break

    def add(self, i, delta, *, single=False):
        if not self.firing:
            if len(self.quantities)==len(mix.FEED):
                self.quantities = [*self.quantities,0,0]
            limit = min(mix.LIMITS[i],self.available[i])
            if i==SCRAP and not single:
                # Left click snaps to whole portions. Right click trims by one.
                offset = self.quantities[i] % mix.SCRAPS_PER_PORTION
                delta = mix.SCRAPS_PER_PORTION-offset if delta>0 else -(offset or mix.SCRAPS_PER_PORTION)
            self.quantities[i] = max(0,min(limit,self.quantities[i]+delta))

    def activate(self, key):
        if key=="reset":
            self.reset()
        elif key=="vent" and self.firing and not self.done:
            self.vent = not self.vent
        elif key=="pump" and self.firing and not self.done:
            if not self.pending and not self.charge.cooldown and self.effort.spend(7):
                self.pending = True
                self.pumped = self.phase
                sound(self.t,"bellows")
        elif type(key) is int:
            self.drag = key
        elif isinstance(key,tuple):
            self.add(*key)
        elif key=="commit":
            q = self.charge
            if self.done and q.molten:
                return (draft.MARK,*self.quantities,*self.samples)
            if not q.reason and (not self.firing or len(self.samples)==draft.MAX_TICKS):
                self.quantities += [0]*(len(mix.INPUTS)-len(self.quantities))
                self.vent = self.pending = False
                self.samples.clear()
                self.elapsed = 0
                self.firing = True
                sound(self.t,"kiln")

    def contents(self, charge):
        self.rect((26,69,366,401),DEEP,RULE)
        self.text("FROM PACK",43,91,15,GOLD,bold=True)
        self.text("LEFT",225,91,14,MUTED,"center")
        self.text("CHARGE",324,91,15,GOLD,"center",True)
        for i,(item,stock) in enumerate(zip(mix.INPUTS,self.available)):
            n = self.quantities[i] if i<len(self.quantities) else 0
            y = 128+40*i
            left = stock-n
            row = self.rect((33,y-19,352,38),PANEL if n else INK)
            self.canvas.blit(self.pg.transform.scale(self.sprite(i),(36,36)),(38,y-18))
            self.text(NAMES[i],82,y-8,15,CREAM if stock else MUTED)
            info = "None left"
            if left:
                skip = n
                for grade,qty in ore_quality.runs(self.sim.state,"player",item,stock):
                    if skip<qty:
                        info = f"Next  {grade}% pure" if i<5 else f"Next  Q{grade}"
                        break
                    skip -= qty
            self.text(info,82,y+9,13,MUTED)
            self.text(str(left),225,y,16,MUTED,"center")
            self.button((i,-1),(268,y-17,34,34),"−",not self.firing and n>0)
            self.text(str(n),325,y,18,GOLD if n else MUTED,"center",True)
            enabled = not self.firing and left and n<mix.LIMITS[i]
            self.button((i,1),(347,y-17,34,34),"+",enabled)
            if enabled:
                self.buttons[i] = self.pg.Rect(row.left,row.top,230,row.height)
        self.text("Purity",43,447,15,MUTED)
        self.text(f"{charge.grade}%" if charge.grade else "—",163,447,17,TEAL,"midright",True)
        self.text("Fuel",227,447,15,MUTED)
        fuel = f"Q{charge.fuel_grade}" if charge.fuel_grade is not None else "—"
        self.text(fuel,371,447,17,GOLD,"midright",True)

    def readout(self,q):
        self.rect((403,69,503,401),DEEP,GOLD if self.drag is not None else RULE)
        self.canvas.blit(hearth(self,q,self.phase),(414,80))
        label = f"{q.name.title()}   × {q.count}" if q.name else "Load the crucible"
        self.text(label,425,332,21,GOLD,bold=True)
        if q.name:
            note = (f"{100-q.tin}% Cu   ·   {q.tin}% Sn" if q.name in ("bronze","copper")
                    else f"{sum(self.quantities[5:7])/q.count:g} fuel per bar")
            if q.scrap_pct:
                note = f"{q.scrap_pct}% scrap   ·   " + note
            self.text(note,882,332,16,CREAM,"midright")
        if not self.firing:
            self.rect((424,355,459,1),RULE)
            for i,line in enumerate(("Iron   ·   2 ore or 1 washed lot + 2 fuel",
                                     "Steel   ·   Use 4 fuel per iron bar",
                                     "Copper   ·   2 copper portions + 1 fuel",
                                     "Bronze   ·   Add tin to reach 10% Sn",
                                     f"{mix.SCRAPS_PER_PORTION} scraps replace 1 ore. Impurities lower quality.")):
                bright = (q.name and line.lower().startswith(q.name)) or (i==4 and q.scrap_pct)
                self.text(line,425,370+i*21,15,TEAL if bright else MUTED)
            return
        near = abs(q.heat-q.target)<=q.window
        self.text(f"{q.heat}°C",425,366,19,TEAL if near else CORAL,bold=True)
        self.text(f"Aim for {q.target}°C   ·   {q.steady/10:.1f} s in range",882,366,16,MUTED,"midright")
        self.rect((425,388,456,12),TIDE)
        def x(value):
            return 425+round((value-200)*456/1650)
        a,b = x(q.target-q.window),x(q.target+q.window)
        self.rect((a,388,b-a,12),TEAL)
        diamond(self.pg,self.canvas,x(q.heat),394,10,GOLD)
        self.text(f"Melt   {q.steady*100//draft.HOLD}%   ·   Scale {q.scale_loss}%",425,425,16,CREAM)
        self.text(f"{q.purity}% pure   ·   Quality {q.quality}",882,425,16,TEAL,"midright")
        self.rect((425,445,456,5),TIDE)
        self.rect((425,445,456*q.steady//draft.HOLD,5),GOLD)

    def draw(self):
        self.buttons = {}
        self.rect((0,0,*SIZE),INK,GOLD)
        banner(self,"Smelter",36,224)
        for i,label in enumerate(("Charge","Fire","Lift")):
            color = TEAL if i==int(self.firing)+int(self.done) else MUTED
            diamond(self.pg,self.canvas,311+i*119,36,5,color)
            self.text(label,325+i*119,36,17,color,bold=True)
        self.button("close",(790,19,116,34),"Esc   Exit")
        q = self.charge
        self.contents(q)
        self.readout(q)
        expired = len(self.samples)>=draft.MAX_TICKS and not self.done
        active = self.firing and not self.done and not expired
        hint = q.reason or "Tap E to pump. Hold the heat in green for 6 seconds total. Q toggles the vent."
        hint_color = CREAM
        if not self.firing and self.pg.Rect(33,389,352,38).collidepoint(self.point):
            hint = f"Click + or − for {mix.SCRAPS_PER_PORTION} scraps. Right-click for one. A full bar takes {mix.SCRAPS_PER_PORTION*2} scraps."
        elif not any(self.quantities):
            hint = "Drag ore into the crucible or use + and −. Mix coal and charcoal for fuel."
        elif expired:
            hint = "Fire spent. Light a fresh fire to try again."
        elif self.effort.recovering:
            hint = "Out of breath. Rest a second before pumping again."
        elif self.done:
            hint = ("Lift with tongs and carry the hot crucible to the ingot mold." if q.molten
                    else "Too cool to pour. Stoke the bellows longer on the next firing.")
            hint_color = TEAL if q.molten else CORAL
        elif active and q.heat>q.target+q.window:
            hint = "Too hot! Vent with Q. Prolonged overheating reduces purity."
            hint_color = CORAL
        elif active and q.molten:
            hint = "In range. Tap E to keep the heat steady. Vent with Q if it rises too far."
            hint_color = TEAL
        elif not self.firing and not q.reason:
            hint = "Better fuel burns hotter and cleaner. Tap E for heat. Q toggles the vent."
        self.text(hint,466,497,17,hint_color,"center")
        self.button("reset",(26,529,126,47),"Clear",any(self.quantities))
        self.button("vent",(168,529,174,47),"Q  Close vent" if self.vent else "Q  Open vent",active,self.vent)
        lock = q.cooldown or (draft.COOLDOWN if self.pending else 0)
        label = f"Refill  {lock/10:.1f}s" if lock else "E   Bellows"
        self.button("pump",(356,529,151,47),label,active and not lock and not self.effort.recovering)
        self.text(f"STA {self.effort.stamina}",565,542,14,CREAM,"center")
        self.rect((520,559,92,6),TIDE)
        self.rect((520,559,92*self.effort.stamina//100,6),TEAL)
        caption = "Firing…" if active else "Light fire"
        if self.done:
            caption = "Lift crucible" if q.molten else "Fire again"
        self.button("commit",(632,529,274,47),caption,not active and not q.reason,True)
        if self.drag is not None:
            sprite = self.pg.transform.scale(self.sprite(self.drag),(52,52))
            self.canvas.blit(sprite,sprite.get_rect(center=self.point))
        return self.canvas


def play(ctx,t):
    pg = t.pg
    bench = Smelter(ctx,t)
    box = pg.Rect(0,0,*SIZE).fit(t.screen.get_rect().inflate(-12,-12))
    if box.w>1165:
        box.size = (1165,753)
    box.center = t.screen.get_rect().center
    saved, clock = t.screen.copy(),pg.time.Clock()
    from .live_panels import StationHud
    hud = StationHud(t,saved)
    try:
        while True:
            box = hud.fit(box,SIZE)
            bench.advance(clock.tick(45))
            t.screen.blit(pg.transform.smoothscale(bench.draw(),box.size),box)
            pg.display.flip()
            for event in hud.events(box,clock):
                if event.type in (pg.WINDOWCLOSE,pg.QUIT):
                    raise WindowCloseRequested
                if event.type in (pg.WINDOWFOCUSLOST,pg.WINDOWRESIZED,pg.VIDEORESIZE):
                    pg.event.post(event)
                    return None
                if event.type==pg.KEYDOWN and event.key==pg.K_ESCAPE:
                    return None
                if event.type in (pg.KEYDOWN,pg.KEYUP) and event.key in (pg.K_q,pg.K_e):
                    if event.type==pg.KEYDOWN and event.key not in bench.held:
                        bench.activate("vent" if event.key==pg.K_q else "pump")
                    (bench.held.add if event.type==pg.KEYDOWN else bench.held.discard)(event.key)
                if event.type not in (pg.MOUSEBUTTONDOWN,pg.MOUSEMOTION,pg.MOUSEBUTTONUP):
                    continue
                if event.type!=pg.MOUSEMOTION and event.button not in (1,3):
                    continue
                point = tuple(round((v-o)*d/w) for v,o,d,w in zip(event.pos,box.topleft,SIZE,box.size))
                bench.point = point
                if event.type==pg.MOUSEBUTTONDOWN:
                    key = next((k for k,r in bench.buttons.items() if r.collidepoint(point)),None)
                    if event.button==3:
                        if isinstance(key,tuple) and key[0]==SCRAP:
                            bench.add(*key,single=True)
                        continue
                    if key=="close":
                        return None
                    payload = bench.activate(key)
                    if payload:
                        return payload
                elif event.type==pg.MOUSEBUTTONUP and event.button==1:
                    if bench.drag is not None and pg.Rect(403,69,503,240).collidepoint(point):
                        bench.add(bench.drag,1)
                    bench.drag = None
    finally:
        t.screen.blit(saved,(0,0))
        pg.display.flip()

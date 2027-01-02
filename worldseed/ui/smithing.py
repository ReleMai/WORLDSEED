"""Pointer-driven work at one real smithy fixture. Simulation commands own all changes."""
from math import cos, sin
from textwrap import wrap

from worldseed.entities.components import Inventory
from worldseed.sim.commands import SmithCommand
from worldseed.systems import smith_heat as heat, smith_patterns, smithing as shop
from worldseed.systems.smith_shop import ANVIL, MOLD, SMELTER, TROUGH, FURNACE, HAMMER, ARMOR_HAMMER
from . import forge_art as art, casting
from .smith_art import banner, scene
from worldseed.systems import smith_repair
from .field_style import INK, GOLD, CREAM, DEEP, SELECT, RULE, TIDE, diamond
from .pointer import WindowCloseRequested
from .pottery import Bench, MUTED, TEAL, CORAL, PANEL, sound

SIZE = (1000,628)
TABS = ("Tools","Weapons","Armor","Parts")
STEPS = {SMELTER:"Smelter",MOLD:"Ingot mold",FURNACE:"Furnace",ANVIL:"Anvil",TROUGH:"Quenching trough"}
BAR = (52,169,528,152)
PAGE = 18


class Forge(Bench):
    def __init__(self,ctx,t,uid):
        self.ctx,self.t,self.pg=ctx,t,t.pg
        self.sim,self.uid=ctx.sim,uid
        self.station=shop.station(ctx.sim,uid)
        self.inv=self.sim.entities.get(ctx.player_id,Inventory)
        self.canvas=self.pg.Surface(SIZE)
        self.sprites={}
        self.buttons={}
        self.point=(-1,-1)
        self.phase=self.hold=self.page=0
        self.striking=None
        self.flash=None
        self.tab=TABS[0]
        self.selected=self.notice=""
        self.patterns=smith_patterns.patterns(self.sim)
        self.stock=next((iid for iid in shop.STOCK if self.inv.count(iid)),next(iter(shop.STOCK)))
        self.fuel=next((i for i,f in enumerate(shop.FUELS) if self.inv.count(f)),0)
        self.hammer=ARMOR_HAMMER if self.pattern and self.pattern.tab=="Armor" else HAMMER
        self.result=None
        self.aim = None
        self.x,self.angle = 365,0
        self.elapsed = 0
        self.gear = ""
        self.repairs = False

    @property
    def job(self):
        return self.sim.state.smith_work

    @property
    def pattern(self):
        return self.patterns.get(self.job.get("rid"))

    def advance(self,ms):
        self.phase+=ms
        if self.striking is not None:
            self.hold=min(5000,self.hold+ms)
        if self.station!=MOLD or self.job.get("stage")!="crucible":
            return
        if self.aim:
            x,y,start = self.aim
            self.x = max(110,min(555,start+self.point[0]-x))
            self.angle = max(0,min(104,self.point[1]-y))
        if self.aim or "casting" in self.job:
            self.elapsed += ms
            while self.elapsed>=100 and self.job.get("stage")=="crucible":
                self.elapsed -= 100
                if min(heat.heat(self.job,self.sim.clock.minute))<heat.WORKABLE:
                    self.notice="The metal set. Reheat your crucible at the furnace."
                    break
                self.apply("pour",data=(self.x,self.angle))
                if self.job.get("stage")!="crucible":
                    self.release()
                    sound(self.t,"shard" if not self.job else "kiln")
                    break

    def press(self,key):
        if isinstance(key,tuple):
            kind,value=key
            if kind=="tab":
                self.tab,self.page,self.selected=value,0,""
            elif kind=="page":
                self.page,self.selected=value,""
            elif kind=="choose":
                self.selected=value
            elif kind=="hammer":
                self.hammer=value
            elif kind=="mode":
                self.repairs,self.page=value,0
            elif kind=="gear":
                self.gear=value
            elif kind=="stock":
                self.stock=value
            elif kind=="fuel":
                self.fuel=value
            elif kind=="strike":
                self.hold,self.striking=0,value
        elif key=="pour":
            self.aim=(*self.point,self.x)
        elif key=="heat_gear":
            self.apply(key,self.gear,(self.fuel,))
        elif key=="repair":
            self.apply(key,smith_repair.hammer(self.sim,self.job))
            if not self.job:
                sound(self.t,"hammer")
        elif key=="heat":
            self.apply(key,self.stock,(self.fuel,))
        elif key=="pattern":
            self.apply(key,self.selected)
            if self.pattern:
                self.hammer=ARMOR_HAMMER if self.pattern.tab=="Armor" else HAMMER
        elif key:
            self.apply(key)

    def release(self):
        i,ms=self.striking,self.hold
        self.striking,self.hold=None,0
        self.aim,self.angle=None,0
        if i is not None:
            self.apply("strike",self.hammer,(i,min(ms,3000)))
            self.flash=(i,self.phase)
            sound(self.t,"shard" if not self.job else "hammer")

    def apply(self,action,item="",data=()):
        job=self.job
        previous=job.get("stage")
        pattern=self.pattern
        response=self.sim.execute(SmithCommand(self.ctx.player_id,self.uid,action,item,data))
        if action=="pour" and not response.chat_reply:
            return
        self.notice=response.chat_reply
        if not self.job and previous and action in ("finish","strike"):
            self.result=(pattern,job)
            if action=="strike":
                self.fracture=art.fractured(self.pg,job,data[0])
        if previous!=self.job.get("stage"):
            self.patterns=smith_patterns.patterns(self.sim)
        self.buttons={}

    def lines(self,label,x,y,width=35,color=CREAM,size=15):
        for n,line in enumerate(wrap(label,width)):
            self.text(line,x,y+20*n,size,color)
        return y+20*len(wrap(label,width))

    def gauge(self,x,y,width,value,color,goal=None):
        self.rect((x,y,width,12),INK,RULE)
        if value:
            self.rect((x+2,y+2,round((width-4)*min(100,value)/100),8),color)
        if goal:
            a,b=goal
            self.rect((x+width*a//100,y-2,width*(b-a)//100,16),TEAL)
            diamond(self.pg,self.canvas,x+width*value//100,y+6,7,CREAM)

    def summary(self,w,row):
        self.text(w["material"][5:].title()+"  ·  "+str(w["count"])+" stock",648,116,22,GOLD,bold=True)
        if w["rid"]:
            art.preview(self,w["rid"],max(row)>=heat.WORKABLE,844,94)
        self.text(f"Purity {w['purity']}%     Cast quality {w['quality']}",648,151,16)
        self.text(f"Heat   {min(row)} – {max(row)}     / 100",648,182,16,CREAM)
        for i,h in enumerate(row):
            self.rect((648+i*19,199,17,12),art.metal_color(h))
        if w["rid"]:
            done=sum(v>=heat.READY for v in w["shape"])
            self.text(f"Formed {done}/16      Damage {w['damage']}%",648,234,16,CORAL if w["damage"] else TEAL)

    def catalog(self,w,can_set):
        tabs=list(TABS)
        for i,tab in enumerate(tabs):
            self.button(("tab",tab),(33+i*142,105,136,38),tab,primary=self.tab==tab)
            if self.tab==tab:
                self.rect((39+i*142,140,124,3),GOLD)
        items=[p for p in self.patterns.values() if p.tab==self.tab]
        page=items[PAGE*self.page:PAGE*(self.page+1)]
        if not self.selected and page:
            self.selected=page[0].rid
        for n,p in enumerate(page):
            x,y=34+n%6*95,156+n//6*99
            box=self.pg.Rect(x,y,87,91)
            hot=box.collidepoint(self.point)
            selected=p.rid==self.selected
            self.buttons["choose",p.rid]=box
            self.rect(box,SELECT if selected else TIDE if hot else INK,GOLD if selected or hot else RULE)
            self.icon(p.icon,x+43,y+34,56)
            words=wrap(p.name,13)
            for j,line in enumerate(words[:2]):
                self.text(line,x+43,y+66+j*14,12,CREAM if not p.locked else MUTED,"center")
            if p.locked:
                self.text("×",x+6,y+10,16,CORAL)
        self.button(("page",self.page-1),(34,463,87,34),"Prev",self.page>0)
        self.button(("page",self.page+1),(509,463,87,34),"Next",len(items)>(self.page+1)*PAGE)
        self.text(f"{len(items)} patterns   ·   Page {self.page+1} of {(len(items)+PAGE-1)//PAGE}",315,480,16,MUTED,"center")
        self.text("Select an icon to inspect the forging and fittings.",315,526,16,CREAM,"center")
        p=self.patterns.get(self.selected)
        if not p:
            return
        self.icon(p.icon,686,151,77)
        self.lines(p.name,743,135,20,GOLD,18)
        art.preview(self,p.rid,True,667,200)
        art.preview(self,p.rid,False,815,200)
        self.text(f"{p.units} stock   ·   "+"/".join(m[5:] for m in p.materials),648,266,14,CREAM)
        bill=", ".join(f"{n} {self.sim.registry.items[k].name}" for k,n in p.costs.items())
        y=self.lines(bill or "No extra fittings",648,293,37,MUTED,14)
        y=self.lines(p.note,648,y+10,38,TEAL,14)
        reason=shop.requirements(self.sim,w,p) if can_set else p.locked or "Bring heated stock from the furnace."
        self.lines(reason or f"Ready · {w['material'][5:]} on the anvil",648,y+10,37,CORAL if reason else TEAL,14)
        self.button("pattern",(647,452,304,40),"Set this pattern",not reason,True)
        if can_set:
            self.button("lift",(647,501,146,36),"Lift with tongs")
            self.button("bank",(804,501,147,36),"Stow unused")

    def hammering(self,w,row):
        p=self.pattern
        fine=self.hammer==ARMOR_HAMMER
        self.canvas.blit(art.anvil(self.pg),(19,108))
        self.rect((38,145,556,201),(50,49,51),(126,123,106),8)
        art.model(self.pg,self.canvas,BAR,p.rid,w["shape"],row,True)
        selected=self.striking
        for i,(h,n) in enumerate(zip(row,w["shape"])):
            box=self.pg.Rect(BAR[0]+i*33,149,33,191)
            self.buttons["strike",i]=box
            if self.striking is None and box.collidepoint(self.point):
                selected=i
            if i==selected:
                self.pg.draw.rect(self.canvas,GOLD,box,2,3)
            color=TEAL if n>=heat.READY else GOLD if h>=heat.WORKABLE else CORAL
            self.rect((box.x+3,323,27,7),INK)
            if n:
                self.rect((box.x+3,323,round(27*n/100),7),color)
            self.text(str(h),box.centerx,164,13,CREAM if h>=heat.WORKABLE else CORAL,"center",True)
        if selected is not None:
            x=68+selected*33
            y=199-min(60,self.hold//7)
            self.pg.draw.line(self.canvas,(101,60,31),(x,y),(x+55,y-59),10)
            self.pg.draw.line(self.canvas,(213,148,71),(x,y),(x+55,y-59),3)
            self.rect((x-14,y-12,30,28),(97,104,109),CREAM)
            self.rect((x-15,y+10,32,8),(157,160,157),GOLD)
        if self.flash:
            i,when=self.flash
            t=(self.phase-when)/320
            if t<1:
                self.canvas.blit(scene(self.pg,"sparksFX",(120,120),int(t*6)),(8+i*33,159))
                for j in range(19):
                    a=j*2.73
                    x=68+i*33+round(cos(a)*t*92)
                    y=243-round(abs(sin(a))*t*135-64*t*t)
                    self.pg.draw.line(self.canvas,(255,200-int(t*100),66),(x,y),(x+round(cos(a)*5),y-4),2)
        peak=heat.timing(p.rid,selected,fine)
        sweep=640 if fine else 1100
        target=peak*100//sweep
        self.text("SWING",43,419,15,GOLD,bold=True)
        self.gauge(121,413,461,min(100,100*self.hold//sweep),CORAL,(target-8,target+8))
        self.text("Hold a section, then release in green.",43,455,18,CREAM,bold=True)
        self.text("Numbers show heat. Below 45, metal can crack.",43,485,16,CORAL)
        self.text("Fill all 16 marks to green. Lift with tongs to reheat.",43,516,16,MUTED)
        self.summary(w,row)
        self.text(p.name,648,277,18,GOLD,bold=True)
        self.lines("Use the fine hammer on armor." if p.tab=="Armor" else "Use the heavy hammer for this shape.",648,307,38)
        for i,(iid,name) in enumerate(((HAMMER,"Heavy"),(ARMOR_HAMMER,"Fine"))):
            x=648+i*155
            self.button(("hammer",iid),(x,344,146,53),"      "+name,self.inv.count(iid),iid==self.hammer)
            self.icon(iid[5:],x+26,370,40)
        self.text(f"Best release   {peak/1000:.2f} s" if selected is not None else
                  "Aim at a section to see its timing.",648,423,16,TEAL)
        hint="Reheat for final quench." if min(row)<heat.WORKABLE else "Take to the trough." if heat.formed(w) else "Follow the dashed silhouette."
        self.text(hint,648,459,16,CREAM)
        self.button("lift",(648,487,302,48),"Lift with tongs",primary=True)

    def stock_buttons(self):
        for i,(iid,mat) in enumerate(shop.STOCK.items()):
            n=self.inv.count(iid)
            y=158+i*65
            self.button(("stock",iid),(648,y,302,58),f"{mat[5:].title()}  × {n}",n>0,iid==self.stock)
            self.icon(iid[5:],677,y+29,47)
            if n:
                batch=self.sim.metallurgy._peek_or_generic(iid,"player")
                self.text(f"Q{batch.quality}",933,y+29,14,TEAL,"midright")
        self.button("heat",(648,478,302,52),"Fire furnace  ·  1 fuel",bool(self.inv.count(self.stock)),True)

    def repairs_list(self):
        rows=smith_repair.candidates(self.sim)
        self.page=min(self.page,max(0,(len(rows)-1)//4))
        page=rows[4*self.page:4*self.page+4]
        if not page:
            self.lines("Bring a worn or broken metal tool, weapon or armor piece. Unequip worn gear first.",648,205,33,CREAM,17)
            return
        chosen=next((a for a in page if a.uid==self.gear),page[0])
        self.gear=chosen.uid
        for i,a in enumerate(page):
            y=158+i*55
            self.button(("gear",a.uid),(648,y,302,49),"",True,a==chosen)
            self.icon(smith_patterns.icon_for(a.base_item),673,y+25,40)
            self.text(a.name[:28],702,y+16,14,GOLD if a==chosen else CREAM)
            self.text(f"Condition {a.condition}%   ·   Q{a.quality}",702,y+34,13,MUTED)
        self.button(("page",self.page-1),(648,381,70,32),"Prev",self.page>0)
        self.button(("page",self.page+1),(880,381,70,32),"Next",4*self.page+4<len(rows))
        self.text(f"Page {self.page+1}",799,397,15,CREAM,"center")
        bill=smith_repair.quote(self.sim,chosen)
        self.lines("Rebuild with "+bill if bill else "Restore at the anvil while hot.",648,438,36,TEAL)
        self.button("heat_gear",(648,478,302,52),"Heat for repair  ·  1 fuel",True,True)

    def repair_view(self,w,row):
        a=self.sim.state.artifacts[w["repair"]]
        tool=smith_repair.hammer(self.sim,w)
        self.summary(w,row)
        self.canvas.blit(art.anvil(self.pg),(19,119))
        self.icon(smith_patterns.icon_for(a.base_item),310,240,185)
        self.lines(a.name,48,441,45,GOLD,20)
        self.text(f"Condition {a.condition}%   ·   Q{a.quality}",48,510,17,CREAM)
        bill=smith_repair.quote(self.sim,a)
        self.lines("Use "+self.sim.registry.items[tool].name+(" and "+bill if bill else "")+".",648,267,32,CREAM,17)
        hot=min(row)>=heat.WORKABLE
        self.button("repair",(648,367,302,48),"Repair" if hot else "Too cold",hot,True)
        self.button("lift",(648,425,302,48),"Lift to reheat")
        self.button("bank",(648,483,302,48),"Cancel repair")

    def other(self,w,row,stage):
        furnace=self.station==FURNACE
        trough=self.station==TROUGH
        kind="fire" if furnace else "trough"
        level=max(row)//10
        if furnace:
            from worldseed.systems.workshop_fire import burning
            lit=burning(self.sim.state,self.sim.clock.minute,self.uid,self.station)
            level=max(3,level) if lit else 0
        art.station_scene(self,kind,level)
        if w:
            self.summary(w,row)
            if "repair" in w:
                self.icon(smith_patterns.icon_for(w["item"]),313,264,124)
            elif stage not in ("crucible","rest"):
                art.model(self.pg,self.canvas,(142,252 if furnace else 273,340,92),
                          w["rid"],w["shape"],row)
        if furnace and not w:
            self.button(("mode",False),(648,104,146,42),"Ingots",True,not self.repairs)
            self.button(("mode",True),(804,104,146,42),"Repairs",True,self.repairs)
            if self.repairs:
                self.repairs_list()
            else:
                self.stock_buttons()
        elif stage in shop.WAIT:
            duration=w.get("fire_minutes",shop.WAIT[stage])
            left=max(0,w["last"]+duration-self.sim.clock.minute)
            self.gauge(648,308,302,100-100*left//duration,CORAL)
            self.text(f"{left} min remaining" if left else "Ready",648,346,18,TEAL)
            self.button("wait",(648,393,302,48),"Wait until ready",left>0)
            self.button("lift" if furnace else "collect",(648,460,302,48),"Lift with tongs" if furnace else "Collect ingots",left==0,True)
        elif furnace and stage in (*shop.IN_HAND,"rest"):
            self.button("heat",(648,388,302,52),"Reheat  ·  1 fuel",primary=True)
            if stage=="crucible":
                self.button("rest",(648,452,302,52),"Set down crucible")
        elif stage=="carry" and trough:
            ready=heat.formed(w) and min(row)>=heat.WORKABLE
            self.lines("A cooling dip sets the shape for a small bonus once. Reheat before working again.",648,283,36)
            self.button("dip",(648,390,302,48),"Cool between heats",max(row)>=heat.WORKABLE)
            self.button("finish",(648,453,302,48),"Final quench" if ready else "Check temper",heat.formed(w),True)
            if not ready:
                self.text("Reheat first" if heat.formed(w) else "Finish the shape first",647,524,15,CORAL)
        else:
            self.lines("Bring hot metal here in tongs.",648,302,33)
        guide=("Choose a fuel. Higher grades bring the metal to heat sooner." if furnace else
               "Quench fully formed work while every section is at least 45 heat. This rolls its quality, name and stats.")
        self.lines(guide,44,437,62,CREAM,17)
        if furnace and stage!="fire":
            for i,iid in enumerate(shop.FUELS):
                n=self.inv.count(iid)
                grade=shop.fuel_grade(self.sim.state,iid)
                x=40+i*277
                caption=f"{iid[5:].title()} ×{n}"
                if n:
                    caption+=f"   Q{grade} · {heat.firing_time(grade)} min"
                self.button(("fuel",i),(x,476,270,52),"      "+caption,n>0,self.fuel==i)
                self.icon(iid[5:],x+26,502,38)
        elif furnace:
            self.text("Use tongs to carry the hot metal to the anvil.",44,500,16,GOLD)

    def draw(self):
        self.buttons={}
        self.canvas.fill(INK)
        self.rect((6,6,988,616),DEEP,GOLD,9)
        banner(self,STEPS[self.station],46,258)
        for i,(station,name) in enumerate(STEPS.items()):
            x=340+i*112
            color=GOLD if self.station==station else MUTED
            diamond(self.pg,self.canvas,x,30,5,color)
            self.text(name.split()[0],x,55,15,color,"center",station==self.station)
        self.button("close",(883,25,86,40),"Close")
        self.rect((18,86,596,470),PANEL,RULE)
        self.rect((626,86,351,470),PANEL,RULE)
        w=self.job
        stage=w.get("stage","")
        row=heat.heat(w,self.sim.clock.minute) if w else [0]*16
        if self.result:
            p,job=self.result
            success=self.station==TROUGH
            if success:
                self.icon(p.icon,316,255,197)
                self.text("Final quench",316,402,28,GOLD,"center",title=True)
            else:
                self.canvas.blit(self.fracture,(19,108))
                self.text("Metal fractured",316,440,28,GOLD,"center",title=True)
                self.text("Reheat before striking a section below 45.",316,491,18,CREAM,"center")
                self.icon("component_metal_scraps",792,380,115)
            self.lines(p.name,650,140,25,GOLD,21)
            self.lines(self.notice,650,216,32)
            self.button("close",(650,468,300,54),"Leave station",primary=True)
        elif w.get("uid") and w["uid"]!=self.uid or (stage in shop.IN_HAND and self.station not in
                ((MOLD,FURNACE) if stage=="crucible" else (ANVIL,FURNACE,TROUGH))):
            self.summary(w,row)
            self.lines(shop.GUIDE[stage],60,279,48,GOLD,20)
        elif self.station==MOLD:
            casting.draw(self,w,row,stage)
        elif self.station==ANVIL:
            if stage=="carry":
                self.canvas.blit(art.anvil(self.pg),(19,119))
                if "repair" in w:
                    self.icon(smith_patterns.icon_for(w["item"]),310,240,174)
                else:
                    art.model(self.pg,self.canvas,BAR,w["rid"],w["shape"],row)
                self.text("Place the work to free your hands.",315,465,19,CREAM,"center")
                self.summary(w,row)
                self.button("place",(648,418,302,55),"Place on anvil",primary=True)
            elif "repair" in w:
                self.repair_view(w,row)
            elif self.pattern:
                self.hammering(w,row)
            else:
                self.catalog(w,stage=="anvil")
        else:
            self.other(w,row,stage)
        msg=self.notice or shop.GUIDE.get(stage,"Right-click each station in the workshop to use it.")
        if self.station==MOLD and stage=="crucible" and not self.notice:
            msg="Slide right to aim, then tip. The stream falls closer to the lip as the crucible empties."
        if not self.result:
            self.lines(msg,32,582,106,CREAM,15)
        return self.canvas


def play(ctx,t,furniture):
    uid=getattr(furniture,"uid",furniture)
    station=shop.station(ctx.sim,uid)
    if not station:
        return "Stand beside a free smithing station."
    if not hasattr(t,"pg"):
        return "Smithing requires pointer controls."
    if station==SMELTER:
        if ctx.sim.state.smith_work:
            return shop.GUIDE[ctx.sim.state.smith_work["stage"]]
        from .smelting import play as smelt
        data=smelt(ctx,t)
        if not data:
            return ""
        return ctx.sim.execute(SmithCommand(ctx.player_id,uid,"smelt","",data)).chat_reply
    pg=t.pg
    b=Forge(ctx,t,uid)
    box=pg.Rect(0,0,*SIZE).fit(t.screen.get_rect().inflate(-12,-12))
    if box.w>1250:
        box.size=(1250,785)
    box.center=t.screen.get_rect().center
    saved,clock=t.screen.copy(),pg.time.Clock()
    from .live_panels import StationHud
    hud=StationHud(t,saved)
    try:
        while True:
            box=hud.fit(box,SIZE)
            b.advance(clock.tick(45))
            t.screen.blit(pg.transform.smoothscale(b.draw(),box.size),box)
            pg.display.flip()
            for event in hud.events(box,clock):
                if event.type in (pg.WINDOWCLOSE,pg.QUIT):
                    raise WindowCloseRequested
                if event.type in (pg.WINDOWFOCUSLOST,pg.WINDOWRESIZED,pg.VIDEORESIZE):
                    pg.event.post(event)
                    return b.notice
                if event.type==pg.KEYDOWN and event.key==pg.K_ESCAPE:
                    return b.notice
                if event.type not in (pg.MOUSEMOTION,pg.MOUSEBUTTONDOWN,pg.MOUSEBUTTONUP):
                    continue
                b.point=tuple(round((v-o)*d/w) for v,o,d,w in zip(event.pos,box.topleft,SIZE,box.size))
                if event.type==pg.MOUSEMOTION or event.button!=1:
                    continue
                if event.type==pg.MOUSEBUTTONDOWN:
                    key=next((k for k,r in b.buttons.items() if r.collidepoint(b.point)),None)
                    if key=="close":
                        return b.notice
                    b.press(key)
                    if key in ("lift","bank","collect","dip","rest") and (not b.job or b.job["stage"] in (*shop.IN_HAND,"rest")):
                        return b.notice
                else:
                    b.release()
                if not shop.station(ctx.sim,uid):
                    return b.notice
    finally:
        t.screen.blit(saved,(0,0))
        pg.display.flip()

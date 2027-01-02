"""An observational cross-section. Commit a bounded sequence of stops on resolution."""
from worldseed.systems import lockpicking as locks
from worldseed.sim.commands import (LockpickDoorCommand, LockpickContainerCommand,
                                     LockpickCellCommand, LockpickBarrierCommand)
from .field_style import face, diamond
from .pointer import WindowCloseRequested
from .session import NavigationStack, RouteState

GILT=(241,198,121)
COPPER=(162,95,43)
DARK=(48,31,23)
PAPER=(243,225,183)
GREEN=(24,69,62)
LAMP=(142,244,192)
BED=(11,36,37)
RED=(156,49,29)
TITLES={"door":"Door latch","container":"Storage lock","cell":"Cell gate","ruin":"Ancient seal"}
TOOLS={locks.CRUDE:"Crude pick",locks.PLAIN:"Lockpick",locks.FINE:"Tempered pick"}


def label(state,inv,text):
    pick=locks.tool(state,inv)
    return text+" · "+(TOOLS[pick] if pick else "pick required")


def sweep(lock,elapsed):
    phase=elapsed% (2*lock.sweep_ms)
    return round(1000*(1-abs(phase/lock.sweep_ms-1)))


def paint(term,back,lock,kind,stops,height,manual=False,hud=None):
    pg=term.pg
    front=term.screen
    sheet=pg.Surface((848,516))
    draw=pg.draw

    def box(bounds,color,r=0):
        draw.rect(sheet,color,bounds,border_radius=r)

    def text(x,y,value,size,color=DARK,*,title=False,bold=False):
        ink=face(term,size,display=title,bold=bold).render(value,True,color)
        sheet.blit(ink,ink.get_rect(center=(x,y)))

    def brass(bounds):
        x,y,w,h=bounds
        box(bounds,DARK,5)
        for d,c in enumerate((COPPER,GILT,(196,132,68),(151,83,39)),1):
            box((x+d,y+d,w-2*d,h-2*d),c,4)
        draw.line(sheet,GILT,(x+5,y+4),(x+w-6,y+4))

    pins,misses,verdict=lock.assess(stops)
    n=len(lock.centers)
    for i,c in enumerate((DARK,COPPER,GILT,DARK,GREEN,GREEN,COPPER,PAPER)):
        box((2*i,2*i,848-4*i,516-4*i),c,15-i)
    for x in (33,815):
        for y in (33,483):
            diamond(pg,sheet,x,y,9,COPPER)
            diamond(pg,sheet,x,y,5,GREEN)
    text(424,48,TITLES[kind],30,GREEN,title=True)
    for x in (70,585):
        box((x,48,192,1),COPPER)
        for d in (0,192):
            diamond(pg,sheet,x+d,48,5,COPPER)
    brass((44,84,530,328))
    box((53,93,512,310),BED,6)
    for x in (66,551):
        for y in (105,390):
            draw.circle(sheet,COPPER,(x,y),7)
            draw.circle(sheet,GILT,(x,y),5,1)
            draw.line(sheet,DARK,(x-3,y+3),(x+3,y-3),2)
    def level(pos):
        return 351-round(182*pos/1000)
    for i,goal in enumerate(lock.centers):
        x=round(309+(i-(n-1)/2)*422/n)
        active=i==pins and verdict is None
        mark=level(goal)
        y=level(goal if i<pins else height if active else 0)
        radius=round(182*lock.margins[i]/1000)
        box((x-30,112,60,270),GREEN if active else (17,50,48),12)
        box((x-16,126,32,244),DARK,6)
        box((x-13,128,26,240),(9,22,24),4)
        # The moving needle lifts the spring, the other pins wait under load.
        spring=[(x+(-10 if j%2 else 10),128+round((y-29-128)*j/13)) for j in range(14)]
        draw.lines(sheet,(170,153,118),False,spring,2)
        for side in (-1,1):
            for t in range(11):
                edge=x+side*18
                draw.line(sheet,(114,132,114),(edge,level(100*t)),
                          (edge+side*(8 if t%5==0 else 4),level(100*t)))
            box((x+side*22-5,mark-radius,11,2*radius+1),LAMP if active or i<pins else (79,131,102),2)
        brass((x-14,y-29,28,30))
        box((x-9,y-22,3,19),GILT)
        box((x+4,y-24,5,20),(103,61,37))
        if i<pins:
            diamond(pg,sheet,x,116,7,LAMP)
        if active:
            box((x-34,y-2,68,4),GILT)
            diamond(pg,sheet,x,y,6,PAPER)
            lift=x,y+3
    if verdict is None:
        x,y=lift
        draw.lines(sheet,DARK,False,[(x,y),(x+10,381),(422,381)],8)
        draw.lines(sheet,(197,203,186),False,[(x,y),(x+10,379),(422,379)],4)
        brass((411,368,125,23))
        for t in range(422,522,9):
            draw.line(sheet,DARK,(t,387),(t+6,372),4)
    # Escutcheon and ward.
    for r,c in ((54,DARK),(52,COPPER),(50,GILT),(47,COPPER),(43,GREEN),(36,GILT),(34,GREEN)):
        draw.circle(sheet,c,(690,152),r)
    draw.circle(sheet,BED,(690,145),12)
    draw.polygon(sheet,BED,[(685,149),(695,149),(700,175),(680,175)])
    text(690,229,TOOLS[lock.tool],20,GREEN,bold=True)
    text(690,254,f"{lock.minutes} min · {pins}/{n} set",17)
    text(690,286,f"{lock.strikes-misses} misses left",15,COPPER,bold=True)
    for i in range(lock.strikes):
        diamond(pg,sheet,round(690+20*(i-(lock.strikes-1)/2)),307,7,
                RED if i<misses else GREEN)
    text(690,334,f"{lock.breakage}% break on failure",15)
    button=pg.Rect(593,358,195,50)
    box(button,GREEN if verdict is not False else RED,6)
    draw.rect(sheet,GILT,button.inflate(-6,-6),1,border_radius=4)
    text(690,383,("Opened" if verdict else "Held") if verdict is not None else "Set pin",19,PAPER,bold=True)
    text(424,446,"Align the gold line with the green marks.",19,GREEN,bold=True)
    instructions="Up / Down to adjust    ·    " if manual else ""
    text(424,473,instructions+"Space or click to set    ·    Esc to leave",16)
    w,h=front.get_size()
    k=min(1,(w-6)/848,(h-6)/516)
    art=pg.transform.smoothscale(sheet,(max(1,int(848*k)),max(1,int(516*k)))) if k<1 else sheet
    place=art.get_rect(center=(w//2,h//2))
    if hud:
        place=hud.fit(place,sheet.get_size())
        if place.size!=art.get_size():
            art=pg.transform.smoothscale(sheet,place.size)
    front.blit(back,(0,0))
    front.blit(art,place)
    return place


def play(term,lock,kind):
    nav=NavigationStack(RouteState("pick-lock",TITLES[kind]))
    pg=term.pg
    back=term.screen.copy()
    back.fill((110,118,114),special_flags=pg.BLEND_RGB_MULT)
    from .live_panels import StationHud
    hud=StationHud(term,back)
    clock=pg.time.Clock()
    manual=getattr(term,"_reduced_motion",False)
    stops=()
    start=pg.time.get_ticks()
    height=500
    finished=False
    while True:
        now=pg.time.get_ticks()
        if not manual and not finished:
            height=sweep(lock,now-start)
        place=paint(term,back,lock,kind,stops,height,manual,hud)
        pg.display.flip()
        if finished and now-start>=360:
            return stops
        for e in hud.events(place,clock):
            if e.type==pg.QUIT:
                raise WindowCloseRequested()
            if finished:
                continue
            key=e.key if e.type==pg.KEYDOWN else None
            mouse=e.button if e.type==pg.MOUSEBUTTONDOWN else 0
            if e.type in (pg.VIDEORESIZE,getattr(pg,"WINDOWRESIZED",-1)):
                if e.type==pg.VIDEORESIZE:
                    term._resize(e.w,e.h)
                else:
                    term._resize(e.x,e.y)
                return None
            if key==pg.K_ESCAPE or mouse==3:
                nav.back()
                return None
            if manual and (key in (pg.K_UP,pg.K_DOWN) or e.type==pg.MOUSEWHEEL):
                step=e.y if e.type==pg.MOUSEWHEEL else (1 if key==pg.K_UP else -1)
                height=max(0,min(1000,height+25*step))
            if now-start>=140 and (key in (pg.K_SPACE,pg.K_RETURN) or mouse==1):
                stops+=(height,)
                finished=lock.assess(stops)[2] is not None
                start=now
                if not finished:
                    height=500 if manual else 0
        clock.tick(60)


def attempt(ctx,term,kind,target):
    from worldseed.app import UI_BACK
    sim=ctx.sim
    lock=locks.preview(sim,kind,target)
    if isinstance(lock,str):
        return lock
    with term.pause_realtime():
        stops=play(term,lock,kind) if hasattr(term,"pg") else manual_pins(term,lock)
    if stops is None:
        return UI_BACK
    if kind=="ruin":
        command=LockpickBarrierCommand(ctx.player_id,target.x,target.y,target.z,stops)
    else:
        command={"cell":LockpickCellCommand,"door":LockpickDoorCommand,
                 "container":LockpickContainerCommand}[kind](ctx.player_id,target,stops)
    result=sim.execute(command)
    return result.chat_reply or (sim.log[-1].message if sim.log else "")


def manual_pins(term,lock):
    from .widgets import select_menu
    nav=NavigationStack(RouteState("pick-lock","Lockpicking"))
    stops=()
    while True:
        i,misses,done=lock.assess(stops)
        if done is not None:
            return stops
        r=lock.margins[i]
        title=f"Pin {i+1} · Set between {lock.centers[i]-r} and {lock.centers[i]+r}"
        value=select_menu(term,title,[(str(x),str(x)) for x in range(0,1001,50)],state=nav.current)
        if not value:
            return None
        stops+=(int(value),)

"""Select one real good among the clutter. Only the release commits a lift."""
from math import hypot
from time import monotonic

from worldseed.sim.commands import StealContainerCommand, StealMarketCommand
from .field_style import ART
from .pointer import WindowCloseRequested

SLOTS = ((115,154),(280,132),(448,165),(608,130),(157,295),(310,260),(471,304),(591,248))
SIZE = 720,470


def risk(speed):
    return min(100,max(0,round((speed-210)/5)))


def play(ctx,t,goods,*,town=None,container=None):
    pg = t.pg
    sim = ctx.sim
    ids = sorted(i for i,count in goods.items() if count>0 and i in ctx.registry.items)
    if not ids:
        return "Nothing left here."
    if sim.state.player_hunting_stance!="stalk":
        return "Select Sneak mode before stealing."
    canvas = pg.Surface(SIZE)
    bg = pg.transform.scale(pg.image.load(str(ART/"gatehouse/coffer.png")),(720,432))
    scrap = pg.image.load(str(ART/"gatehouse/clutter.png"))
    for i in range(27):
        j = (i*7)%16
        piece = scrap.subsurface(((j%4)*64,(j//4)*64,64,64))
        bg.blit(pg.transform.rotate(piece,i*47%360),(53+(i*131)%536,55+(i*47)%231))
    pages = (len(ids)+7)//8
    saved = t.screen.copy()
    box = pg.Rect(0,0,*SIZE).fit(t.screen.get_rect().inflate(-20,-20))
    if box.w>900:
        box.size=(900,588)
    box.center = t.screen.get_rect().center
    page = peak = distance = 0
    held = None
    point = (0,0)
    clock = pg.time.Clock()

    def caption(message,xy,color=(250,223,165)):
        image=t.small_font.render(message,True,color)
        canvas.blit(image,image.get_rect(center=xy))

    def paint():
        canvas.fill((14,30,28))
        canvas.blit(bg,(0,0))
        pg.draw.rect(canvas,(18,34,31),(12,9,696,40),border_radius=6)
        caption("Lift slowly into the green strip    ·    Esc to leave",(360,29))
        icons={}
        for iid,xy in zip(ids[page*8:page*8+8],SLOTS):
            icon=t._panel_item_sprite(iid,(0,0,76,76))
            if not icon:
                continue
            rect=icon.get_rect(center=xy)
            icons[iid]=rect.inflate(12,12)
            if iid!=held:
                canvas.blit(icon,rect)
        pg.draw.rect(canvas,(32,79,60),(12,380,696,46),border_radius=4)
        name=held or next((i for i,r in icons.items() if r.collidepoint(point)),None)
        pressure=risk(peak)*(2 if sim.interiors.player_presence() else 1)
        caption((ctx.registry.items[name].name if name else "Find the goods")+
                (f"    ·    Noise risk {min(100,pressure)}%" if held else "    ·    Take one"),
                (360,403),(255,159,114) if pressure>40 else (247,230,177))
        caption("‹   Previous",(82,448))
        caption(f"{page+1} / {pages}",(360,448))
        caption("Next   ›",(638,448))
        if held:
            icon=t._panel_item_sprite(held,(0,0,76,76))
            canvas.blit(icon,icon.get_rect(center=point))
        t.screen.blit(pg.transform.scale(canvas,box.size),box)
        pg.display.flip()
        return icons

    try:
        icons=paint()
        while True:
            event=pg.event.wait()
            if event.type in (pg.WINDOWCLOSE,pg.QUIT):
                raise WindowCloseRequested
            if event.type in (pg.WINDOWFOCUSLOST,pg.WINDOWRESIZED,pg.VIDEORESIZE):
                pg.event.post(event)
                return ""
            if event.type==pg.KEYDOWN and event.key==pg.K_ESCAPE:
                return ""
            if event.type not in (pg.MOUSEBUTTONDOWN,pg.MOUSEMOTION,pg.MOUSEBUTTONUP):
                continue
            prev=point
            point=tuple(round((v-o)*d/w) for v,o,d,w in zip(event.pos,box.topleft,SIZE,box.size))
            x,y=point
            now=monotonic()
            if event.type==pg.MOUSEBUTTONDOWN:
                if event.button==3:
                    return ""
                if event.button==1:
                    if 426<y<470:
                        page=max(0,min(pages-1,page+int(x>540)-int(x<180)))
                    held=next((i for i,r in icons.items() if r.collidepoint(point)),None)
                    start=now
                    distance=peak=0
            elif held:
                distance+=hypot(x-prev[0],y-prev[1])
                peak=max(peak,distance/max(.11,now-start))
                if event.type==pg.MOUSEBUTTONUP and event.button==1:
                    if 12<x<708 and 380<=y<426:
                        command=(StealMarketCommand(ctx.player_id,town.uid,held,noise=risk(peak))
                                 if town else StealContainerCommand(ctx.player_id,container.uid,held,noise=risk(peak)))
                        sim.execute(command)
                        return sim.log[-1].message if sim.log else ""
                    held=None
            if not pg.event.peek(pg.MOUSEMOTION):
                icons=paint()
                clock.tick(60)
    finally:
        t.screen.fill((0,0,0,0))
        t.screen.blit(saved,(0,0))

"""Drag over visible beds, then run committed walking and field work at 8x."""
from contextlib import nullcontext
from math import floor
from functools import lru_cache
from pathlib import Path

from worldseed.presentation.approach_walk import ApproachWalk
from worldseed.systems import field_orders as orders
from .auto_pickup import walk_to_visible_target
from .pointer import WindowCloseRequested
from .session import RouteState


@lru_cache(maxsize=2)
def _icon(pg, action):
    path = Path(__file__).resolve().parents[1] / 'assets' / 'sprites' / 'ui' / 'field_orders.png'
    sheet = pg.image.load(str(path))
    return sheet.subsurface(({'gather':64,'resource':64,'harvest':32}.get(action,0),0,32,32)).copy()


def _cell(view, pos):
    return tuple(view[side] + floor((p-view[axis])/view['tile_px'])
                 for p,side,axis in zip(pos, ('left','top'), ('grid_x','grid_y')))


def _draw(term, view, action, start, cursor, selection):
    pg = term.pg
    screen = term.screen
    bounds = view['used']
    before = screen.get_clip()
    screen.set_clip(bounds)
    try:
        size = view['tile_px']
        def point(x,y):
            return (round(view['grid_x'] + (x-view['left'])*size),
                    round(view['grid_y'] + (y-view['top'])*size))
        def rect(x,y,right,bottom):
            a,b = point(x,y)
            c,d = point(right+1,bottom+1)
            return pg.Rect(a,b,c-a,d-b)
        ready = (165,232,141)
        noun = {'resource':'resources','gather':'ground piles'}.get(action,'plants')
        prompt = f'Drag across {noun}   ·   Esc to cancel'
        if start is not None:
            x1,x2 = sorted((start[0],cursor[0]))
            y1,y2 = sorted((start[1],cursor[1]))
            edge = (245,206,123) if selection else (255,134,112)
            pg.draw.rect(screen,edge,rect(x1,y1,x2,y2),2)
            if selection is None:
                prompt = f'Choose up to {orders.MAX_PLOTS} {noun} in a {orders.MAX_SIDE} × {orders.MAX_SIDE} box'
            else:
                plots, skipped = selection
                for x,y in plots:
                    if size == 1:
                        pg.draw.circle(screen,ready,point(x,y),11,2)
                    else:
                        pg.draw.rect(screen,ready,rect(x,y,x,y).inflate(-6,-6),2,border_radius=4)
                prompt = f'{len(plots)} ready   ·   {skipped} skipped   ·   Release to start'
        caption = action.title() + '   /   ' + prompt
        text = term.small_font.render(caption,True,(255,237,193))
        panel = pg.Rect(0,0,min(text.get_width()+66,bounds.width),max(40,text.get_height()+20))
        panel.midtop = bounds.centerx,bounds.y+max(0,min(85,bounds.height-panel.height))
        pg.draw.rect(screen,(18,41,33),panel,border_radius=5)
        pg.draw.rect(screen,(190,144,83),panel,1,border_radius=5)
        screen.blit(_icon(getattr(term,'_native_pg',pg),action),(panel.x+7,panel.centery-16))
        screen.blit(text,(panel.x+46,panel.centery-text.get_height()//2))
    finally:
        screen.set_clip(before)
    pg.display.flip()


def drag(term, sim, action, *, view=None, select=None):
    pg = term.pg
    view = view or term._hover_context
    if not view:
        return None
    saved = term.screen.copy()
    start = None
    selection = None
    cursor = None
    _draw(term,view,action,start,cursor,selection)
    while True:
        event = pg.event.wait()
        if event.type in (pg.QUIT, pg.WINDOWCLOSE):
            raise WindowCloseRequested
        if event.type in (pg.VIDEORESIZE, pg.WINDOWRESIZED):
            if event.type == pg.VIDEORESIZE:
                term._resize(event.w,event.h)
            else:
                term._resize(event.x,event.y)
            return None
        if (event.type == pg.WINDOWFOCUSLOST or not getattr(term, '_focused', True)
                or event.type == pg.KEYDOWN and event.key == pg.K_ESCAPE
                or event.type == pg.MOUSEBUTTONDOWN and event.button == 3):
            return None
        if event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
            if not view['used'].collidepoint(event.pos):
                continue
            start = _cell(view,event.pos)
        elif event.type not in (pg.MOUSEMOTION,pg.MOUSEBUTTONUP) or start is None:
            continue
        if event.type == pg.MOUSEBUTTONUP and event.button != 1:
            continue
        here = _cell(view,event.pos)
        if here != cursor:
            cursor = here
            if select:
                selection = select(start,cursor)
            elif action=='gather':
                from .auto_pickup import select_area
                selection = select_area(sim,start,cursor)
            else:
                selection = orders.select(sim,start,cursor,action)
            term.screen.fill((0,0,0,0))
            term.screen.blit(saved,(0,0))
            _draw(term,view,action,start,cursor,selection)
        if event.type == pg.MOUSEBUTTONUP:
            if not view['used'].collidepoint(event.pos) or selection is None:
                return None
            return selection[0]


def run(ctx, term, nav, action):
    from worldseed import app
    sim = ctx.sim
    if sim.combat_active():
        return 'Resolve the threat before tending fields.'
    driver = getattr(term,'_time_driver',None)
    if driver and driver.paused:
        return 'World paused. Space resumes walking.'
    paint = lambda: app._present_game_frame(term,ctx,None,f'{action.title()}  ·  Esc to stop')
    nav.push(RouteState('field_selection','Select plants'))
    try:
        with driver.pause_realtime() if driver else nullcontext():
            paint()
            selector = None
            if action=='resource':
                from .resource_orders import select_area
                selector = lambda a,b: select_area(ctx,a,b)
            plots = drag(term,sim,action,select=selector)
    finally:
        nav.pop()
    if plots is None:
        return None
    if action=='gather':
        from .auto_pickup import collect_area
        return collect_area(sim,ctx.player_id,plots,ApproachWalk(term,sim,paint))
    if action=='resource':
        from .resource_orders import gather
        return gather(ctx, plots, ApproachWalk(term, sim, paint))
    if not plots:
        return ('No ripe permitted plants. Other owners require a job or individual action.'
                if action == 'harvest' else 'No visible weeds on land you can tend.')
    previous = driver.speed if driver else None
    animation = ApproachWalk(term,sim,paint)
    animation.duration = .170/8
    def cancelled():
        return (term._field_cancel or not getattr(term,'_focused',True)
                or bool(driver and driver.paused) or animation.interrupted())
    def step(*args, **kwargs):
        return walk_to_visible_target(*args,animate=animation,**kwargs)
    try:
        term._field_cancel = False
        term._field_pace = True
        if driver:
            driver.set_speed(3)
        paint()
        return orders.execute(sim,ctx.player_id,action,plots,step,cancelled)
    finally:
        term._field_pace = False
        term._field_cancel = False
        if driver:
            driver.set_speed(previous)
            driver.reset_baseline()

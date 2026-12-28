"""Plan-view furnishing controls for a player's completed homestead."""
from __future__ import annotations

from worldseed.entities.components import Inventory
from worldseed.sim.commands import FurnishHomeCommand
from worldseed.systems.home_furnishings import catalog, candidate, check_layout
from worldseed.systems.interiors import room_at
from worldseed.systems.workshops import STATION_PIECE_ALIASES
from worldseed.ui.home_designer import frame, footer, label, tile, fixture_image, MINT, GOLD, CREAM, PREFIX, _button
from worldseed.ui.session import NavigationStack, RouteState


def _palette(ctx,t,side,costs,state):
    pg=t.pg
    x,y,w,h=side
    for i,title in enumerate(('Furniture','Workshops')):
        _button(t,(x+i*(w//2+2),y,w//2-2,30),title,PREFIX+'group:'+str(i),
                prominent=i==state['group'])
    rows=[k for k in costs if int(k in STATION_PIECE_ALIASES)==state['group']]
    page=state['index']//6
    chosen=rows[state['index']]
    step=min(92,max(58,(h-222)//2))
    for i,key in enumerate(rows[page*6:page*6+6]):
        box=pg.Rect(x+i%3*(w//3),y+38+i//3*step,w//3-4,step-4)
        tile(t,box,key==chosen,hover=box.collidepoint(t._last_mouse),raised=True)
        fixture_image(t,key,box.inflate(-16,-12))
        t._ui_target(box,PREFIX+'pick:'+str(page*6+i))
    by=y+38+step*2+4
    _button(t,(x,by,47,27),'<',PREFIX+'prev',enabled=page>0)
    _button(t,(x+w-47,by,47,27),'>',PREFIX+'next',enabled=(page+1)*6<len(rows))
    label(t,f'{page+1} / {(len(rows)+5)//6}',(side.centerx,by+13),w-98,MINT,centered=True)
    label(t,ctx.registry.settlement_pieces[chosen].name,(x,by+48),w,GOLD,title=True,size=15)
    inv=ctx.entities.get(ctx.player_id,Inventory)
    line_step=min(32,(side.bottom-45-by-61)//3)
    for i,(key,n) in enumerate(costs[chosen].items()):
        have=inv.count(key)
        top=by+61+i*line_step
        t._panel_item_icon(key,pg.Rect(x,top,line_step,line_step))
        label(t,ctx.registry.items[key].name,(x+line_step+5,top+line_step//2),w-line_step-72,size=14)
        label(t,f'{have} / {n}',(x+w-64,top+line_step//2),62,color=MINT if have>=n else GOLD)
    return chosen


def _floor(ctx,t,plan,room,area,chosen,state):
    pg=t.pg
    r=room.rect
    scale=min(area.w/r.w,area.h/r.h)
    floor=pg.Rect(0,0,round(r.w*scale),round(r.h*scale))
    floor.center=area.center
    def where(x,y):
        return (floor.x+round((x-r.x)*scale),floor.y+round((y-r.y)*scale))
    def project(bounds):
        return pg.Rect(*where(bounds.x,bounds.y),max(2,round(bounds.w*scale)),max(2,round(bounds.h*scale)))
    old=t.screen.get_clip()
    t.screen.set_clip(floor)
    for j in range(0,r.h,500):
        band=pg.Rect(floor.x,floor.y+round(j*scale),floor.w,round(500*scale)+1)
        pg.draw.rect(t.screen,(84,64,44) if j%1000 else (76,57,39),band)
        pg.draw.line(t.screen,(56,46,35),band.topleft,band.topright)
    for i in range(0,r.w,500):
        point=where(r.x+i,r.y)
        pg.draw.line(t.screen,(108,87,58),point,(point[0],floor.bottom))
    if plan.layout_id=='core:modular_home':
        gap=round(600*scale)
        pg.draw.rect(t.screen,(46,71,64),(floor.centerx-gap//2,floor.y,gap,floor.height))
        pg.draw.rect(t.screen,(46,71,64),(floor.x,floor.centery-gap//2,floor.width,gap))
    for wall in plan.walls:
        if r.overlaps(wall):
            pg.draw.rect(t.screen,(189,157,100),project(wall))
    if r.contains(plan.entry_x,plan.entry_y):
        entry=where(plan.entry_x,plan.entry_y)
        pg.draw.circle(t.screen,(24,43,44),entry,21)
        label(t,'Exit',entry,40,GOLD,centered=True,size=13)
    for obj in plan.furniture:
        if r.overlaps(obj.rect):
            box=project(obj)
            tile(t,box)
            fixture_image(t,obj.piece_id,box.inflate(-6,-6))
    actor=ctx.sim.interiors.player_presence()
    if r.contains(actor.x,actor.y):
        point=where(actor.x,actor.y)
        pg.draw.circle(t.screen,(11,29,38),point,11)
        pg.draw.circle(t.screen,MINT,point,7)
    def center(pos):
        x,y=pos
        return (r.x+round((x-floor.x)/scale/250)*250,r.y+round((y-floor.y)/scale/250)*250)
    hover=center(t._last_mouse) if floor.collidepoint(t._last_mouse) else None
    pinned=state.get('point')
    target=hover or pinned
    if not target:
        t.screen.set_clip(old)
        t._ui_target(floor,PREFIX+'target')
        return center,''
    obj=candidate(chosen,*target,state['turns'])
    box=project(obj)
    issue=check_layout(ctx.sim,plan,obj)
    pg.draw.rect(t.screen,(102,51,39) if issue else (44,97,80),box,border_radius=4)
    fixture_image(t,chosen,box.inflate(-6,-6))
    pg.draw.rect(t.screen,(242,139,97) if issue else MINT,box,2,border_radius=4)
    if pinned and pinned!=target:
        pg.draw.circle(t.screen,GOLD,where(*pinned),7,2)
    t.screen.set_clip(old)
    t._ui_target(floor,PREFIX+'target')
    return center,issue


def draw_interior(ctx,t,plan,costs,state,notice):
    bounds,board,side=frame(t,'Interior design')
    room=plan.rooms[state['room']]
    piece=_palette(ctx,t,side,costs,state)
    _button(t,(board.x+6,board.y+6,38,28),'<',PREFIX+'prior',enabled=len(plan.rooms)>1)
    _button(t,(board.right-44,board.y+6,38,28),'>',PREFIX+'after',enabled=len(plan.rooms)>1)
    title=f"{room.name}   ·   {state['room']+1} / {len(plan.rooms)}"
    label(t,title,(board.centerx,board.y+19),board.w-98,GOLD,title=True,centered=True)
    area=board.inflate(-14,-56)
    area.y+=12
    locate,issue=_floor(ctx,t,plan,room,area,piece,state)
    ready=state.get('point') is not None
    _button(t,(side.x,side.bottom-35,86,35),'Rotate',PREFIX+'rotate')
    _button(t,(side.x+92,side.bottom-35,side.w-92,35),'Install',PREFIX+'install',enabled=ready,prominent=True)
    instructions=('Preview pinned. Rotate to change its footprint, or install to spend the listed materials.'
                  if ready else 'Click the floor to pin the preview. Install spends the listed materials.')
    footer(t,bounds,board,notice or issue or instructions,
           'Green lanes stay clear.   ·   Right-click furniture in play to use or move it.   ·   Esc close')
    return locate,piece


def interior_designer(ctx,t,plan):
    actor=ctx.sim.interiors.player_presence()
    room=room_at(plan,actor.x,actor.y) or plan.rooms[0]
    nav=NavigationStack(RouteState('interior_designer','Interior design'))
    state=nav.current.payload
    state.update(room=plan.rooms.index(room),group=0,index=0,turns=0)
    costs=catalog(ctx.registry)
    notice=''
    while ctx.sim.interiors.current_plan() is plan:
        locate,piece=draw_interior(ctx,t,plan,costs,state,notice)
        key=t.read_key()
        if key=='ESC':return
        if key=='UI_REDRAW':continue
        action=key.removeprefix(PREFIX)
        notice=''
        if action=='target':
            state['point']=locate(t._last_mouse)
            continue
        if action=='install' and state.get('point'):
            before=len(plan.furniture)
            ctx.sim.execute(FurnishHomeCommand(ctx.player_id,plan.uid,piece,*state['point'],state['turns']))
            notice=ctx.sim.log[-1].message
            if len(plan.furniture)>before:
                state.pop('point',None)
            continue
        if action.startswith('group:'):
            state.update(group=int(action.split(':')[1]),index=0)
        elif action.startswith('pick:'):
            state['index']=int(action.split(':')[1])
        elif action in ('prev','next'):
            state['index']=(state['index']//6+(-1 if action=='prev' else 1))*6
        elif action in ('prior','after'):
            state['room']=(state['room']+(-1 if action=='prior' else 1))%len(plan.rooms)
        elif action=='rotate':
            state['turns']^=1
            continue
        else:
            continue
        state['turns']=0
        state.pop('point',None)

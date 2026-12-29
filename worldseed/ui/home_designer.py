"""Graphical homestead drafts, projected from the same catalog as construction."""
from __future__ import annotations

from worldseed.entities.components import Inventory
from worldseed.sim.commands import ExtendHouseCommand
from worldseed.systems import ports
from worldseed.systems.home_design import MODULES, outline, check_rooms, materials
from worldseed.systems.homestead_blueprints import carried_material
from worldseed.ui.field_style import face, tile, diamond, GOLD, CREAM, RULE
from worldseed.ui.homestead_panels import _button
from worldseed.ui.session import NavigationStack, RouteState

MINT = (137,215,186)
PAPER = (19,47,55)
GRID = (29,63,70)
PREFIX = 'UI_ACTION:home:'


def label(t, value, point, width, color=CREAM, *, centered=False, size=15, title=False):
    font=face(t,size,display=title)
    ink=font.render(t._fit_ui_text(str(value),font,max(1,width)),True,color)
    dest=ink.get_rect(center=point) if centered else ink.get_rect(midleft=point)
    t.screen.blit(ink,dest)


def fixture_image(t, piece, rect):
    if piece.startswith('core:port_'):
        from .port_art import picture
        image = picture(t,piece,min(rect.w,rect.h))
        t.screen.blit(image,image.get_rect(center=rect.center))
        return
    from worldseed.ui.interior_view import _furniture_sprite
    image=_furniture_sprite(t,None,rect,piece_id=piece)
    if image is not None:
        t.screen.blit(image,image.get_rect(center=rect.center))


def frame(t,title):
    t._current_presentation='home_design'
    x,y,w,h,cx,cy,cw=t._floating_feature_shell('home_design','Build',title,show_heading=False)
    rail=max(230,min(308,cw//3))
    board=t.pg.Rect(cx,cy,cw-rail-12,y+h-90-cy)
    side=t.pg.Rect(board.right+12,cy,rail,board.h)
    t.pg.draw.rect(t.screen,PAPER,board,border_radius=5)
    t.pg.draw.rect(t.screen,RULE,board,1,border_radius=5)
    return (x,y,w,h),board,side


def footer(t,bounds,board,status,help_text):
    x,y,w,h=bounds
    label(t,status,(board.x,board.bottom+21),w-46,GOLD)
    t._draw_floating_footer(x,y,w,h,help_text)
    t.pg.display.flip()
    t.clock.tick(60)


def module_card(t,box,kind,chosen,token,modules=MODULES):
    tile(t,box,selected=chosen,hover=box.collidepoint(t._last_mouse),raised=True)
    name,piece,_=modules[kind]
    picture=t.pg.Rect(box.x+7,box.centery-14,36,28)
    if piece:
        fixture_image(t,piece,picture)
    else:
        t.pg.draw.rect(t.screen,GOLD,picture.inflate(-9,-6),2)
    label(t,name,(box.x+51,box.centery),box.w-55,GOLD if chosen else CREAM)
    t._ui_target(box,PREFIX+token)


def draft_board(t,board,existing,extra,center,modules=MODULES):
    port = modules is ports.MODULES
    pg=t.pg
    cells={(0,0):'hall'}
    cells.update({(x,y):kind for x,y,kind in existing+extra})
    locked={(0,0)}|{(x,y) for x,y,kind in existing}
    sockets=outline(existing+extra)
    all_points=set(cells)|sockets|{(0,1)}
    xs,ys=zip(*all_points)
    area=board.inflate(-20,-82)
    fit=min(106,area.w//(max(xs)-min(xs)+1),area.h//(max(ys)-min(ys)+1))
    pitch=max(40,fit)
    cx,cy=center if center is not None else ((min(xs)+max(xs))/2,(min(ys)+max(ys))/2)
    def rect(x,y):
        r=pg.Rect(0,0,pitch,pitch)
        r.center=(round(area.centerx+(x-cx)*pitch),round(area.centery+(y-cy)*pitch))
        return r
    old=t.screen.get_clip()
    t.screen.set_clip(area)
    for x in range(area.x,area.right,18):
        pg.draw.line(t.screen,GRID,(x,area.y),(x,area.bottom))
    for y in range(area.y,area.bottom,18):
        pg.draw.line(t.screen,GRID,(area.x,y),(area.right,y))
    for x,y in sorted(sockets):
        cell=rect(x,y)
        if not area.colliderect(cell):continue
        box=cell.inflate(-10,-10)
        hover=box.collidepoint(t._last_mouse)
        if hover:pg.draw.rect(t.screen,(43,91,86),box,border_radius=5)
        pg.draw.rect(t.screen,MINT if hover else (77,132,127),box,1,border_radius=5)
        pg.draw.line(t.screen,MINT,(box.centerx-7,box.centery),(box.centerx+7,box.centery),2)
        pg.draw.line(t.screen,MINT,(box.centerx,box.centery-7),(box.centerx,box.centery+7),2)
        t._ui_target(box.clip(area),PREFIX+f'add:{x}:{y}')
    for (x,y),kind in cells.items():
        cell=rect(x,y)
        if not area.colliderect(cell):continue
        box=cell.inflate(-3,-3)
        name,piece,_=modules.get(kind,modules['deck'] if port else ('Main hall','',{}))
        hover=cell.collidepoint(t._last_mouse) and (x,y) not in locked
        pg.draw.rect(t.screen,(80,55,44) if hover else (78,68,46) if kind=='hall' else (36,79,78),box)
        pg.draw.rect(t.screen,GOLD if (x,y) in locked else MINT,box,2)
        if piece and pitch>=62:
            fixture_image(t,piece,pg.Rect(cell.x+11,cell.y+10,cell.w-22,cell.h-37))
        if kind=='hall' and not port and pitch>=62:
            diamond(pg,t.screen,cell.centerx,cell.centery-8,9,GOLD)
        caption='Remove' if hover else name
        at=(cell.centerx,cell.bottom-17) if pitch>=62 else cell.center
        label(t,caption if pitch>60 else caption[0],at,cell.w-7,centered=True,size=13)
        if (x,y) not in locked:t._ui_target(box.clip(area),PREFIX+f'remove:{x}:{y}')
    for x,y in cells:
        r=rect(x,y)
        for dx,dy in ((1,0),(0,1)):
            if (x+dx,y+dy) in cells:
                opening=pg.Rect(0,0,9 if dx else pitch//4,9 if dy else pitch//4)
                opening.center=(r.right if dx else r.centerx,r.bottom if dy else r.centery)
                pg.draw.rect(t.screen,(81,130,114),opening)
    r=rect(0,1)
    pg.draw.polygon(t.screen,GOLD,[(r.centerx-8,r.top+13),(r.centerx,r.top+3),(r.centerx+8,r.top+13)])
    label(t,'Entry',(r.centerx,r.top+24),r.width,GOLD,centered=True,size=13)
    t.screen.set_clip(old)
    label(t,f'{len(cells)} pier and ship tiles' if port else f'{len(cells)} room{"s" if len(cells)>1 else ""}   /   {9*len(cells)} tiles',
          (board.x+12,board.y+18),board.w-118,MINT,title=True)
    _button(t,(board.right-91,board.y+6,82,26),'Undo',PREFIX+'undo',enabled=bool(extra))
    for index,(action,text) in enumerate((('L','Left'),('R','Right'),('U','Up'),('D','Down'),('fit','Center'))):
        size=(board.w-20)//5
        _button(t,(board.x+10+index*size,board.bottom-34,size-4,27),text,PREFIX+action)
    return cx,cy


def draw_draft(ctx,t,existing,extra,kind,center,status,annex,port=False):
    modules = ports.MODULES if port else MODULES
    bounds,board,side=frame(t,'Port designer' if port else 'Extend your house' if annex else 'House designer')
    offset=draft_board(t,board,existing,extra,center,modules)
    x,y,w,h=side
    label(t,'Add a segment' if port else 'Add a room',(x,y+13),w,GOLD,title=True,size=17)
    step=min(46,(h-155)//5 if port else (h-222)//4)
    for i,key in enumerate(modules):
        module_card(t,t.pg.Rect(x,y+30+i*step,w,step-4),key,kind==key,'kind:'+key,modules)
    y+=len(modules)*step+42
    label(t,'Extension cost' if annex else 'Project cost',(x,y+5),w-93,GOLD,title=True)
    label(t,'Pack / Need',(x+w-86,y+5),90,MINT,size=13)
    inv=ctx.entities.get(ctx.player_id,Inventory)
    cost=ports.cost(ctx.registry,extra) if port else materials(dict(home_id='log_cabin',rooms=extra,annex=annex))
    y+=22
    step=min(35,(side.bottom-43-y)//5)
    for key,need in cost.items():
        have=carried_material(inv,key)
        t._panel_item_icon(key,t.pg.Rect(x,y,step,step))
        name='Thatch' if key=='core:reed_bundle' else ctx.registry.items[key].name
        label(t,name,(x+step+5,y+step//2),w-step-94,size=14)
        label(t,f'{have} / {need}',(x+w-83,y+step//2),82,MINT if have>=need else GOLD)
        y+=step
    _button(t,(x,side.bottom-36,w,35),'Order extension' if annex else 'Preview in world',
            PREFIX+'place',enabled=bool(extra) or not annex,prominent=True)
    footer(t,bounds,board,status or ('Snap segments to the pier. Point Entry at shore or an existing deck.' if port else 'Choose a room and click + to snap it to a wall. Click an added room to remove it.'),
           'Spend carried supplies on placement. Walk onto a skiff to sail.' if port else 'Costs include fittings. Deposit materials after placing.   ·   Arrows pan   ·   Esc back')
    return offset


def house_designer(ctx,t,style_id,site=None,*,initial_module='deck'):
    """Return a tested construction intent. Never place a home on mere preview."""
    nav=NavigationStack(RouteState('build','House styles'))
    nav.push(RouteState('home_design','House designer'))
    existing=[tuple(row) for row in site['rooms']] if site else []
    extra=[]
    port=style_id==ports.STYLE
    kind='living'
    if port:
        kind=initial_module if initial_module in ports.MODULES else 'deck'
    center=None
    status=''
    while True:
        offset=draw_draft(ctx,t,existing,extra,kind,center,status,bool(site),port)
        key=t.read_key()
        if key=='ESC':
            nav.pop()
            return None
        if key=='UI_REDRAW':continue
        action={'LEFT':'L','RIGHT':'R','DOWN':'D','UP':'U'}.get(key,key.removeprefix(PREFIX))
        status=''
        if action in ('L','R','U','D'):
            dx,dy={'L':(-1,0),'R':(1,0),'D':(0,1),'U':(0,-1)}[action]
            center=(offset[0]+dx,offset[1]+dy)
        elif action=='fit':
            center=None
        elif action=='undo' and extra:
            extra.pop()
        elif action.startswith('kind:'):
            kind=action.split(':')[1]
        elif action.startswith(('add:','remove:')):
            op,x,y=action.split(':')
            point=int(x),int(y)
            if op=='add' and point in outline(existing+extra):
                extra.append((*point,kind))
            elif op=='remove':
                trial=[r for r in extra if r[:2]!=point]
                status=ports.layout_error(trial) if port else check_rooms(existing+trial)
                if not status:extra=trial
        elif action=='place':
            if port:
                status=ports.layout_error(extra)
                if status:continue
            if site:
                ctx.sim.execute(ExtendHouseCommand(ctx.player_id,site['uid'],tuple(extra)))
                status=ctx.sim.log[-1].message
                if site.get('extension'):return status
            else:
                t.begin_homestead_placement(style_id)
                t._homestead_placement['rooms']=tuple(extra)
                if port:return 'Choose water next to shore or a pier. R rotates, click builds, Esc cancels.'
                return 'R rotates the house. Click clear ground to place it or Esc to cancel.'

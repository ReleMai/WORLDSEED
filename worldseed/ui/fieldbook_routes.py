"""Fieldbook navigation. The shared menu widget owns selection, paging and commands."""
from . import fieldbook as art
from .field_style import CREAM, GOLD, RULE, SELECT, diamond
from .forester_hud import MUTED, label
from .gpu_hud import _icon

PAGES = {
    'field_actions': ('Action Hub','actions'),
    'field_world': ('World Console','world'),
    'field_pause': ('Options','options'),
    'field_settings': ('Settings','options'),
    'field_slots': ('Quick equipment','gear'),
    'field_bodies': ('Field dressing','actions'),
}
# Describe the commands that already exist in the action and console stacks.
HINTS = {
    'interact':('actions','Gather, talk, look around or open your pack'),
    'survival':('health','Look after hunger, wounds and fatigue'),
    'work':('crafting','Recipes, construction and field dressing'),
    'combat':('aggressive','Weapons, defence and tactics'),
    'world':('map','Travel, markets and learning'),
    'wait':('pause','Let time pass where you stand'),
    'local':('look','Inspect your surroundings, skills and attributes'),
    'society':('world','Economy, people, families and factions'),
    'resume':('normal','Return to the field'),
    'save':('journal','Save this world and keep playing'),
    'settings':('options','Display, sound, hotbar and gameplay'),
    'diagnostics':('look','Review the current session'),
    'console':('world','Places, people and records'),
    'quit':('cancel','Close the game after saving'),
    'menu':('journal','Return to the title screen after saving'),
    'help':('help','Keyboard and mouse controls'),
}


def area(t):
    live = getattr(t,'_live_panels',None)
    available = live.window_area(640,424) if live else t.screen.get_rect()
    r = available.inflate(-32,-24)
    r.size = min(1080,r.w),min(640,r.h)
    r.center = available.center
    return r


def capacity(t, page):
    if page == 'field_slots':
        return 8
    return min(9,max(4,(area(t).h-133)//40))


def _plate(t, rect, page, data, item):
    sim = data.get('sim')
    box = rect.inflate(-8,-8)
    art.frame(t,rect)
    inner = box.inflate(-12,-12)
    if page in ('field_pause','field_settings'):
        if page == 'field_settings':
            _icon(t,'options',t.pg.Rect(inner.centerx-32,inner.top+22,64,64))
            label(t,inner.move(0,-inner.h//6),item.label.split(' · ')[0],20,GOLD,title=True)
            t._panel_text(item.hint or 'Select to view or change this setting.',
                          (inner.x+16,inner.centery-28,inner.w-32,inner.h//2),center=True,max_lines=6)
        else:
            label(t,inner.move(0,-inner.h//3),'Equipment hotbar',19,GOLD,title=True)
            opts=getattr(t,'display_options',{})
            for i,(pref,caption) in enumerate((('hotbar',opts.get('hotbar','Right edge')),
                                               ('hotbar_visible','Visible' if opts.get('hotbar_visible',True) else 'Hidden'))):
                t._button((inner.x+16,inner.centery-63+i*54,inner.w-32,44),
                          caption,'UI_ACTION:'+pref,prominent=not i)
            t._panel_text('Click the layout to switch it. The arrow beside the bar hides or shows your gear.',
                          (inner.x+16,inner.centery+67,inner.w-32,inner.h//2-67),center=True,max_lines=4)
        return
    from .landscapes import Landscape
    if not hasattr(t,'_fieldbook_land'):
        t._fieldbook_land=Landscape(t.pg)
    scene=inner.copy()
    scene.height=max(60,inner.h-110)
    t._fieldbook_land.paint(t.screen.subsurface(scene),(1 if page=='field_world' else 0,0))
    t.pg.draw.rect(t.screen,RULE,scene,1)
    if sim:
        if page == 'field_actions':
            from worldseed.presentation.character_models import model_surface, player_look
            size=min(scene.h-12,scene.w-8,225)
            avatar=t.pg.transform.scale(model_surface(t.pg,player_look(sim.state)),(size,size))
            t.screen.blit(avatar,avatar.get_rect(midbottom=(scene.centerx,scene.bottom-6)))
        label(t,t.pg.Rect(inner.x,scene.bottom+6,inner.w,39),sim.state.player_name,21,CREAM,title=True)
        label(t,t.pg.Rect(inner.x,scene.bottom+44,inner.w,24),sim.clock.label(),16,MUTED)
        pos=sim.player_pos
        label(t,t.pg.Rect(inner.x,scene.bottom+71,inner.w,24),f'{pos.x}, {pos.y}  ·  z{pos.z}',15,GOLD)


def _list(t, page, rows, selected, content, data):
    left=content.copy()
    left.w=content.w*38//100
    _plate(t,left,page,data,rows[selected])
    right=t.pg.Rect(left.right+24,content.y,content.right-left.right-24,content.h)
    pitch=min(96,right.h//max(1,len(rows)))
    offset=(right.h-pitch*len(rows))//2
    for i,row in enumerate(rows):
        r=t.pg.Rect(right.x,right.y+offset+i*pitch,right.w,pitch-2)
        active=i==selected
        if active or r.collidepoint(t._last_mouse):
            t.screen.fill(SELECT if active else (43,62,47),r)
            t.screen.fill(GOLD,(r.x,r.y,3,r.h))
            diamond(t.pg,t.screen,*r.midleft,4,GOLD)
        t.pg.draw.line(t.screen,RULE,r.bottomleft,r.bottomright)
        icon,hint=HINTS.get(row.key,('actions' if page=='field_bodies' else 'options',row.hint))
        d=min(55,r.h)
        _icon(t,icon,t.pg.Rect(r.x+9,r.centery-d//2,d,d))
        line=r.inflate(-14,0)
        line.x+=d+10
        line.w-=d+10
        name=row.label.split('] ',1)[-1]
        if page in ('field_bodies','field_settings') and ' · ' in name:
            name,_,hint=name.partition(' · ')
        if hint and r.h>=40:
            line.h=r.h//2
            label(t,line.move(0,2),name,17,GOLD if active else CREAM,left=True)
            label(t,line.move(0,line.h),hint,14,MUTED,left=True)
        else:
            label(t,line,row.label if page=='field_settings' else name,17,GOLD if active else CREAM,left=True)
        t._ui_target(r,'UI_SELECT:'+str(i))


def _gear(t, rows, selected, box, data):
    """The slot switch and the item grid share the normal bind command."""
    key=data['slot']
    grid=box.copy()
    grid.w=box.w*57//100
    step=grid.w//4
    h=(grid.h-69)//2
    for i,row in enumerate(rows):
        r=t.pg.Rect(grid.x+(i%4)*step,grid.y+i//4*h,step-7,h-8)
        hot=r.collidepoint(t._last_mouse)
        t.screen.fill(SELECT if i==selected else (42,62,46) if hot else (14,30,23),r)
        t.pg.draw.rect(t.screen,GOLD if i==selected else RULE,r,2 if i==selected else 1)
        icon=r.inflate(-12,-12)
        icon.height-=24
        if row.key=='auto':
            _icon(t,'gear',icon)
        else:
            t._draw_item_icon(row.key,icon)
        label(t,t.pg.Rect(r.x,r.bottom-26,r.w,22),row.label.split(' · ')[0],14)
        t._ui_target(r,'UI_SELECT:'+str(i))
    for i in range(8):
        a=grid.x+grid.w*i//8
        b=grid.x+grid.w*(i+1)//8
        t._button((a,grid.bottom-46,b-a-5,42),str(i+1),'UI_ACTION:slot:'+str(i+1),
                  prominent=key==str(i+1))
        if str(i+1) in data['pins']:
            diamond(t.pg,t.screen,(a+b)//2-2,grid.bottom-45,4,GOLD)
    side=t.pg.Rect(grid.right+16,box.y,box.right-grid.right-16,box.h)
    t.screen.fill((32,50,40),side)
    t.pg.draw.rect(t.screen,RULE,side,1)
    current=rows[selected]
    d=min(side.w//2,side.h//3,158)
    center=(side.centerx,side.y+d//2+20)
    if current.key=='auto':
        _icon(t,'gear',t.pg.Rect(center[0]-d//2,center[1]-d//2,d,d))
    else:
        art.badge(t,center,d,current.key)
    y=side.y+d+29
    label(t,t.pg.Rect(side.x+6,y,side.w-12,26),'Slot '+key,18,GOLD,title=True)
    t._panel_text(current.label,(side.x+12,y+29,side.w-24,max(20,side.bottom-y-91)),
                  center=True,max_lines=3)
    t._button((side.x+12,side.bottom-53,side.w-24,39),
              'Use automatic' if current.key=='auto' else 'Pin to slot '+key,'\r',prominent=True)


def draw(t,page,rows,selected,subtitle,start,total,data):
    t._suspend_world_hover_animation()
    t._draw_chrome('WORLDSEED // '+PAGES[page][0])
    rect=area(t)
    t._live_bounds=t._menu_nav_rect=rect
    t._current_presentation=page
    art.frame(t,rect,63)
    name,icon=PAGES[page]
    art.heading(t,t.pg.Rect(rect.x+25,rect.y+13,rect.w-96,45),name,icon)
    art.close(t,(rect.right-40,rect.y+36))
    body=t.pg.Rect(rect.x+28,rect.y+79,rect.w-56,rect.h-141)
    if page=='field_slots':
        _gear(t,rows,selected,body,data)
    else:
        _list(t,page,rows,selected,body,data)
    paged=total>len(rows)
    t._ui_navigation(paging=paged)
    if paged:
        subtitle=f'{start+1}–{start+len(rows)} / {total}'
    if subtitle:
        label(t,t.pg.Rect(rect.x+25,rect.bottom-48,rect.w//2-(180 if paged else 87),35),
              subtitle,14,MUTED,left=True)
    t.pg.display.flip()
    t.clock.tick(120)

"""The player ledger. Selecting an attribute previews the explicit purchase."""
from worldseed.sim.commands import SpendAttributeCommand
from worldseed.systems.progression import summary

from worldseed.systems.skills import score, MAX_RANK
from worldseed.systems.skill_catalog import ATTRIBUTES, SKILLS
from .field_style import CREAM, GOLD, INK, face
from .book_spread import _label, typeset
from .skill_binding import seal, link
from .session import NavigationStack, RouteState

KEYS=tuple(ATTRIBUTES)
COPPER=(159,117,65)
RIM=(107,81,54)
BONE=(239,219,174)
JADE=(150,216,187)
FAINT=(172,192,174)
MALACHITE=(25,61,60)
WELL=(14,40,45)


def details(sim,key):
    level=sim.state.player_attributes.get(key,5)
    effective=score(sim,key)
    name,use=ATTRIBUTES[key]
    progress=sim.state.player_attribute_xp.get(key,0)
    growth=(f'{progress} / {level} rank gains toward {name} {level+1}.' if level<MAX_RANK
            else 'Further growth requires attribute points.' if level<20 else 'Maximum score reached.')
    links=', '.join(item.title for item in SKILLS.values() if item.attribute==key)
    return f'{use}\n{growth}\n\nLINKED SKILLS\n{links}',f'{effective-5:+d} on rolls'


def _list(term,rect,sim,selected,pitch):
    pg,s=term.pg,term.screen
    w=(rect.w-14)//2
    for i,key in enumerate(KEYS):
        col, index = divmod(i,6)
        row=pg.Rect(rect.x+col*(w+14),rect.y+index*pitch,w,pitch-5)
        hover=row.collidepoint(term._last_mouse)
        active=i==selected
        pg.draw.rect(s,MALACHITE if active or hover else WELL,row,border_radius=4)
        pg.draw.rect(s,GOLD if active else COPPER if hover else (44,75,72),row,1,border_radius=4)
        plus=pg.Rect(row.right-36,row.y,36,row.h)
        selector=pg.Rect(row.x,row.y,row.w-36,row.h)
        size=min(20,max(13,pitch//2-2))
        _label(term,ATTRIBUTES[key][0],(row.x+12,row.centery),size,GOLD if active else CREAM,
               selector.w-58,bold=active)
        actual=score(sim,key)
        _label(term,str(actual),(selector.right-22,row.centery),size+1,JADE,39,center=True,bold=True)
        pg.draw.line(s,RIM,(plus.x,row.y+5),(plus.x,row.bottom-5))
        text='+' if sim.state.player_attributes.get(key,5)<20 else 'Max'
        _label(term,text,plus.center,18 if text=='+' else 11,GOLD,plus.w-2,bold=True,center=True)
        term._ui_target(selector,'ATTR:'+str(i))
        term._ui_target(plus,'ATTR:'+str(i))


def _notes(term,sim,route,rect):
    pg,s=term.pg,term.screen
    key=KEYS[route.selected]
    size=14 if rect.w<449 or rect.h<211 else 17
    text,modifier=details(sim,key)
    name=ATTRIBUTES[key][0]
    _label(term,name,(rect.x,rect.y+16),size+7,GOLD,rect.w-116,display=True)
    _label(term,modifier,(rect.right-59,rect.y+16),size,JADE,116,center=True,bold=True)
    pg.draw.line(s,RIM,(rect.x,rect.y+34),(rect.right,rect.y+34))
    leaves=typeset(term,text,rect.w,max(31,rect.h-73),size)
    route.payload['last_page']=len(leaves)-1
    route.scroll=max(0,min(route.scroll,len(leaves)-1))
    for dy,line,heading in leaves[route.scroll]:
        font=face(term,size-1 if heading else size,display=heading,bold=heading)
        s.blit(font.render(line,True,GOLD if heading else CREAM),(rect.x,rect.y+42+dy))
    if len(leaves)>1:
        for step,label in ((-1,'< Back'),(1,'More >')):
            if 0<=route.scroll+step<len(leaves):
                hit=pg.Rect(rect.x if step<0 else rect.right-83,rect.bottom-26,83,26)
                col=GOLD if hit.collidepoint(term._last_mouse) else JADE
                _label(term,label,hit.center,14,col,center=True,bold=True)
                term._ui_target(hit,'PGUP' if step<0 else 'PGDN')
        _label(term,f'{route.scroll+1} / {len(leaves)}',(rect.centerx,rect.bottom-13),13,FAINT,center=True)


def draw(term,sim,route):
    pg,s=term.pg,term.screen
    x,y,w,h,*_=term._floating_feature_shell('attribute_chart','Player','',show_heading=False)
    term._current_presentation='attribute_chart'
    term._static_atlas_view=False
    outer=pg.Rect(x,y,w,h)
    for pad,col in ((0,(42,24,19)),(3,COPPER),(5,INK),(9,RIM),(10,(15,32,35))):
        pg.draw.rect(s,col,outer.inflate(-pad*2,-pad*2),border_radius=max(3,14-pad))
    inside=outer.inflate(-40,-40)
    stats=summary(sim.state)
    name=getattr(sim.state,'player_name','') or 'Wanderer'
    small=inside.h<532 or inside.w<746
    _label(term,f'{name}    ·    Level {stats.level}',(inside.centerx,inside.y+7),
           14 if small else 17,BONE,inside.w-88,center=True,bold=True)
    _label(term,f'Attributes    ·    {stats.attribute_points} points',(inside.centerx,inside.y+(34 if small else 46)),
           21 if small else 30,GOLD,inside.w-64,center=True,display=True)
    seal(term,(outer.right-32,outer.y+31),'ESC')
    table=inside.move(0,58 if small else 85)
    pitch=min(62,max(27,(inside.bottom-table.y-124)//7))
    _list(term,table,sim,route.selected,pitch)
    top=table.y+pitch*6+3
    area=pg.Rect(inside.x,top,inside.w,inside.bottom-top)
    split=area.x+int(area.w*.60)
    _notes(term,sim,route,pg.Rect(area.x,top,split-area.x-13,area.h))
    pg.draw.line(s,RIM,(split,top+7),(split,area.bottom-6))
    key=KEYS[route.selected]
    stat=ATTRIBUTES[key][0]
    base=sim.state.player_attributes.get(key,5)
    w=area.right-split-22
    x=split+14+w//2
    y=area.centery
    _label(term,f'{stat}   ·   Base {base}',(x,y-43),14 if small else 18,JADE,w,bold=True,center=True)
    button=pg.Rect(split+14,y-17,w,38)
    if base < 20 and stats.attribute_points:
        link(term,button,'ATTR_SPEND',f'{base} → {base+1}   ·   Spend 1',main=True,size=14 if small else 17)
        hint='Enter to spend'
    else:
        caption='Attribute limit' if base>=20 else 'No points available'
        _label(term,caption,button.center,14 if small else 17,GOLD,w,center=True,bold=True)
        hint='Select another score' if base>=20 else 'Earn points by leveling up'
    _label(term,hint,(x,y+43),13 if small else 15,FAINT,w,center=True)


def _text(term,sim,nav,route):
    from .widgets import select_menu, view_text
    while True:
        stats=summary(sim.state)
        rows=[(k,f'{name}   {score(sim,k)}') for k,(name,_) in ATTRIBUTES.items()]
        key=select_menu(term,route.title,rows,state=route,subtitle=f'Level {stats.level} · {stats.attribute_points} points')
        if not key:
            return
        child=nav.push(RouteState('attribute',ATTRIBUTES[key][0]))
        try:
            base=sim.state.player_attributes.get(key,5)
            if stats.attribute_points and base<20:
                pick=select_menu(term,child.title,[('notes','Details'),('spend',f'{base} → {base+1} · Spend 1 point')],state=child)
                if not pick:
                    continue
                if pick=='spend':
                    sim.execute(SpendAttributeCommand(sim.player_id,key))
                    continue
            body,roll=details(sim,key)
            view_text(term,roll+'\n\n'+body,title=child.title,state=child)
        finally:
            nav.back()


def show(term,sim,nav=None):
    nav=nav or NavigationStack(RouteState('player','Player'))
    route=nav.push(RouteState('attributes','Attributes'))
    try:
        if not hasattr(term,'_floating_feature_shell'):
            return _text(term,sim,nav,route)
        while True:
            draw(term,sim,route)
            term.pg.display.flip()
            token=term.read_key()
            if token=='ESC':
                return
            if token in ('RESIZE','UI_REDRAW'):
                continue
            if token in ('PGUP','PGDN'):
                route.scroll=max(0,min(route.payload['last_page'],route.scroll+(1 if token=='PGDN' else -1)))
                continue
            if token in ("ENTER","\r","\n","ATTR_SPEND"):
                key=KEYS[route.selected]
                if summary(sim.state).attribute_points and sim.state.player_attributes.get(key,5)<20:
                    sim.execute(SpendAttributeCommand(sim.player_id,key))
                continue
            if token.startswith('ATTR:'):
                route.selected=int(token[5:])
            elif token in ('HOME','END'):
                route.selected=0 if token=='HOME' else len(KEYS)-1
            elif token in ('LEFT','RIGHT','UP','DOWN'):
                delta={'LEFT':-6,'RIGHT':6,'UP':-1,'DOWN':1}[token]
                route.selected=(route.selected+delta)%len(KEYS)
            route.scroll=0
    finally:
        nav.back()
        if hasattr(term,'_current_presentation'):
            term._current_presentation=''

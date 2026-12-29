"""Personal attributes on a brass and enamel chart. Presentation is read-only."""
from math import cos, pi, sin

from worldseed.systems.skills import score, MAX_RANK
from worldseed.systems.skill_catalog import ATTRIBUTES, SKILLS
from .field_style import CREAM, GOLD, INK, diamond, face
from .book_spread import _label, typeset
from .skill_binding import seal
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
            else 'You have reached the training limit.')
    links=', '.join(item.title for item in SKILLS.values() if item.attribute==key)
    return f'{use}\n{growth}\n\nLINKED SKILLS\n{links}',f'{effective-5:+d} on rolls'


def _portrait(term,state,center,size):
    """Use the equipped model, including the player's own hair and skin."""
    from worldseed.presentation.character_models import player_look
    from worldseed.presentation.equipment_plate import dress
    from .body_chart import illustration
    weapon=getattr(state,'player_readied_weapon','')
    key=(size,player_look(state),tuple(state.player_equipment.items()),weapon)
    if getattr(term,'_attribute_portrait_key',None)!=key:
        avatar=illustration(term.pg,state,False)
        dress(term.pg,avatar,state.player_equipment,weapon)
        term._attribute_portrait=term.pg.transform.smoothscale(avatar,(size//2,size))
        term._attribute_portrait_key=key
    art=term._attribute_portrait
    term.screen.blit(art,art.get_rect(center=center))


def _wheel(term,box,sim,selected):
    pg,s=term.pg,term.screen
    x,y=box.center
    radius=max(30,min(box.w,box.h)//2-9)
    small=radius<155
    labels=[]

    def point(i,r):
        a=i*pi/6
        return (x+round(r*sin(a)),y-round(r*cos(a)))

    for r,c,width in ((radius-4,INK,0),(radius-4,COPPER,2),(radius-8,RIM,1),
                      (radius*.84,WELL,0),(radius*.84,COPPER,1)):
        pg.draw.circle(s,c,(x,y),int(r),width)
    for i in range(96):
        pg.draw.line(s,GOLD if i%4==0 else RIM,point(i/8,radius-11),
                     point(i/8,radius-(19 if i%4==0 else 15)))
    for i,key in enumerate(KEYS):
        hue=JADE if i==selected else (67,108,99)
        pg.draw.line(s,hue,(x,y),point(i,.85*radius))
        pg.draw.line(s,(41,73,68),point(i,radius*.76),point((i+5)%12,radius*.76))
        value=max(0,min(10,score(sim,key)))
        labels.append(point(i,radius*(.46+.033*value)))
    pg.draw.polygon(s,(39,88,79),labels)
    pg.draw.lines(s,JADE,True,labels,2)
    for i,pt in enumerate(labels):
        diamond(pg,s,*pt,4 if small else 6,GOLD if i==selected else JADE)
    for r,c,width in ((.46,INK,0),(.455,COPPER,1),(.44,RIM,1),(.425,WELL,0)):
        pg.draw.circle(s,c,(x,y),int(radius*r),width)
    _portrait(term,sim.state,(x,y),int(.88*radius))
    for i,key in enumerate(KEYS):
        pt=point(i,.89*radius)
        size=min(24,max(13,radius//7))
        target=pg.Rect(0,0,2*size+2,2*size+2)
        target.center=pt
        active=i==selected
        hot=target.collidepoint(term._last_mouse)
        pg.draw.circle(s,GOLD if hot or active else RIM,pt,size+2)
        pg.draw.circle(s,(121,65,31) if active else (40,86,74) if hot else INK,pt,size)
        pg.draw.circle(s,COPPER,pt,size-2,1)
        _label(term,ATTRIBUTES[key][0][:3].upper(),pt,10 if size<18 else 13,
               CREAM if active else GOLD,2*size-1,bold=True,center=True)
        term._ui_target(target,'ATTR:'+str(i))


def _list(term,rect,sim,selected,pitch):
    pg,s=term.pg,term.screen
    w=(rect.w-9)//2
    for i,key in enumerate(KEYS):
        x=rect.x+(i%2)*(w+9)
        y=rect.y+(i//2)*pitch
        row=pg.Rect(x,y,w,pitch-4)
        hover=row.collidepoint(term._last_mouse)
        active=i==selected
        pg.draw.rect(s,MALACHITE if active or hover else WELL,row,border_radius=4)
        pg.draw.rect(s,GOLD if active else COPPER if hover else (44,75,72),row,1,border_radius=4)
        offset=12 if w>180 else 7
        ty=row.centery-3
        size=min(17,max(12,pitch//3)) if w>183 else 12
        _label(term,ATTRIBUTES[key][0],(x+offset,ty),size,GOLD if active else CREAM,w-42,bold=active)
        actual=score(sim,key)
        _label(term,str(actual),(row.right-17,ty),size+1,JADE,27,center=True,bold=True)
        for j in range(MAX_RANK):
            slot=(row.w-offset*2)/MAX_RANK
            col=GOLD if active else JADE
            pg.draw.rect(s,col if j<actual else (55,83,78),
                         (x+offset+int(j*slot),row.bottom-7,max(2,int(slot)-2),3))
        term._ui_target(row,'ATTR:'+str(i))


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
    left=pg.Rect(inside.x,inside.y,int(.415*inside.w),inside.h)
    right=pg.Rect(left.right+14,left.y,inside.right-left.right-20,left.h)
    pg.draw.line(s,RIM,(left.right,inside.top+6),(left.right,inside.bottom-6))
    small=inside.h<532 or inside.w<746
    _label(term,'Attributes',(right.x,right.y+19),23 if small else 30,GOLD,right.w-48,display=True)
    seal(term,(outer.right-32,outer.y+31),'ESC')
    name=getattr(sim.state,'player_name','') or 'Wanderer'
    title=left.y+(24 if small else 46)
    _label(term,name,(left.centerx,title),19 if small else 26,BONE,left.w-17,center=True,display=True)
    y=left.centery-(19 if small else 30)
    wheel=pg.Rect(0,0,left.w-8,left.h-(133 if small else 198))
    wheel.center=(left.centerx,y)
    _wheel(term,wheel,sim,route.selected)
    mid=left.centerx
    key=KEYS[route.selected]
    stat=ATTRIBUTES[key][0]
    base=sim.state.player_attributes.get(key,5)
    progress=sim.state.player_attribute_xp.get(key,0)
    bottom=left.bottom-(71 if small else 99)
    _label(term,f'{stat}   {score(sim,key)}',(mid,bottom),17 if small else 24,GOLD,left.w-8,center=True,display=True)
    note=f'Base {base}    ·    Growth {progress} / {base}' if base<MAX_RANK else f'Base {base}   ·   Fully trained'
    _label(term,note,(mid,bottom+28),13 if small else 16,JADE,left.w-16,center=True)
    _label(term,'Arrows to select   ·   Esc to close',(mid,left.bottom-12),12 if small else 14,FAINT,left.w-8,center=True)
    pitch=min(57,max(27,(right.h-65)//10))
    _list(term,right.move(0,48),sim,route.selected,pitch)
    header=6*pitch+55
    _notes(term,sim,route,pg.Rect(right.x,right.y+header,right.w,right.h-header))


def _text(term,sim,nav,route):
    from .widgets import select_menu, view_text
    rows=[(k,f'{name}   {score(sim,k)}') for k,(name,_) in ATTRIBUTES.items()]
    while True:
        key=select_menu(term,route.title,rows,state=route)
        if not key:
            return
        child=nav.push(RouteState('attribute',ATTRIBUTES[key][0]))
        try:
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
            if token.startswith('ATTR:'):
                route.selected=int(token[5:])
            elif token in ('HOME','END'):
                route.selected=0 if token=='HOME' else len(KEYS)-1
            elif token in ('LEFT','RIGHT','UP','DOWN'):
                delta={'LEFT':-1,'RIGHT':1,'UP':-2,'DOWN':2}[token]
                route.selected=(route.selected+delta)%len(KEYS)
            route.scroll=0
    finally:
        nav.back()
        if hasattr(term,'_current_presentation'):
            term._current_presentation=''

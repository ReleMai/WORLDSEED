"""The selected discipline's constellation. All navigation belongs to this route."""
from worldseed.sim.commands import SpendTalentCommand
from worldseed.systems import talents, progression, workshop_perks
from worldseed.systems.talent_routes import shape
from worldseed.systems.skill_catalog import SKILLS
from . import skill_pages, talent_preview
from .book_spread import _label
from .field_style import face
from .session import RouteState

NIGHT = (16,22,37)
LINE = (76,92,125)
SKY = (162,214,255)
WHITE = (239,244,253)
DIM = (161,176,203)
AMBER = (247,201,119)
# Relative to the intersection of all four paths. The forks follow talents.parents.
ARMS = (
    ((-10,-10),(-28,-12),(-16,-29),(-30,-44),(-43,-33)),
    ((10,-10),(14,-31),(28,-16),(34,-36),(38,-59)),
    ((-10,10),(-17,29),(-32,26),(-14,51),(-39,53)),
    ((10,10),(25,17),(12,31),(38,32),(30,55)),
)
def _coordinates(skill):
    for branch in range(4):
        arm=ARMS[shape(skill,branch)]
        for x,y in arm:
            yield (1 if branch%2 else -1)*abs(x), (1 if branch>=2 else -1)*abs(y)

# Use the game's own silhouettes. The product of each recipe takes precedence.
SYMBOLS = {
    'Combat': ('leather_glove','iron_heater_shield','iron_sword','walking_boot',
               'steel_helmet','wood_arrow','bone_hunting_knife','steel_sword'),
    'Study': ('parchment','glazed_lure_bead','book','clear_crystal','polished_crystal_lens'),
    'Social': ('book','bead_necklace','copper_coin','bone_ring','parchment'),
    'Outdoors': ('walking_boot','leather_glove','felling_axe','plantain_leaf','leather_hood'),
    'Hunt & fish': ('wood_arrow','fishing_net','short_bow','antler_skinning_knife','carved_bone_hook'),
    'Medicine': ('bandage','plantain_leaf','splint','clean_dressing_pad','herbal_tonic'),
}
WORKSHOP_ICONS = {
    'jig':'claw_hammer', 'portable':'tool_handles', 'finish':'polished_crystal_lens',
    'grade':'riveted_work_gloves', 'care':'leather_glove', 'link':'book', 'market':'copper_coin',
    'steady':'walking_boot','dry':'leather_hood','heat':'coal','purity':'copper_ingot',
    'batch':'wood_storage_box','rhythm':'claw_hammer','slag':'metal_scraps',
}


def _missing(state, node):
    for uid in node.requires:
        parent = talents.lookup(uid)
        if not talents.owned(state,parent):
            return parent


def _next(state, node):
    rank = talents.power(state,node.skill,node.tag)
    return node.index % talents.STARS + min(rank,talents.RANKS-1)*talents.STARS


def _icon(node, primary):
    if node.index % 5 == 0:
        return workshop_perks.ICONS.get((node.skill,node.tag),primary)
    product=workshop_perks.ICONS.get((node.skill,node.tag))
    if product:
        key=node.tag.split('_',1)[1]
        if key in ('swap','trim'):
            perks=workshop_perks.PATHS[node.skill][node.index%talents.STARS//5][3]
            return next(row[-1] for row in perks if row[0]==key)
        return 'core:'+WORKSHOP_ICONS[key] if key in WORKSHOP_ICONS else product
    if node.skill=="lockpicking":
        return "core:"+("lockpick","crude_lockpick","tempered_lockpick","cell_key","metal_scraps")[node.index%5]
    symbols=SYMBOLS.get(SKILLS[node.skill].group)
    return 'core:'+symbols[(node.index%talents.STARS+node.index%talents.STARS//5)%len(symbols)] if symbols else primary


def _symbol(term, item, point, size, color):
    ref=term._visuals.ref('items',item)
    sprite=term._load_sprite(term._visuals.resolve(ref),size,size)
    if sprite is not None:
        glyph=term.pg.mask.from_surface(sprite).to_surface(setcolor=color,unsetcolor=None)
        term.screen.blit(glyph,glyph.get_rect(center=point))
    else:
        term.pg.draw.circle(term.screen,color,point,size//5)


def _chart(term, state, route, field, nodes, primary):
    pg,s=term.pg,term.screen
    data=route.payload
    r=min(24,max(12,field.w//34),field.h//14)
    extent=max(field.h,field.w*4//5,34*r)
    limit=extent*64//100-field.h//2+r
    data['limit']=limit
    data['step']=max(35,field.h//6)
    pan=max(-limit,min(limit,data.get('pan',0)))
    coords=list(_coordinates(nodes[0].skill))
    selected=route.selected%talents.STARS
    if data.pop('follow',True):
        dy=coords[selected][1]*extent//100
        margin=field.h//2-r-22
        pan=max(dy-margin,min(pan,dy+margin))
    data['pan']=pan
    cx,cy=field.centerx,field.centery-pan
    centers=[(cx+x*field.w//100,cy+y*extent//100) for x,y in coords]
    old=s.get_clip()
    s.set_clip(field)
    # A soft central glow without a looping animation or per-pixel shader.
    for i in range(36,0,-1):
        pg.draw.circle(s,(16+(36-i)//2,22+(36-i)*2//3,37+(36-i)*8//9),
                       (cx,cy),i*field.w//52)
    for i in range(85):
        pt=(field.x+(i*i*23+i*17)%field.w,field.y+(i*101+i*i*5-pan//2)%field.h)
        s.set_at(pt,(55,69,94))
    for i,pt in enumerate(centers):
        for parent in talents.parents(i,nodes[i].skill) or (None,):
            origin=centers[parent] if parent is not None else (cx,cy)
            color=SKY if parent is None or talents.owned(state,nodes[parent]) else LINE
            pg.draw.aaline(s,color,origin,pt)
    hover=None
    for i,pt in enumerate(centers):
        box=pg.Rect(0,0,2*r+4,2*r+4)
        box.center=pt
        if not field.colliderect(box):
            continue
        ready=talents.available(state,nodes[i])
        owned=talents.owned(state,nodes[i])
        hot=box.collidepoint(term._last_mouse)
        if hot:
            hover=i
        edge=AMBER if owned else SKY if ready else LINE
        if selected==i or hot:
            pg.draw.circle(s,(46,70,99),pt,r+6)
            pg.draw.circle(s,WHITE if hot else SKY,pt,r+4,2)
        pg.draw.circle(s,(73,55,35) if owned else (46,67,98) if ready else NIGHT,pt,r)
        pg.draw.circle(s,edge,pt,r,1)
        _symbol(term,_icon(nodes[i],primary),pt,r+3,AMBER if owned else WHITE if ready else DIM)
        hit=box.clip(field)
        if hit.h>=r:
            term._ui_target(hit,f'BOOK:node:{i}')
    focus=selected if hover is None else hover
    x,y=centers[focus]
    if field.top<=y<field.bottom:
        label=nodes[focus].title
        size=12 if r<17 else 14
        width=min(field.w-8,face(term,size).size(label)[0]+10)
        tip=pg.Rect(0,0,width,size+5)
        tip.midtop=(x,y+r+7)
        if tip.bottom>field.bottom:
            tip.bottom=y-r-6
        tip.clamp_ip(field)
        pg.draw.rect(s,NIGHT,tip,border_radius=3)
        _label(term,label,tip.center,size,SKY,tip.w-4,center=True)
    rail=pg.Rect(field.right-3,field.y,2,field.h)
    pg.draw.rect(s,(32,45,65),rail)
    thumb=rail.h*rail.h//(rail.h+limit*2)
    pg.draw.rect(s,LINE,(rail.x,rail.y+(rail.h-thumb)*(pan+limit)//(2*limit),2,thumb))
    s.set_clip(old)


def _wrap(term, text, width, size, bold=False):
    font=face(term,size,bold=bold)
    line=''
    for word in text.split():
        if line and font.size(line+' '+word)[0]>width:
            yield line
            line=''
        line=(line+' '+word).strip()
    if line:
        yield line


def _detail(term, state, box, node, points, primary):
    pg,s=term.pg,term.screen
    pg.draw.rect(s,NIGHT,box)
    pg.draw.rect(s,LINE,box,1)
    small=box.h<450 or box.w<275
    area=box.inflate(-24 if small else -40,-24 if small else -40)
    size=13 if small else 17
    rank=talents.power(state,node.skill,node.tag)
    learned=talents.owned(state,node)
    parent=_missing(state,node)
    status='Learned' if learned else 'Locked' if parent else 'Available'
    side=32 if small else 56
    icon=pg.Rect(area.x,area.y,side,side)
    term._draw_item_icon(workshop_perks.ICONS.get((node.skill,node.tag),primary),icon)
    _label(term,status.upper(),(icon.right+9,icon.centery),size-1,AMBER if learned else SKY,
           area.w-side-9,bold=True)
    y=icon.bottom+size
    for line in _wrap(term,node.branch.upper(),area.w,size-1,True):
        _label(term,line,(area.x,y),size-1,DIM,area.w,bold=True)
        y+=size+5
    button=pg.Rect(area.x,area.bottom-size-22,area.w,size+22)
    # The two rows show the current ability's full rank track. Rank one is
    # also on the chart, so all twelve upgrades are reachable without paging.
    cell=min(31,area.w//6,box.h//16)
    top=button.y-2*cell-10
    for k in range(talents.RANKS):
        target=node.index%talents.STARS+k*talents.STARS
        rect=pg.Rect(area.centerx-3*cell+(k%6)*cell,top+k//6*cell,cell,cell)
        if target==node.index or rect.collidepoint(term._last_mouse):
            pg.draw.circle(s,SKY,rect.center,cell//2-1,1)
        pg.draw.circle(s,AMBER if k<rank else SKY if k==rank else LINE,rect.center,max(3,cell//6))
        term._ui_target(rect,f'BOOK:rank:{target}')
    rank_title=f'Rank {node.rank} / {talents.RANKS}' if learned else f'Rank {rank}  ›  {node.rank} / {talents.RANKS}'
    _label(term,rank_title,(area.centerx,top-size),size-1,DIM,area.w,center=True)
    title=size+3
    lines=list(_wrap(term,node.title,area.w,title,True))
    for line in lines:
        _label(term,line,(area.x,y),title,WHITE,area.w,bold=True)
        y+=title+3
    y+=5
    effect=talent_preview.effect(state,node)
    while size>11 and len(list(_wrap(term,effect,area.w,size)))*(size+3)>top-2*size-y:
        size-=1
    for line in _wrap(term,effect,area.w,size):
        _label(term,line,(area.x,y),size,WHITE,area.w)
        y+=size+3
    hot=button.collidepoint(term._last_mouse)
    if parent:
        token='BOOK:requires'
        text='Requires '+(f'rank {parent.rank}' if parent.tag==node.tag else parent.title)
    elif not learned and points:
        token='BOOK:learn'
        text='Learn · 1 point' if node.rank==1 else 'Upgrade · 1 point'
    else:
        token=None
        text='Mastered' if rank==talents.RANKS else 'Learned' if learned else 'No points available'
    if parent and face(term,size,bold=True).size(text)[0]>button.w-8:
        text='View prerequisite  ›'
    if token:
        pg.draw.rect(s,WHITE if hot else SKY if not parent else LINE,button,border_radius=3)
        term._ui_target(button,token)
    _label(term,text,button.center,size,WHITE if token is None or parent and not hot else NIGHT,
           button.w-8,bold=True,center=True)


def draw(term, sim, route, cover):
    pg,s=term.pg,term.screen
    key=route.payload['skill']
    rows=talents.tree(key)
    group=next(g for g in skill_pages.GROUPS if key in skill_pages.GROUPS[g])
    primary=skill_pages.illustration(sim,key,group)
    points=progression.summary(sim.state).talent_points
    size=13 if cover.w<780 else 17
    pg.draw.rect(s,NIGHT,cover)
    pg.draw.rect(s,LINE,cover,1)
    head=pg.Rect(cover.x+1,cover.y+1,cover.w-2,cover.h//10)
    pg.draw.line(s,LINE,head.bottomleft,head.bottomright)
    back=pg.Rect(head.x+5,head.y,88,head.h)
    _label(term,'‹  Skills',back.center,size,SKY,back.w,center=True)
    term._ui_target(back,'BOOK:chapter')
    _label(term,SKILLS[key].title,head.center,size+8,WHITE,head.w-234,display=True,center=True)
    _label(term,f'{points} point' if points==1 else f'{points} points',(head.right-68,head.centery),size,SKY,122,center=True)
    gap=10 if cover.w<780 else 22
    width=max(min(232,cover.w*2//5),cover.w*31//100)
    panel=pg.Rect(cover.right-width-gap,head.bottom+gap,width,cover.bottom-head.bottom-2*gap)
    field=pg.Rect(cover.left+1,head.bottom+1,panel.left-cover.left-gap-1,cover.bottom-head.bottom-2)
    _chart(term,sim.state,route,field,rows,primary)
    _detail(term,sim.state,panel,rows[route.selected],points,primary)
    return rows


def handle(sim, nav, route, key, rows):
    old=route.selected
    if key in ('ESC','BOOK:chapter'):
        nav.back()
    elif key.startswith(('BOOK:node:','BOOK:rank:')):
        pick=key.split(':')[-1]
        if pick.isdecimal() and len(pick)<=3 and int(pick)<len(rows):
            i=int(pick)
            route.selected=_next(sim.state,rows[i]) if key.startswith('BOOK:node:') else i
    elif key in ('PGUP','PGDN'):
        d=route.payload
        d['pan']=max(-d['limit'],min(d['limit'],d['pan']+(-1 if key=='PGUP' else 1)*d['step']))
        d['follow']=False
    elif key in ('UP','DOWN','LEFT','RIGHT'):
        offset={'UP':-5,'DOWN':5,'LEFT':-1,'RIGHT':1}[key]
        route.selected=_next(sim.state,rows[(old+offset)%talents.STARS])
    elif key in ('[',']'):
        step=talents.STARS*(-1 if key=='[' else 1)
        if 0<=old+step<len(rows):
            route.selected+=step
    elif key in ('HOME','END'):
        route.selected=0 if key=='HOME' else len(rows)-1
    elif key in ('BOOK:requires','BOOK:learn','ENTER','\n','\r'):
        node=rows[old]
        parent=_missing(sim.state,node)
        if parent:
            route.selected=parent.index
        elif key!='BOOK:requires' and talents.available(sim.state,node) and progression.summary(sim.state).talent_points:
            sim.execute(SpendTalentCommand(sim.player_id,node.id))
            route.selected=_next(sim.state,node)
    if old!=route.selected:
        route.payload['follow']=True


def text_tree(term, sim, nav, key):
    from .widgets import select_menu
    route=nav.push(RouteState('talent-tree',SKILLS[key].title))
    try:
        tree=talents.tree(key)
        while True:
            points=progression.summary(sim.state).talent_points
            rows=[]
            for star in tree[:talents.STARS]:
                rank=talents.power(sim.state,key,star.tag)
                node=tree[_next(sim.state,star)]
                label=f'{star.branch} / {star.title}  {rank}/{talents.RANKS}'
                rows.append((node.id,label+(' · locked' if _missing(sim.state,node) else '')))
            uid=select_menu(term,route.title,rows,subtitle=f'{points} talent points',state=route)
            if not uid:
                return
            node=talents.lookup(uid)
            detail=nav.push(RouteState('talent',node.title))
            try:
                options=[('back','Back')]
                parent=_missing(sim.state,node)
                subtitle=talent_preview.effect(sim.state,node)
                if parent:
                    subtitle=f'Requires {parent.title}. '+subtitle
                elif talents.available(sim.state,node) and points:
                    options.insert(0,('learn','Learn for 1 talent point'))
                if select_menu(term,node.title,options,subtitle=subtitle,state=detail)=='learn':
                    sim.execute(SpendTalentCommand(sim.player_id,uid))
            finally:
                nav.back()
    finally:
        nav.back()

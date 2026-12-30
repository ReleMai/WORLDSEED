"""Responsive illustrated plans. Costs are read from the live carried inventory."""
from .build_catalog import DIRECTIONS, PREFIX, quote, ready
from .field_style import face, CREAM, GOLD, RULE, diamond, tile
from .homestead_art import topdown_cabin_asset_path, cabin_asset_path
from .town_windows import label

MINT=(153,221,187)
MUTED=(174,196,186)
RUST=(244,161,120)
PAPER=(25,39,30)


def image_path(t,plan):
    if plan.group=='Homes':
        return topdown_cabin_asset_path(plan.key,0) or cabin_asset_path(plan.key)
    ref=t._visuals.ref('terrain','core:tilled_soil') if plan.key=='till' else t._visuals.ref('structures',plan.key)
    return t._visuals.resolve(ref)


def _icon(t,plan,rect):
    pg=t.pg
    path=image_path(t,plan)
    # Crop transparent export margins once. Resizing a window cannot grow this cache forever.
    cache=t.__dict__.setdefault('_build_icons',{})
    key=(plan.key,path,rect.size)
    if key not in cache:
        if len(cache)>=128:
            cache.clear()
        from worldseed.presentation.fixture_art import fixture_kind, workshop_plate
        from worldseed.presentation.furniture_art import furniture_plate
        kind=fixture_kind(plan.key)
        art=furniture_plate(pg,kind) or workshop_plate(pg,kind)
        if art is None and path and path.is_file():
            art=pg.image.load(str(path)).convert_alpha()
        if art is not None:
            art=art.subsurface(art.get_bounding_rect(min_alpha=9))
            if art.get_width() and art.get_height():
                scale=min(rect.w/art.get_width(),rect.h/art.get_height())
                size=max(1,round(art.get_width()*scale)),max(1,round(art.get_height()*scale))
                cache[key]=pg.transform.smoothscale(art,size) if scale<1 else pg.transform.scale(art,size)
    if key in cache:
        art=cache[key]
        t.screen.blit(art,art.get_rect(center=rect.center))
    else:
        diamond(pg,t.screen,*rect.center,6,GOLD)
    if plan.key=='till':
        t._panel_item_icon('core:crude_hoe',rect)


def _card(t,plan,rect,selected,available,index):
    pg=t.pg
    hot=rect.collidepoint(t._last_mouse)
    from .leatherwork import pocket
    pocket(t,rect,selected,hover=hot,raised=True)
    title=plan.title.removeprefix('Placed ')
    if plan.group=='Homes':
        title=title.split(' — ')[-1]+' cabin'
    font=face(t,14,bold=selected)
    lines=t._wrap_pixel_text(title,font,rect.w-10)
    footer=38 if rect.h>=88 and len(lines)>1 else 26
    y=rect.bottom-footer
    inset=pg.Rect(rect.x+3,rect.y+3,rect.w-6,y-rect.y-3)
    pg.draw.rect(t.screen,(80,72,40) if selected else (46,62,44) if hot else PAPER,inset)
    for u in range(inset.left+15,inset.right-6,16):
        for v in range(inset.top+12,inset.bottom-6,16):
            pg.draw.line(t.screen,(72,83,56),(u-1,v),(u+1,v))
    _icon(t,plan,inset.inflate(-13,-8))
    if available and plan.group not in ('Port','Homes'):
        pg.draw.circle(t.screen,(28,76,60),(rect.x+12,rect.y+13),8)
        pg.draw.lines(t.screen,MINT,False,[(rect.x+8,rect.y+13),(rect.x+11,rect.y+16),(rect.x+16,rect.y+10)],2)
    pg.draw.line(t.screen,GOLD if selected else RULE,(rect.left+9,y),(rect.right-9,y))
    if len(lines)>1 and footer>30:
        label(t,lines[0],pg.Rect(rect.x+5,y+2,rect.w-10,17),GOLD if selected else CREAM,size=14,center=True,bold=selected)
        label(t,' '.join(lines[1:]),pg.Rect(rect.x+5,y+18,rect.w-10,17),GOLD if selected else CREAM,size=14,center=True,bold=selected)
    else:
        label(t,title,pg.Rect(rect.x+5,y,rect.w-10,footer),GOLD if selected else CREAM,size=14,center=True,bold=selected)
    t._ui_target(rect,PREFIX+'pick:'+str(index))


def _tabs(t,box,sections,tab):
    pg=t.pg
    # Give long captions their share before splitting any extra space equally.
    widths=[face(t,13,bold=True).size(name)[0]+18 for name in sections]
    extra=box.w-sum(widths)
    x=box.x
    for name,minimum in zip(sections,widths):
        width=minimum+extra//len(sections)
        r=pg.Rect(x,box.y,width-4,box.h)
        x+=width
        active=name==tab
        tile(t,r,active,hover=r.collidepoint(t._last_mouse),raised=True)
        if active:
            pg.draw.line(t.screen,GOLD,(r.x+4,r.bottom-1),(r.right-4,r.bottom-1),2)
        caption=name+'  '+str(len(sections[name])) if r.w>115 else name
        label(t,caption,r.inflate(-8,0),GOLD if active else CREAM,size=13 if r.w<95 else 15,center=True,bold=active)
        t._ui_target(r,'UI_ACTION:cabin_other' if name=='Structures' else PREFIX+'tab:'+name)


def _direction(t,box,plan,selection):
    pg=t.pg
    label(t,plan.title,pg.Rect(box.x,box.y,box.w,31),GOLD,display=True,size=17,center=True)
    label(t,'Choose an adjacent tile',pg.Rect(box.x,box.y+34,box.w,24),MUTED,center=True)
    size=min(67,box.w//3-2,(box.h-116)//3-2)
    x=box.centerx
    y=box.centery+6
    for index,(name,(dx,dy)) in enumerate(DIRECTIONS.items()):
        button=pg.Rect(0,0,size,size)
        button.center=(x+dx*(size+3),y+dy*(size+3))
        t._button(button,name,PREFIX+'site:'+name,prominent=index==selection)
    middle=pg.Rect(0,0,size-6,size-6)
    middle.center=(x,y)
    _icon(t,plan,middle)
    t._button((box.x,box.bottom-34,box.w,34),'Cancel','ESC')


def _details(t,ctx,route,box,plan):
    pg=t.pg
    is_home=plan.group=='Homes'
    is_port=plan.group=='Port'
    can=ready(ctx,plan)
    materials=quote(ctx,plan)
    spec=ctx.registry.structures.get(plan.key)
    if is_home:
        action,when='Design this home','Main hall   ·   Pay in stages'
    elif is_port:
        action,when='Design with this part','Port   ·   Add to a pier'
    elif plan.key=='till':
        action,when='Till underfoot' if can else 'Tilling tool needed','Soil   ·   Underfoot'
    else:
        action='Choose build site' if can else 'Missing materials'
        when=f'{plan.group}   ·   {ctx.sim.construction_minutes(spec)} min'
    x,y,w,h=box
    label(t,when,pg.Rect(x,y,w,21),MINT,size=14,bold=True)
    title=plan.title.split(' — ')[-1]+' cabin' if is_home else plan.title.removeprefix('Placed ')
    size=20
    while size>13 and face(t,size,display=True).size(title)[0]>w:
        size-=1
    label(t,title,pg.Rect(x,y+25,w,31),GOLD,display=True,size=size)
    y+=62
    pg.draw.line(t.screen,RULE,(x,y),(box.right,y))
    y+=6
    lines=[]
    if materials:
        lines.append(('heading','IN PACK  /  NEEDED'))
        lines.extend(('material',m) for m in materials)
    if spec:
        effects=[f'{attribute.title().replace("_"," ")}  {value:+d}'
                 for attribute in ('comfort','work_bonus','warmth','shelter','support_strength')
                 if (value:=getattr(spec,attribute))]
        if spec.capacity_volume_ml:
            effects.append(f'Capacity  {spec.capacity_volume_ml/1000:g} L')
        if effects:
            lines.append(('text','    ·    '.join(effects)))
        if spec.uses:
            lines.append(('text','    ·    '.join(u.replace('_',' ').capitalize() for u in spec.uses)))
    if plan.description:
        lines.append(('text',plan.description))
    rows=[]
    for kind,text in lines:
        if kind=='text':
            rows.extend((kind,line) for line in t._wrap_pixel_text(text,face(t,15),w))
        else:
            rows.append((kind,text))
    # Leave a full-sized action even on the smallest supported window.
    pitch=27 if h>410 else 23
    capacity=max(1,(box.bottom-43-y)//pitch)
    if len(rows)>capacity:
        capacity=max(1,(box.bottom-79-y)//pitch)
    last=max(0,(len(rows)-1)//capacity)
    route.payload['detail_max']=last
    route.scroll=min(route.scroll,last)
    for i,(kind,value) in enumerate(rows[route.scroll*capacity:(route.scroll+1)*capacity]):
        row=pg.Rect(x,y+i*pitch,w,pitch)
        if kind=='material':
            iid,name,have,need=value
            t._panel_item_icon(iid,pg.Rect(row.x-2,row.y-2,pitch+4,pitch+4))
            label(t,name,pg.Rect(x+pitch+6,row.top,w-pitch-77,pitch),size=14)
            label(t,f'{have} / {need}',pg.Rect(row.right-67,row.y,67,pitch),MINT if have>=need else RUST,size=14,center=True,bold=True)
        elif kind=='heading':
            label(t,value,row,GOLD,size=13,bold=True)
        else:
            label(t,value,row,MUTED,size=15)
    if last:
        yy=box.bottom-72
        t._button((x,yy,35,26),'‹',PREFIX+'detail_prev',enabled=route.scroll>0)
        label(t,f'{route.scroll+1} / {last+1}',pg.Rect(x+44,yy,w-88,26),MUTED,center=True)
        t._button((box.right-35,yy,35,26),'›',PREFIX+'detail_next',enabled=route.scroll<last)
    t._button((x,box.bottom-36,w,36),action,PREFIX+'place',enabled=can,prominent=True)


def draw_catalogue(ctx,t,route,sections,style,placing):
    pg=t.pg
    t._current_presentation='build_catalog'
    x,y,w,h,cx,cy,cw=t._floating_feature_shell('build_catalog','Build','Exterior construction',show_heading=False)
    tab=route.title
    rows=sections[tab]
    controls=len(t._pointer_targets)
    _tabs(t,pg.Rect(cx,cy,cw+4,35),sections,tab)
    ty=cy+45
    bottom=y+h-74
    rail=max(225,min(340,cw//3))
    side=pg.Rect(cx+cw-rail,ty,rail,bottom-ty)
    grid=pg.Rect(cx,ty,cw-rail-12,side.h-42)
    compact=tab=='All'
    cols=max(2,grid.w//(155 if compact else 183))
    lines=max(1,grid.h//(130 if compact else 155))
    if not compact and len(rows)>cols*lines and len(rows)<=cols*(lines+1) and grid.h//(lines+1)>100:
        lines+=1
    count=cols*lines
    route.payload.update(columns=cols,capacity=count)
    start=route.selected//count*count
    for i,plan in enumerate(rows[start:start+count]):
        col=i%cols
        row=i//cols
        step=min(198,(grid.w+6)//cols)
        pitch=min(168,(grid.h+6)//lines)
        rect=pg.Rect(grid.x+step*col,grid.y+pitch*row,step-6,pitch-6)
        _card(t,plan,rect,start+i==route.selected,ready(ctx,plan),start+i)
    fy=grid.bottom+9
    t._button((grid.x,fy,41,31),'‹',PREFIX+'prev',enabled=start>0 and not placing)
    t._button((grid.right-41,fy,41,31),'›',PREFIX+'next',enabled=start+count<len(rows) and not placing)
    text=f'{start+1}–{min(len(rows),start+count)}  /  {len(rows)}'
    if grid.w>450:
        text+='      ·      Check marks show ready plans'
    label(t,text,pg.Rect(grid.x+45,fy,grid.w-90,31),MUTED,size=14,center=True)
    tile(t,side)
    if placing:
        del t._pointer_targets[controls:]
        _direction(t,side.inflate(-21,-21),rows[route.selected],route.payload.get('direction',0))
    else:
        _details(t,ctx,route,side.inflate(-21,-21),rows[route.selected])
    pg.draw.line(t.screen,RULE,(cx,bottom+9),(cx+cw,bottom+9))
    fy=bottom+19
    wbutton=min(175,cw//5)
    style_area=cw-2*(wbutton+8)
    t._button((cx,fy,34,33),'‹','UI_ACTION:cabin_prev',enabled=not placing)
    t._button((cx+style_area-34,fy,34,33),'›','UI_ACTION:cabin_next',enabled=not placing)
    _icon(t,style,pg.Rect(cx+41,fy-2,44,37))
    name=f"{style.index+1}   ·   {style.title.split(' — ')[-1]} cabin"
    label(t,name,pg.Rect(cx+91,fy,style_area-133,33),CREAM,size=15)
    t._button((cx+cw-2*wbutton-8,fy,wbutton,33),'Design home','UI_ACTION:cabin_design',enabled=not placing)
    t._button((cx+cw-wbutton,fy,wbutton,33),'Design port','UI_ACTION:port_design',enabled=not placing)
    pg.display.flip()

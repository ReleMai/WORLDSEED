"""World map composition and local interaction. Draws only detached survey data."""
from __future__ import annotations

from math import atan2, degrees, hypot

from worldseed.world.atlas import read_atlas
from worldseed.world.atlas_survey import read_survey

from .atlas_map import ZOOM_STEPS, pointer_cell, view_height
from .atlas_relief import RELIEF_RAMP, UNKNOWN, WEATHER_COLORS, render_landscape
from .atlas_trades import sign
from .atlas_symbols import ChartUI, DARK, DIM, EDGE, GOLD, INK, LIFT, MUTED, PANEL, REPORT_SYMBOLS, TEAL, OUTLINE
from . import atlas_borders, atlas_travel, atlas_contacts


def _bearing(dx,dy):
    if not dx and not dy:
        return ''
    octant = round(degrees(atan2(dx,-dy))/45) % 8
    return ('N','NE','E','SE','S','SW','W','NW')[octant]


def _distance(p, point):
    x,y = point[0]-p.x,point[1]-p.y
    distance = round(hypot(x,y))
    unit = 'cell' if distance==1 else 'cells'
    return f'{distance:,} {unit} {_bearing(x,y)}' if distance else 'Here'


def _position(view,rect,x,y):
    return (rect.x+int((x-view.left+.5)*rect.width/view.span),
            rect.y+int((y-view.top+.5)*rect.height/view.height))


def _toolbar(ui,sim,state,bar):
    ui.box(bar,PANEL,radius=0)
    y = bar.centery
    options = [('terrain','Terrain',state.style=='terrain'),
               ('topo','Topo',state.style=='topo'),('weather','Weather',state.weather),
               ('places','Places',state.places),('detailed','Detailed',state.detailed),
               ('influence','Influence',state.influence)]
    x = bar.x+8
    button_h = min(40,bar.height-16)
    text_widths = [ui.font(15,True).size(label)[0] for _,label,_ in options]
    icons = sum(text_widths)+54*len(options)+25 <= bar.w
    limit = (bar.w-25)//len(options)-5
    for (kind,label,active),text_width in zip(options,text_widths):
        icon = kind if icons and kind!='detailed' else ''
        width = text_width + (49 if icon else 18)
        if not icons and sum(text_widths)+23*len(options)+25 > bar.w:
            width = limit
        rect = ui.pg.Rect(x,y-button_h//2,width,button_h)
        ui.button(rect,'ATLAS:'+kind,label,icon,active)
        x = rect.right + (14 if kind=='topo' else 5)
    clock = getattr(sim,'clock',None)
    if callable(getattr(clock,'label',None)) and bar.right-x>190:
        ui.label(clock.label(),(bar.right-15,y),15,MUTED,anchor='midright',width=bar.right-x-20)


def _grid(ui,state,rect):
    if state.influence or state.span>=atlas_travel.HEX_ZOOM:
        atlas_travel.survey_grid(ui,state,rect)
        return
    pg = ui.pg
    view = state.snapshot
    step = 1
    while step*rect.width/view.span < 88:
        step *= 2
    # Faint measured grid, drawn once per pan. Unknown land remains blank.
    layer = pg.Surface(rect.size,pg.SRCALPHA)
    for x in range(-(-view.left//step)*step,view.left+view.span,step):
        px = round((x-view.left)*rect.width/view.span)
        pg.draw.line(layer,(172,202,197,22),(px,0),(px,rect.height))
        for y in range(-(-view.top//step)*step,view.top+view.height,step):
            py = round((y-view.top)*rect.height/view.height)
            pg.draw.line(layer,(216,239,231,78),(px-3,py),(px+3,py))
            pg.draw.line(layer,(216,239,231,78),(px,py-3),(px,py+3))
    for y in range(-(-view.top//step)*step,view.top+view.height,step):
        py = round((y-view.top)*rect.height/view.height)
        pg.draw.line(layer,(172,202,197,22),(0,py),(rect.width,py))
    state.raster.blit(layer,(0,0))


def _compass(ui,rect):
    pg,s = ui.pg,ui.screen
    x,y = rect.left+42,rect.top+48
    pg.draw.circle(s,DARK,(x,y),31)
    pg.draw.circle(s,OUTLINE,(x,y),30,1)
    pg.draw.circle(s,EDGE,(x,y),26,1)
    for dx,dy in ((-1,-1),(-1,1),(1,-1),(1,1)):
        tip = (x+dx*14,y+dy*14)
        pg.draw.polygon(s,EDGE,[(x,y),(x+dx*8,y+dy*3),tip,(x+dx*3,y+dy*8)])
    for dx,dy in ((-1,0),(1,0),(0,-1),(0,1)):
        tip = (x+dx*24,y+dy*24)
        left = (x+dx*5+dy*5,y+dy*5-dx*5)
        right = (x+dx*5-dy*5,y+dy*5+dx*5)
        pg.draw.polygon(s,OUTLINE if dy==-1 else PANEL,[(x,y),left,tip])
        pg.draw.polygon(s,GOLD if dy==-1 else EDGE,[(x,y),right,tip])
    pg.draw.circle(s,DARK,(x,y),6)
    pg.draw.circle(s,OUTLINE,(x,y),5,1)
    pg.draw.circle(s,TEAL,(x,y),3)
    ui.label('N',(x,rect.y+10),14,PANEL,True,'center')


def _legend(ui,state,rect,registry):
    view = state.snapshot
    scale = rect.width/view.span
    dist = max((i for i in (1,2,5,10,20,50,100,200,500) if i*scale<=108),default=1)
    x,y = rect.left+16,rect.bottom-41
    count = round(dist*scale)
    ui.box((x,y,count+24,32),PANEL,EDGE)
    ui.pg.draw.lines(ui.screen,MUTED,False,[(x+12,y+20),(x+12,y+25),
                                           (x+12+count,y+25),(x+12+count,y+20)])
    ui.label('1 cell' if dist==1 else f'{dist} cells',(x+12+count//2,y+11),13,INK,True,'center')
    if state.influence:
        atlas_borders.legend(ui,state,rect)
        return
    if state.weather:
        _weather_key(ui,rect)
        return
    if state.style=='topo':
        if not state.relief:
            entries = [(DIM,'No elevation survey')]
        else:
            lo,hi,interval=state.relief
            entries = [(RELIEF_RAMP[0],f'{lo:+,}'),(RELIEF_RAMP[-1],f'{hi:+,}'),
                       (GOLD,f'{interval:,} unit contours')]
    else:
        entries = []
        for tid in state.survey.common_terrain:
            definition = registry.terrains.get(tid)
            entries.append((ui.art.color(tid,registry), definition.name if definition else tid))
    font = ui.font(14)
    width = sum(font.size(label)[0]+30 for _,label in entries)+8
    while entries and width>rect.width-109:
        width -= font.size(entries.pop()[1])[0]+30
    if not entries:
        return
    box = ui.box((rect.right-width-14,rect.top+15,width,33),PANEL,EDGE)
    x = box.x+11
    for color,label in entries:
        ui.box((x,box.centery-5,10,10),color,None,2)
        x = ui.label(label,(x+16,box.centery),14).right+14


def _weather_key(ui,rect):
    kinds = ('clear','cloudy','rain','storm','fog','snow')
    size = 23 if ui.small else 30
    widths = [ui.font(14).size(kind.title())[0]+size+20 for kind in kinds]
    room = rect.width-100
    text = sum(widths)+8 <= room
    if not text:
        widths = [min(size+10,(room-8)//len(kinds))]*len(kinds)
        size = min(size,widths[0]-3)
    if size<15:
        return
    width = sum(widths)+8
    box = ui.box((rect.right-width-14,rect.top+15,width,size+13),DARK,EDGE)
    for i,(kind,w) in enumerate(zip(kinds,widths)):
        x = box.left+4+sum(widths[:i])
        ui.icon(kind,(x+6+size//2 if text else x+w//2,box.centery),size)
        if text:
            ui.label(kind.title(),(x+size+11,box.centery),14,PANEL)


def _weather_symbols(ui,state,rect,player):
    """Thin the weather lattice to one readable symbol per screen area."""
    view = state.snapshot
    occupied = []
    if view.contains(player.x,player.y):
        occupied.append((_position(view,rect,player.x,player.y),None))
    for marker in view.markers[:96]:
        occupied.append((_position(view,rect,marker.x,marker.y),None))
    if state.pin:
        occupied.append((_position(view,rect,*state.pin),None))
    # Prioritize precipitation. Similar nearby conditions share one label.
    points = sorted(state.survey.observations.values(),
                    key=lambda row:(-row[2].get('storm_intensity',0),-row[2].get('rain',0),
                                    -row[2].get('fog',0),row[0],row[1]))
    from .temperature import display_temperature
    # If an explored trail is too narrow for a label, tether one beside it
    # instead of covering the player or dropping every weather observation.
    visible = rect.inflate(-116,-166)
    if visible.width<=0 or visible.height<=0:
        return
    for x,y,sample in points:
        kind = sample.get('kind','clear')
        a,b = _position(view,rect,x,y)
        if not visible.collidepoint(a,b):
            continue
        near = [entry for entry in occupied if entry[1]]
        if any(hypot(a-u,b-v)<(max(275,rect.width*.4) if other==kind else 160)
               for (u,v),other in near):
            continue
        offsets = [(0,0)] if near else [(0,0),(0,-93),(105,0),(-105,0),(0,93)]
        for dx,dy in offsets:
            px,py = a+dx,b+dy
            if not visible.collidepoint(px,py):
                continue
            if px>rect.right-110 and py>rect.bottom-170:
                continue
            if all(hypot(px-u,py-v)>82 for (u,v),_ in occupied):
                break
        else:
            continue
        if dx or dy:
            ui.pg.draw.line(ui.screen,EDGE,(a,b),(px,py),2)
        occupied.append(((px,py),kind))
        temp = sample.get('temp_c')
        label = display_temperature(temp) if temp is not None else kind.title()
        size = 28 if ui.small else 35
        width = 23+size+ui.font(15,True).size(label)[0]
        ui.box((px-width//2,py-size//2-4,width,size+8),DARK,OUTLINE,10)
        ui.icon(kind,(px-width//2+8+size//2,py),size,WEATHER_COLORS.get(kind,PANEL))
        ui.label(label,(px-width//2+size+13,py),15,PANEL,True)


def _search_areas(ui,view,rect):
    """Ring the reported radius, even across blank survey paper. No live actor lookup."""
    if not view.search_areas:
        return
    pg = ui.pg
    layer = pg.Surface(rect.size,pg.SRCALPHA)
    for x,y,radius in view.search_areas:
        rx = max(6,round(radius*rect.width/view.span))
        ry = max(6,round(radius*rect.height/view.height))
        bounds = pg.Rect(0,0,2*rx,2*ry)
        bounds.center = _position(view,layer.get_rect(),x,y)
        pg.draw.ellipse(layer,(213,81,34,36),bounds)
        pg.draw.ellipse(layer,(*GOLD,250),bounds,5)
        pg.draw.ellipse(layer,(*OUTLINE,245),bounds.inflate(-2,-2),2)
    ui.screen.blit(layer,rect)


def _marks(ui,sim,state,rect):
    pg,view,s = ui.pg,state.snapshot,ui.screen
    p = sim.player_pos
    if state.places:
        _search_areas(ui,view,rect)
    if state.weather:
        _weather_symbols(ui,state,rect,p)
    if state.span>=atlas_travel.HEX_ZOOM:
        atlas_travel.outlines(ui,sim,state,rect)
    occupied = {}

    def reserve(box):
        keys = [(x,y) for x in range(box.left//48,box.right//48+1)
                 for y in range(box.top//48,box.bottom//48+1)]
        if any(box.colliderect(r) for k in keys for r in occupied.get(k,())):
            return False
        for key in keys:
            occupied.setdefault(key,[]).append(box)
        return True

    if state.places:
        from .atlas_map import _prepared_settlement_skeleton
        for mark in view.markers:
            if mark.kind not in ("village","city","town","capital"):
                continue
            plan = _prepared_settlement_skeleton(sim,mark.uid)
            for site in getattr(plan,"structures",()):
                if site.function != "residence" or not site.entrance:
                    continue
                prop = sim.state.properties.get(site.uid)
                if prop and prop.owner_uid == "player":
                    px,py = _position(view,rect,*site.entrance)
                    badge = pg.Rect(px-49,py-28,98,23)
                    if rect.contains(badge) and reserve(badge):
                        pg.draw.rect(s,PANEL,badge,border_radius=4)
                        pg.draw.rect(s,GOLD,badge,1,border_radius=4)
                        ui.label("Your home", badge.center, 14, GOLD, True, "center")
                        pg.draw.circle(s,GOLD,(px,py),4)
    # Keep settlement names clear of the raised key and north rose.
    chart = ui.term._atlas_rect
    above = chart.top + (67 if state.weather or state.influence else 54)
    selected = state.selected_marker()
    markers = view.markers if state.places else tuple(m for m in view.markers if m.kind=='note')
    buildings = {(m.x,m.y):sign(m.name) for m in markers if m.kind=='landmark'}
    notices = {(m.x,m.y) for m in markers if m.kind=='board'}
    # A selected marker wins its screen bucket. Every entry still appears
    # in the pageable list, including overlapping places.
    for m in sorted(markers,key=lambda m:(m.uid!=state.selected, m.kind!='bandit_camp')):
        px,py = _position(view,rect,m.x,m.y)
        target = pg.Rect(px-17,py-38,34,35)
        target.clamp_ip(rect)
        min_y = chart.top+82 if target.left < chart.left+82 else above
        if target.top<min_y:
            target.top = max(min_y,py+4)
        if not reserve(target):
            continue
        col = GOLD if selected==m else INK
        pg.draw.line(s,col,target.center,(px,py),2)
        pg.draw.circle(s,col,(px,py),3)
        pg.draw.circle(s,PANEL,target.center,18)
        pg.draw.circle(s,col,target.center,17,1)
        if m.kind in ('note','bandit_camp','bounty'):
            ui.icon(m.kind,target.center,24,GOLD)
        elif m.kind in ('landmark','board') and (m.x,m.y) in buildings and (m.x,m.y) in notices:
            # A pinned job notice shares the building's exact threshold.
            # The collision bucket admits one target, so show both symbols.
            ui.icon(buildings[m.x,m.y],(target.centerx-2,target.centery-2),27,INK)
            badge = target.centerx+8,target.centery+7
            pg.draw.circle(s,PANEL,badge,9)
            ui.icon("board",badge,16,INK)
        elif m.kind in ('landmark','board'):
            ui.icon(sign(m.name) if m.kind=="landmark" else "board",target.center,29,INK)
        elif m.kind in REPORT_SYMBOLS:
            ui.label(REPORT_SYMBOLS[m.kind],
                     target.center, 22, GOLD, True, 'center')
        else:
            icon = ui.art.icons.get(m.kind,ui.art.icons['fortress'])
            s.blit(pg.transform.smoothscale(icon,(25,25)),(target.x+5,target.y+5))
            if state.influence and m.kind in ('village','city') and not m.z:
                claim = atlas_borders.land_at(view,sim.world.registry,m.x,m.y)
                if claim:
                    center = (target.centerx+11,target.centery+10)
                    pg.draw.circle(s,DARK,center,9)
                    atlas_borders.badge(ui,center,atlas_borders.paint(claim),7)
        if not ui.term._atlas_dragging:
            ui.term._ui_target(target.clip(rect),'ATLAS_POI:'+m.uid)
        if selected==m or m.kind in ('village','city','bandit_camp','bounty'):
            font = ui.font(14,True)
            name = ui.term._fit_ui_text(m.name,font,min(175,rect.width//3))
            tag = pg.Rect(0,0,font.size(name)[0]+18,font.get_height()+4)
            tag.midbottom=(px,target.y-4)
            if tag.top<min_y:
                tag.midtop=(px,target.bottom+5)
            if rect.contains(tag) and reserve(tag):
                ui.box(tag,PANEL,EDGE,3)
                ui.label(name,tag.center,14,col,True,'center')
                if not ui.term._atlas_dragging:
                    ui.term._ui_target(tag,'ATLAS_POI:'+m.uid)
    if state.inspected and view.contains(*state.inspected):
        center = _position(view,rect,*state.inspected)
        box = pg.Rect(0,0,max(11,rect.width//view.span),max(11,rect.height//view.height))
        box.center = center
        pg.draw.rect(s,DARK,box.inflate(2,2),3)
        pg.draw.rect(s,OUTLINE,box,2)
    if state.pin and view.contains(*state.pin):
        x,y = _position(view,rect,*state.pin)
        pg.draw.circle(s,DARK,(x,y),6)
        pg.draw.circle(s,OUTLINE,(x,y),4)
        pg.draw.line(s,DARK,(x,y-25),(x,y),4)
        pg.draw.line(s,OUTLINE,(x,y-25),(x,y),2)
        pg.draw.polygon(s,OUTLINE,[(x,y-25),(x+20,y-19),(x,y-12)])
    if view.contains(p.x,p.y):
        center = _position(view,rect,p.x,p.y)
        for radius,color in ((11,DARK),(9,PANEL),(7,(35,128,131)),(4,PANEL)):
            pg.draw.circle(s,color,center,radius)
    if state.span>=atlas_travel.HEX_ZOOM:
        atlas_contacts.draw(ui,sim,state,rect,reserve,_position)
    else:
        state.contacts = ()


def _hover(ui,sim,state,rect):
    if getattr(ui.term,'_atlas_dragging',False):
        return
    token = ui.term._hit_token(ui.term._last_mouse)
    if contact:=atlas_travel.contact_at(ui.term):
        title = contact.label + ('   ·   Hostile' if contact.hostile else '')
        sub = 'Right-click for local actions'
    elif token=='ATLAS_DRAG_ZONE':
        x,y = pointer_cell(ui.term)
        tid = state.snapshot.terrain_at(x,y)
        if tid is None and not state.travelling:
            return
        terrain = sim.world.registry.terrains.get(tid)
        h = state.survey.relief_at(x,y)
        weather = state.survey.weather_at(x,y)
        title = terrain.name if terrain else tid or 'Uncharted'
        features = state.snapshot.features_at(x,y,state.detailed)
        if features:
            title = features[-1].label
        if h is not None:
            title += f'   {h:+,}'
        sub = f'{x:,}, {y:,}'
        if state.influence and (claim := atlas_borders.land_at(state.snapshot,sim.world.registry,x,y)):
            sub += '   ·   ' + claim.detail
        if state.weather and weather:
            sub += f"   {weather['kind'].title()} · {weather.get('wetness',0)}% wet"
        if state.travelling:
            heading = atlas_travel._heading(ui.term,sim)
            if heading:
                from worldseed.world.hex_grid import containing
                center = heading.center
                start = containing(sim.player_pos).center
                sub = f'Travel one hex {_bearing(center.x-start.x,center.y-start.y)}'
            else:
                sub = 'Current hex'
    elif token and token.startswith('ATLAS_POI:'):
        m = next((m for m in state.snapshot.markers if token=='ATLAS_POI:'+m.uid),None)
        if not m:
            return
        title,sub = m.name, f'{m.x:,}, {m.y:,}   {_distance(sim.player_pos,(m.x,m.y))}'
        if state.influence and (claim := atlas_borders.land_at(state.snapshot,sim.world.registry,m.x,m.y)):
            sub += '   ·   ' + claim.detail
    else:
        return
    mx,my = ui.term._last_mouse
    w = min(450 if state.influence else 270,rect.width,max(ui.font(16,True).size(title)[0],ui.font(14).size(sub)[0])+26)
    box = ui.pg.Rect(mx+16,my+14,w,58)
    if box.right>rect.right:
        box.right = mx-14
    if box.bottom>rect.bottom:
        box.bottom = my-14
    box.clamp_ip(rect)
    ui.box(box,PANEL,EDGE)
    ui.label(title,(box.x+12,box.y+17),16,INK,True,width=box.width-24)
    ui.label(sub,(box.x+12,box.y+39),14,TEAL,width=box.width-24)


def present_chart(term,sim,state,art):
    from .atlas_sidebar import draw_sidebar

    from .atlas_ink import ink_observations
    _, top, _, height, x, y, w = term._floating_feature_shell(
        'atlas','Cartography','Attach journal note' if state.placing else 'World map',
        show_heading=False)
    term._static_atlas_view = True
    term._current_presentation = 'atlas'
    ui = ChartUI(term,art,(w,top+height-y-14))
    pg = ui.pg
    w,h = ui.width,ui.height
    bar_h,foot_h = (44,32) if ui.small else (56,42)
    side_w = min(400, max(214 if ui.small else 286,round(w*.265)))
    side_w = min(side_w,max(0,w-150))
    rect = pg.Rect(x,y+bar_h,max(1,w-side_w),max(1,h-bar_h-foot_h))
    term._atlas_rect = rect
    side = pg.Rect(rect.right,rect.y,side_w,rect.height)
    height = view_height(state.span,rect)
    player = sim.player_pos
    if not term._atlas_dragging and state.position != player:
        state.position = player
        state.snapshot = None
    if state.snapshot is None or state.snapshot.height!=height:
        state.snapshot = read_atlas(sim,state.center,state.span,height=height)
        state.survey = read_survey(sim,state.snapshot)
        state.raster = None
    if state.raster is None or state.raster.get_size()!=rect.size:
        state.raster,state.relief = render_landscape(
            art,state.survey,sim.world.registry,rect.size,state.style,state.weather,
            contour_font=ui.font(13,True))
        _grid(ui,state,rect)
        ink_observations(pg,state)
        if state.influence:
            state.claims_in_view = atlas_borders.draw(pg,state.raster,state.snapshot,sim.world.registry)
    shifted = rect.move(state.drag_px)
    term.screen.fill(UNKNOWN,rect)
    term._ui_target(rect,'ATLAS_DRAG_ZONE')
    old = term.screen.get_clip()
    term.screen.set_clip(rect)
    try:
        term.screen.blit(state.raster,shifted)
        if state.weather:
            from .atlas_weather import weather_ink
            tick=0 if getattr(term,'_reduced_motion',False) else pg.time.get_ticks()
            weather_ink(pg,term.screen,state.survey,shifted,tick)
        _marks(ui,sim,state,shifted)
        _compass(ui,rect)
        _legend(ui,state,rect,sim.world.registry)
        for i,(icon,enable) in enumerate((('out',state.span<ZOOM_STEPS[-1]),
                                         ('in',state.span>ZOOM_STEPS[0]),('home',True))):
            box = (rect.right-53,rect.bottom-51-41*i,37,37)
            ui.button(box,'ATLAS:'+icon,icon=icon,enabled=enable)
        _hover(ui,sim,state,rect)
    finally:
        term.screen.set_clip(old)
    _toolbar(ui,sim,state,pg.Rect(x,y,w,bar_h))
    draw_sidebar(ui,sim,state,side)
    foot = ui.box((x,rect.bottom,w,foot_h),LIFT,EDGE,radius=0)
    hint = ('Drag to pan   ·   Wheel to zoom   ·   Right-click to pin'
            if ui.small else 'Drag to pan     ·     Scroll to zoom     ·     Click to inspect     ·     Right-click to pin     ·     Home to center')
    if state.placing:
        point = state.focus() or (sim.player_pos.x,sim.player_pos.y)
        valid = state.snapshot.terrain_at(*point) is not None
        hint = 'Select explored ground, then attach your note.'
        ui.button((side.x+4,foot.y+2,side.width-8,foot.h-4),'ATLAS:attach',
                  'Attach here' if valid else 'Choose known ground',active=True,enabled=valid)
    else:
        if state.detailed:
            hint = 'Trees   ·   Diamonds for resources   ·   Paw prints for last sightings'
        if state.influence:
            hint = 'Gold borders divide claims   ·   Amber slashes mark contested land   ·   Click to inspect'
        if state.direct:
            if state.contacts:
                hint = 'Right-click a sprite for local actions   ·   Right-click ground to pin'
            hint = atlas_travel.footer(ui,sim,state,foot,side) or hint
        else:
            mx,my = state.center if term._atlas_dragging else pointer_cell(term) or state.center
            ui.label(f'X {mx:,}    Y {my:,}',(side.centerx,foot.centery),15,TEAL,True,'center',side.width-12)
    ui.label(hint,(foot.x+12,foot.centery),14,MUTED,width=rect.width-24)
    pg.display.flip()

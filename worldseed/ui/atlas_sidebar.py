"""Current conditions, inspection and paged landmarks for the world map."""
from __future__ import annotations

from . import atlas_borders
from .atlas_panel import _bearing, _distance
from .atlas_relief import WEATHER_COLORS
from .atlas_trades import sign
from .atlas_symbols import DARK, REPORT_SYMBOLS
from .field_style import CREAM as INK, DEEP as PANEL, GOLD, RULE as EDGE, TIDE as LIFT
from .forester_hud import MUTED
TEAL = (175,207,144)
DIM = (176,190,162)


def _weather(ui,sim,state,box):
    p = sim.player_pos
    point = state.focus() or (p.x,p.y)
    w = state.survey.weather_at(*point)
    title = 'AT SELECTION' if state.focus() else 'LOCAL WEATHER'
    ui.box(box,LIFT,EDGE,radius=3)
    pad = 11 if ui.small else 15
    x,y = box.x+pad,box.y+pad
    ui.label(title,(x,y+5),13,TEAL,True)
    if not w:
        ui.label('Outside survey',(x,y+34),17,INK,True)
        ui.label('Select known terrain.',(x,y+56),14,MUTED,width=box.width-20)
        return
    kind = w.get('kind','clear')
    temp = w.get('temp_c')
    from .temperature import display_temperature
    line = kind.title() + ('   '+display_temperature(temp) if temp is not None else '')
    ui.label(line,(x,y+(25 if ui.small else 34)),22,INK,True,width=box.width-2*pad-39)
    size = 34 if ui.small else 48
    ui.icon(kind,(box.right-pad-size//2,y+size//2),size,WEATHER_COLORS.get(kind,INK))
    wind = _bearing(w.get('wind_dx',0),w.get('wind_dy',0))
    line = f"Wind {wind} {w.get('wind_speed',0)}%   ·   Fog {w.get('fog',0)}%"
    if w.get('rain',0) and not ui.small:
        phase = 'Snow' if w.get('snow',0) else 'Rain'
        line += f"   ·   {phase} {w['rain']}/10"
    ui.label(line,(x,y+(45 if ui.small else 64)),14,MUTED,width=box.width-2*pad)
    wet = int(w.get('wetness',0))
    label = ui.label(f'Ground {wet}% wet',(x,box.bottom-pad-5),14,INK,True)
    if state.weather:
        cloud=w.get('cloud_cover',0)
        ui.label(f'Cloud {cloud}%',(box.right-pad,label.centery),14,INK,True,'midright')
        return
    sx = label.right+11
    available = box.right-pad-sx
    if available>0:
        ui.box((sx,label.centery-2,available,5),DARK,radius=3)
        if wet:
            ui.box((sx,label.centery-2,round(available*wet/100),5),TEAL,radius=3)


def _authority(ui,sim,state,box):
    p = sim.player_pos
    x,y = state.focus() or (p.x,p.y)
    registry = sim.world.registry
    claim = atlas_borders.land_at(state.snapshot,registry,x,y)
    pad = 11 if ui.small else 15
    sx,sy = box.x+pad,box.y+pad
    w = box.width-2*pad
    ui.box(box,LIFT,EDGE,radius=3)
    ui.label('LAND CLAIM',(sx,sy+5),13,TEAL,True)
    if not claim:
        terrain = registry.terrains.get(state.snapshot.terrain_at(x,y))
        if terrain and 'water' in terrain.tags:
            title,note = 'Water','Outside land claims'
        elif terrain:
            title,note = 'Unknown','No claim on record'
        else:
            title,note = 'Uncharted','Select known ground.'
        ui.label(title,(sx,box.centery),19,INK,True,width=w)
        ui.label(note,(sx,box.bottom-pad-6),14,MUTED,width=w)
        return
    tint = atlas_borders.paint(claim)
    atlas_borders.badge(ui,(box.right-pad-14,sy+10),tint,14)
    ui.label(claim.label,(sx,box.centery-5),20,INK,True,width=w-22)
    text = f'{claim.strength}% influence' if claim.faction_id else 'Unclaimed land'
    if claim.contested:
        text += '  ·  Contested'
    ui.label(text,(sx,box.bottom-pad-18),14,atlas_borders.CONTEST if claim.contested else MUTED,width=w)
    if claim.faction_id:
        ui.box((sx,box.bottom-pad-5,w,5),DARK,radius=2)
        if claim.strength:
            ui.box((sx,box.bottom-pad-5,round(w*min(100,claim.strength)/100),5),tint,radius=2)


def _info(ui,sim,state,box,authority=False):
    marker = state.selected_marker()
    point = state.focus() or (sim.player_pos.x,sim.player_pos.y)
    x,y = point
    name = 'Your position'
    terrain = state.snapshot.terrain_at(*point)
    definition = sim.world.registry.terrains.get(terrain)
    surface = definition.name if definition else terrain or 'Uncharted'
    relief = state.survey.relief_at(*point)
    is_town = marker and marker.kind in ('village','city')
    if marker:
        name = marker.name
        info = marker.detail
    else:
        name = surface if state.inspected else name
        info = surface if not state.inspected else _distance(sim.player_pos,point)
        for item in state.snapshot.features_at(*point,state.detailed):
            info += '   ·   ' + item.label
        if relief is not None:
            info += f'   ·   Relief {relief:+,}'
    if state.influence:
        claim = atlas_borders.land_at(state.snapshot,sim.world.registry,x,y)
        # Keep long names in the pageable text even with the claim card open.
        if claim and (not authority or ui.font(20,True).size(claim.label)[0] > box.width-52):
            info = claim.detail + '   ·   ' + info
    sx,sy,w = box.x,box.y,box.width
    line_h = ui.font(15).get_linesize()+1
    action_h = 28 if ui.small else 34
    actions_y = box.bottom-action_h
    ui.label(name,(sx,sy+13),19,INK,True,width=w-10)
    approximate = marker and (marker.z or marker.kind in ("directions", "rumor", "bounty"))
    coordinates = ('~ ' if approximate else '') + f'X {x:,}    Y {y:,}'
    if marker and marker.z:
        coordinates += f'    Z {marker.z}'
    ui.label(coordinates,(sx,sy+37),15,TEAL,True,width=w)
    wrapped = ui.term._wrap_pixel_text(state.detail_notice or info,ui.font(15),w)
    capacity = max(1,(actions_y-sy-49)//line_h)
    if len(wrapped)>capacity:
        wrapped = ui.term._wrap_pixel_text(state.detail_notice or info,ui.font(15),w-48)
        pages = (len(wrapped)+capacity-1)//capacity
        state.info_page %= pages
        ui.button((box.right-43,sy+48,43,min(26,actions_y-sy-50)),
                  'ATLAS:info_next',f'{state.info_page+1}/{pages}')
    start = state.info_page*capacity if len(wrapped)>capacity else 0
    for i,line in enumerate(wrapped[start:start+capacity]):
        ui.label(line,(sx,sy+48+line_h//2+line_h*i),15,MUTED,width=w)
    if is_town:
        ready = state.plan_available
        ui.button((sx,actions_y,w,action_h),'ATLAS_DETAIL_OPEN:'+marker.uid,
                  'Settlement information' if ready else 'Information unavailable',enabled=ready)
    elif state.focus():
        half = (w-6)//2
        ui.button((sx,actions_y,half,action_h),'ATLAS:focus','Center')
        ui.button((sx+half+6,actions_y,half,action_h),'ATLAS:pin',
                  'Unpin' if point==state.pin else 'Pin',
                  enabled=bool(terrain or marker))
    else:
        ui.button((sx,actions_y,w,action_h),'ATLAS:home','Center on player')


def _places(ui,sim,state,box):
    pg = ui.pg
    rows = state.snapshot.markers
    n = len(rows)
    row_h = 39 if ui.small else round(51*ui.scale)
    capacity = max(1,(box.height-35)//row_h)
    pages = max(1,(n+capacity-1)//capacity)
    state.page = min(state.page,pages-1)
    start = state.page*capacity
    heading = f'PLACES   {n}' if ui.small else f'KNOWN PLACES   {n}'
    ui.label(heading,(box.x,box.y+14),13,MUTED,True)
    if pages>1:
        ui.label(f'{state.page+1}/{pages}',(box.right-70,box.y+14),14,INK,False,'midright')
        ui.button((box.right-60,box.y+1,28,26),'ATLAS:prev',icon='prev',enabled=state.page>0)
        ui.button((box.right-28,box.y+1,28,26),'ATLAS:next',icon='next',enabled=state.page<pages-1)
    if not rows:
        ui.label('No landmarks in view',(box.x,box.y+48),15,MUTED,width=box.width)
        if not ui.small and box.height>95:
            ui.label('Zoom out to find nearby places.',(box.x,box.y+71),14,DIM,width=box.width)
    for i,m in enumerate(rows[start:start+capacity]):
        row = pg.Rect(box.x,box.y+34+i*row_h,box.width,row_h-3)
        if row.bottom>box.bottom:
            break
        chosen = m.uid==state.selected
        if chosen or row.collidepoint(ui.term._last_mouse):
            ui.box(row,LIFT,TEAL if chosen else EDGE)
        size = min(row.height-6,36)
        if m.kind in ('note','bandit_camp','bounty'):
            ui.icon(m.kind,(row.x+5+size//2,row.centery),size-4,GOLD)
        elif m.kind in ('landmark','board'):
            ui.icon(sign(m.name) if m.kind=="landmark" else "board",(row.x+5+size//2,row.centery),size-4,INK)
        elif m.kind in REPORT_SYMBOLS:
            ui.label(REPORT_SYMBOLS[m.kind],
                     (row.x+5+size//2,row.centery), 22, GOLD, True, 'center')
        else:
            icon = ui.art.icons.get(m.kind,ui.art.icons['fortress'])
            ui.screen.blit(pg.transform.smoothscale(icon,(size,size)),(row.x+5,row.centery-size//2))
        left = row.x+size+15
        ui.label(m.name,(left,row.centery-8),16,TEAL if chosen else INK,True,width=row.right-left-6)
        hint = m.kind.replace('_',' ').title()+'   ·   '+_distance(sim.player_pos,(m.x,m.y))
        ui.label(hint,(left,row.centery+10),13,MUTED,width=row.right-left-6)
        ui.term._ui_target(row,'ATLAS_POI:'+m.uid)


def _waypoint(ui,sim,state,box):
    ui.box(box,LIFT)
    ui.icon('places',(box.x+19,box.centery),22,GOLD)
    if not state.pin:
        ui.label('Right-click to pin',(box.x+37,box.centery),15,INK,True,width=box.width-40)
        return
    ui.label('Find pin',(box.x+37,box.centery-9),15,GOLD,True)
    ui.label(_distance(sim.player_pos,state.pin),(box.x+37,box.centery+9),13,MUTED,
             width=box.width-80)
    ui.term._ui_target(box,'ATLAS:find_pin')
    ui.button((box.right-35,box.centery-14,28,28),'ATLAS:clear_pin',icon='close')


def draw_sidebar(ui,sim,state,side):
    pg = ui.pg
    ui.box(side,PANEL,radius=0)
    pg.draw.line(ui.screen,INK,side.topleft,side.bottomleft,2)
    pg.draw.rect(ui.screen,EDGE,side.inflate(-9,-8),1)
    pad = 10 if ui.small else 16
    body = side.inflate(-2*pad,-2*pad)
    weather = pg.Rect(body.x,body.y,body.width,89 if ui.small else round(131*ui.scale))
    compact = body.height < 350
    info = pg.Rect(body.x,body.y if compact else weather.bottom+pad,body.width,108 if ui.small else round(153*ui.scale))
    pin = pg.Rect(body.x,body.bottom-(44 if ui.small else 53),body.width,44 if ui.small else 53)
    places = pg.Rect(body.x,info.bottom+pad+4,body.width,pin.top-(info.bottom+pad+9))
    authority = not compact and state.influence and not state.weather
    if not compact:
        if authority:
            _authority(ui,sim,state,weather)
        else:
            _weather(ui,sim,state,weather)
    _info(ui,sim,state,info,authority)
    pg.draw.line(ui.screen,EDGE,(body.x,places.y-3),(body.right,places.y-3))
    _places(ui,sim,state,places)
    _waypoint(ui,sim,state,pin)

"""Mouse-first exact terrain atlas. This module never calls world generation."""
from dataclasses import dataclass, replace
from contextlib import nullcontext
import json
from pathlib import Path

from worldseed.world.atlas_survey import AtlasSurvey
from worldseed.world.settlement_atlas import build_settlement_atlas

ZOOM_STEPS = (16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024, 1536, 2048)


@dataclass
class AtlasControls:
    center: tuple
    span: int = 48
    page: int = 0
    selected: str = ''
    plan_available: bool = False
    snapshot: object = None
    raster: object = None
    inspected: tuple | None = None
    detail: object = None
    detail_inspected: tuple | None = None
    alert_index: int = 0
    detail_notice: str = ''
    survey: object = None
    style: str = 'terrain'
    weather: bool = False
    places: bool = True
    influence: bool = False
    claims_in_view: tuple = ()
    detailed: bool = False
    placing: bool = False
    direct: bool = False
    travelling: bool = False
    contacts: tuple = ()
    position: object = None
    pin: tuple | None = None
    pin_label: str = ""
    relief: tuple | None = None
    info_page: int = 0
    drag_px: tuple = (0, 0)
    drag_center: tuple = (0, 0)

    def invalidate(self):
        self.snapshot = self.survey = self.raster = None
        self.claims_in_view = ()
        self.page = self.info_page = 0
        self.drag_px = (0,0)
        self.detail_notice = ''

    def selected_marker(self):
        if self.selected and self.snapshot:
            return next((m for m in self.snapshot.markers if m.uid == self.selected), None)

    def focus(self):
        marker = self.selected_marker()
        return (marker.x,marker.y) if marker else self.inspected


@dataclass(frozen=True)
class SettlementDetailData:
    town: object
    skeleton: object
    snapshot: object
    alerts: tuple = ()


LAND_USE_COLORS = {
    'residential': (70, 76, 68),
    'civic': (96, 80, 55),
    'farm': (67, 88, 57),
    'industrial': (91, 66, 54),
    'pasture': (77, 91, 63),
    'reserve': (55, 62, 58),
}
ROAD_COLOR = (172, 144, 91)
BUILDING_COLOR = (154, 151, 139)
ROOM_COLOR = (103, 112, 105)
ENTRANCE_COLOR = (219, 188, 118)


def _prepared_settlement_skeleton(sim, settlement_id):
    physical = getattr(sim, 'settlement_physicalization', None)
    if physical is not None:
        getter = getattr(physical, 'skeleton_for', None)
        if callable(getter):
            skeleton = getter(settlement_id)
            if skeleton is not None:
                return skeleton
    planner = getattr(sim, 'settlement_planner', None)
    reader = getattr(planner, 'read_prepared', None)
    if callable(reader):
        return reader(settlement_id)
    return None


def read_prepared_settlement_detail(sim, settlement_id):
    """Read one already-prepared settlement plan without generating anything."""
    if hasattr(sim, "visited_settlement_ids") and settlement_id not in sim.visited_settlement_ids():
        return None
    skeleton = _prepared_settlement_skeleton(sim, settlement_id)
    if skeleton is None:
        return None
    town = getattr(getattr(sim, 'state', None), 'settlements', {}).get(settlement_id)
    if town is None:
        town = next((row for row in sim.known_settlements() if row.uid == settlement_id), None)
    if town is None:
        return None
    snapshot = build_settlement_atlas(
        skeleton.plan,
        roads=skeleton.roads,
        parcels=skeleton.parcels,
        structures=skeleton.structures,
        rooms=skeleton.rooms,
        margin=4,
    )
    from worldseed.ui.alerts import settlement_alerts
    from worldseed.core.coords import WorldPos
    # Filter the detached projection once, before hover, labels and counts.
    seen = getattr(sim, 'is_discovered', None)
    known = getattr(sim, 'discovered_tiles_set', ())
    snapshot.cells = {(x,y):cell for (x,y),cell in snapshot.cells.items()
                      if (seen(WorldPos(x,y,0)) if seen else f'{x},{y},0' in known)}
    snapshot.labels = tuple(row for row in snapshot.labels if row[2:] in snapshot.cells)
    return SettlementDetailData(town, skeleton, snapshot, settlement_alerts(sim,town))


class AtlasArt:
    def __init__(self, pg):
        self.pg = pg
        root = Path(__file__).resolve().parents[1] / 'assets'
        self.styles = json.loads((root / 'atlas_styles.json').read_text())
        sheet = pg.image.load(str(root / 'atlas_poi.png')).convert_alpha()
        self.icons = {}
        self.textures = {}
        w, h = sheet.get_size()
        for i, kind in enumerate(self.styles['icons']):
            x, y = i % 3, i // 3
            rect = pg.Rect(x*w//3, y*h//3, (x+1)*w//3-x*w//3, (y+1)*h//3-y*h//3)
            icon = sheet.subsurface(rect)
            bounds = icon.get_bounding_rect(min_alpha=16)
            if bounds.width and bounds.height:
                icon = icon.subsurface(bounds)
            self.icons[kind] = pg.transform.smoothscale(icon, (36, 36))
        monument_root=root/'sprites'/'monuments'
        for kind in ('claim_stone','watch_monument','frontier_post','regional_stronghold'):
            path=monument_root/f'{kind}.png'
            if path.exists():
                icon=pg.image.load(str(path)).convert_alpha();bounds=icon.get_bounding_rect(min_alpha=12)
                if bounds.width and bounds.height:icon=icon.subsurface(bounds)
                self.icons[kind]=pg.transform.smoothscale(icon,(42,42))

    def color(self, tid, registry):
        if tid in self.styles['terrain']:
            return tuple(self.styles['terrain'][tid])
        definition = registry.terrains.get(tid)
        if definition:
            for tag, color in self.styles['tag_fallback'].items():
                if tag in definition.tags:
                    return tuple(color)
        return tuple(self.styles['fallback'])

    def raster(self, view, registry):
        """Compatibility for standalone preview tools without weather data."""
        from .atlas_relief import render_landscape
        size = min(512,view.span),min(512,view.height)
        survey = AtlasSurvey(view, {}, 1, {}, 0)
        return render_landscape(self,survey,registry,size,'terrain',False)[0]


def open_atlas(term, sim, nav=None, *, placing=False, point=None, selected=''):
    """Only the direct map can issue travel commands or return a local contact."""
    from .session import NavigationStack, RouteState
    direct = nav is None and not placing and point is None
    nav = nav or NavigationStack(RouteState('world','World'))
    route = nav.push(RouteState('atlas','World map'))
    begin_atlas(term, sim)
    state = term._atlas_controls
    state.placing = placing
    state.direct = direct
    if point is not None:
        state.center, state.selected = tuple(point), selected
        state.inspected = tuple(point) if not selected else None
    try:
        return _browse(term,sim,nav,route,state)
    finally:
        while nav.current is not route and nav.can_go_back:
            nav.back()
        nav.back()
        end_atlas(term)


_BACK = object()


def _travel_route(term,sim,nav,parent):
    from .session import RouteState
    from .atlas_travel import HEX_ZOOM, stop_walk
    route = nav.push(RouteState('atlas-travel','Fast travel'))
    state = replace(parent,travelling=True,center=(sim.player_pos.x,sim.player_pos.y),
                    span=min(192,max(HEX_ZOOM,parent.span)),selected='',inspected=None)
    state.invalidate()
    state.detail_notice = 'Click a direction to travel one hex. Each leg costs extra food and water.'
    term._atlas_controls = state
    stop_walk(term)
    live = getattr(term,'_live_panels',None)
    try:
        # The command pays for elapsed time. Do not charge it again as wall
        # time, or allow continuous walking to slip across the gate mid-leg.
        with live.clock.pause_realtime() if live else nullcontext():
            return _browse(term,sim,nav,route,state)
    finally:
        stop_walk(term)
        while nav.current is not route and nav.can_go_back:
            nav.back()
        nav.back()
        term._atlas_controls = parent
        parent.pin = state.pin
        parent.pin_label = state.pin_label
        if parent.position!=sim.player_pos:
            parent.snapshot = parent.survey = parent.raster = None


def _browse(term,sim,nav,route,state):
    from .session import RouteState
    from . import atlas_travel
    while True:
        term.present_region_map(sim)
        token = term.read_key()
        if token in ('ESC','ATLAS_DETAIL_BACK') and state.detail is not None:
            atlas_input(term,sim,'ATLAS_DETAIL_BACK')
            nav.back()
            continue
        if token=='ESC' and state.travelling:
            return _BACK
        if token in ('ESC','m','M','q','Q','ATLAS:local'):
            return
        if token in ('ATLAS:attach','\r','\n'):
            if not state.placing:
                return
            pos = state.focus() or (sim.player_pos.x,sim.player_pos.y)
            if state.detail is None and state.snapshot.terrain_at(*pos) is not None:
                return pos
            state.detail_notice = 'Select explored ground for your note.'
            continue
        if state.direct and state.detail is None:
            if token=='ATLAS:travel' and not state.travelling:
                from worldseed.systems.hex_travel import unavailable
                reason = unavailable(sim)
                if reason:
                    state.detail_notice = reason
                    state.info_page = 0
                    continue
                result = _travel_route(term,sim,nav,state)
                if result is _BACK:
                    continue
                return result
            if token=='ATLAS:pin_here':
                hit = atlas_travel.contact_at(term)
                if hit is not None:
                    from worldseed.systems.hex_encounters import current
                    if active:=current(sim,hit):
                        return active
                    state.detail_notice = 'That traveler has moved out of sight.'
                    continue
            if state.travelling and token=='ATLAS_INSPECT':
                if atlas_travel.step(term,sim,state):
                    return
                continue
        atlas_input(term,sim,token)
        if state.travelling and state.span<atlas_travel.HEX_ZOOM:
            return
        if state.detail is not None and nav.current is route:
            nav.push(RouteState('atlas-plan','Settlement information'))


def track_report(term, sim, speaker, subject, reply):
    """Use the ordinary session waypoint only after a successful question."""
    notes = sim.state.conversation_notes
    if not notes:
        return
    note = notes[-1]
    if (note["speaker"] != speaker or note["topic"] != subject
            or note["reply"] != reply or not note.get("landmark")):
        return
    if getattr(term, "_atlas_owner", None) != id(sim.state):
        begin_atlas(term, sim)
    state = term._atlas_controls
    state.pin_label, x, y = note["landmark"]
    state.pin = (x,y)


def begin_atlas(term, sim):
    # Preferences and one visual waypoint survive closing the panel in this
    # session. Loading another world drops the waypoint and all terrain reads.
    old = getattr(term, '_atlas_controls', None)
    owner = id(sim.state)
    state = AtlasControls((sim.player_pos.x, sim.player_pos.y),direct=callable(getattr(sim,'execute',None)))
    if len(getattr(sim, "discovered_tiles_set", ()))<512:
        state.span = 32
    if old is not None and getattr(term,'_atlas_owner',None)==owner:
        state.pin, state.span, state.style = old.pin, old.span, old.style
        state.pin_label = old.pin_label
        state.weather, state.places = old.weather, old.places
        state.detailed = old.detailed
        state.influence = old.influence
    term._atlas_owner = owner
    term._atlas_controls = state
    term._atlas_dragging = term._atlas_drag_moved = False


def end_atlas(term):
    state = term._atlas_controls
    state.invalidate()
    state.detail = None
    term._atlas_dragging = term._atlas_drag_moved = False
    term._static_atlas_view = False
    term._current_presentation = ''


def pointer_cell(term):
    view = term._atlas_controls.snapshot
    rect = term._atlas_rect
    mx,my = term._last_mouse
    if view and rect.collidepoint(mx,my):
        return (view.left + (mx-rect.x)*view.span//rect.width,
                view.top + (my-rect.y)*view.height//rect.height)


def view_height(span, rect):
    return max(1,min(2048,round(span*rect.height/max(1,rect.width))))


def _zoom(term, state, action):
    step = 1 if action.endswith('out') else -1
    index = min(range(len(ZOOM_STEPS)), key=lambda i:abs(ZOOM_STEPS[i]-state.span))
    span = ZOOM_STEPS[max(0,min(len(ZOOM_STEPS)-1,index+step))]
    if span==state.span:
        return
    anchor = pointer_cell(term) if action.startswith('wheel') else None
    if anchor:
        rect = term._atlas_rect
        mx,my = term._last_mouse
        height = view_height(span,rect)
        state.center = (anchor[0] + span//2 - (mx-rect.x)*span//rect.width,
                        anchor[1] + height//2 - (my-rect.y)*height//rect.height)
    state.span = span
    state.invalidate()


def _pin(state, point):
    if point is None:
        return
    if state.snapshot.terrain_at(*point) is None and not any(
            (m.x,m.y)==point for m in state.snapshot.markers):
        state.detail_notice = 'Choose a known location to mark.'
        return
    state.pin = None if point==state.pin else point
    state.pin_label = next((m.name for m in state.snapshot.markers if (m.x,m.y)==state.pin), "")
    state.detail_notice = ''


def atlas_input(term, sim, token):
    state = term._atlas_controls

    if token.startswith('ATLAS_DETAIL_OPEN:'):
        uid = token[len('ATLAS_DETAIL_OPEN:'):]
        marker = state.selected_marker()
        if not marker or uid!=marker.uid or marker.kind not in ('village','city'):
            return True
        detail = read_prepared_settlement_detail(sim, uid)
        if detail is not None:
            state.detail = detail
            state.alert_index = 0
            state.detail_inspected = None
            state.detail_notice = ''
            term._atlas_dragging = False
        else:
            state.detail_notice = 'Settlement information is not available yet.'
        return True
    if token == 'ATLAS_DETAIL_BACK':
        state.detail = None
        state.detail_inspected = None
        state.detail_notice = ''
        return True
    if state.detail is not None:
        if token == 'ATLAS_DETAIL_ALERT' and state.detail.alerts:
            state.alert_index = (state.alert_index+1) % len(state.detail.alerts)
            return True
        if token == 'ATLAS_DETAIL_INSPECT':
            rect = getattr(term, '_settlement_detail_rect', None)
            if rect is None:
                return True
            mx, my = term._last_mouse
            if rect.collidepoint(mx, my):
                snap = state.detail.snapshot
                rx = max(0, min(rect.width - 1, mx - rect.x))
                ry = max(0, min(rect.height - 1, my - rect.y))
                x = snap.left + rx * snap.width // max(1, rect.width)
                y = snap.top + ry * snap.height // max(1, rect.height)
                state.detail_inspected = (min(snap.right, x), min(snap.bottom, y))
            return True
        return token in ('RESIZE','PGUP','PGDN','UP','DOWN','LEFT','RIGHT','HOME')

    if token == 'ATLAS:hover':
        return True
    if token.startswith('ATLAS_SPRITE:'):
        from .atlas_travel import contact_at
        if row:=contact_at(term):
            state.inspected = (row.x,row.y)
            state.selected = ''
            state.info_page = 0
            state.detail_notice = row.label+' · Right-click for local actions.'
        return True
    if token == 'ATLAS:drag_start':
        state.drag_px = (0,0)
        state.drag_center = state.center
        term._atlas_dragging=True
        term._atlas_drag_moved=False
        return True
    if token.startswith('ATLAS:drag:'):
        _,_,sx,sy=token.split(':',3)
        dx,dy=int(sx),int(sy)
        rect=term._atlas_rect
        if dx or dy:
            term._atlas_drag_moved=True
            # Move the detached raster during a drag. Rebuild once on
            # release, preserving sub-cell motion across pointer events.
            px,py = state.drag_px
            state.drag_px = (px+dx,py+dy)
            cx,cy = state.drag_center
            state.center = (cx-round((px+dx)*state.span/rect.width),
                            cy-round((py+dy)*view_height(state.span,rect)/rect.height))
            state.inspected = None
            state.selected = ''
        return True
    if token == 'ATLAS:drag_end':
        term._atlas_dragging=False
        if state.center!=state.drag_center:
            state.invalidate()
        state.drag_px = (0,0)
        return True
    if token == 'ATLAS_INSPECT':
        state.inspected = pointer_cell(term)
        state.selected = state.detail_notice = ''
        state.info_page = 0
        return True
    aliases = {'PGUP': 'ATLAS:in', 'PGDN': 'ATLAS:out', 'HOME': 'ATLAS:home',
               'UP': 'ATLAS:north', 'DOWN': 'ATLAS:south',
               'LEFT': 'ATLAS:west', 'RIGHT': 'ATLAS:east'}
    token = aliases.get(token, token)
    if token.startswith('ATLAS_POI:'):
        state.selected = token.split(':', 1)[1]
        marker = state.selected_marker()
        state.plan_available = bool(marker and marker.kind in ('village','city')
                                    and _prepared_settlement_skeleton(sim,marker.uid) is not None)
        state.inspected = None
        state.info_page = 0
        state.detail_notice = ''
        return True
    if not token.startswith('ATLAS:'):
        return token == 'RESIZE'
    action = token.split(':', 1)[1]
    if action in ('prev', 'next'):
        state.page = max(0, state.page + (-1 if action == 'prev' else 1))
    elif action in ('info_prev','info_next'):
        state.info_page = max(0,state.info_page + (-1 if action=='info_prev' else 1))
    elif action in ('in', 'out', 'wheel_in','wheel_out'):
        _zoom(term,state,action)
    elif action in ('terrain','topo'):
        state.style = action
        state.raster = None
    elif action in ('weather','claims','places','detailed','influence'):
        if action=='claims':  # old pointer token
            action='influence'
        setattr(state,action,not getattr(state,action))
        if action!='places':
            state.raster = None
    elif action in ('pin','pin_here'):
        point = state.focus()
        if action=='pin_here':
            point = pointer_cell(term)
            token = term._hit_token(term._last_mouse)
            if token and token.startswith('ATLAS_POI:'):
                hit = next((m for m in state.snapshot.markers if token=='ATLAS_POI:'+m.uid),None)
                if hit:
                    point = hit.x,hit.y
        _pin(state, point)
    elif action=='clear_pin':
        state.pin = None
        state.pin_label = ""
        state.detail_notice = ''
    elif action in ('home','find_pin','focus'):
        point = {'home': (sim.player_pos.x,sim.player_pos.y),
                 'find_pin':state.pin, 'focus':state.focus()}[action]
        if point is not None:
            state.center = point
            if action!='focus':
                state.inspected = state.pin if action=='find_pin' else None
                state.selected = ''
            state.invalidate()
    elif action in ('north', 'south', 'east', 'west'):
        dx, dy = {'north': (0,-1), 'south': (0,1), 'east': (1,0), 'west': (-1,0)}[action]
        rect = term._atlas_rect
        state.center = (state.center[0]+dx*state.span//2,
                        state.center[1]+dy*view_height(state.span,rect)//2)
        state.invalidate()
        state.inspected, state.selected = None, ''
    else:
        return False
    return True


def _humanize(value):
    return str(value or '').replace('_',' ').strip().title()


def _draw_settlement_detail(term, sim, state):
    pg, screen = term.pg, term.screen
    detail = state.detail
    snap = detail.snapshot
    skeleton = detail.skeleton
    town = detail.town

    term._static_atlas_view = False
    _, y, _, h, ox, oy, ow = term._floating_feature_shell(
        'atlas','Cartography','Settlement information',show_heading=False)
    oh = y+h-oy-16
    side_w = max(278, min(336, ow//3))
    map_area = pg.Rect(ox, oy, ow-side_w-12, oh)
    side = pg.Rect(map_area.right+12, oy, side_w, oh)
    pg.draw.rect(screen, (12,15,17), map_area, border_radius=4)
    pg.draw.rect(screen, term._theme['edge'], map_area, 1, border_radius=4)
    pg.draw.rect(screen, term._theme['panel2'], side, border_radius=5)
    pg.draw.rect(screen, term._theme['edge'], side, 1, border_radius=5)

    def fit(text, font, width):
        fn = getattr(term, '_fit_ui_text', None)
        return fn(text, font, width) if callable(fn) else str(text)

    def label(text, x, y, color=None, font=None):
        font = font or term.small_font
        screen.blit(font.render(str(text), True, color or term._theme['text']), (x,y))

    rank = _humanize(getattr(skeleton.plan, 'rank', 'settlement'))
    archetype = _humanize(getattr(skeleton.plan, 'archetype', ''))
    label(fit(town.name, term.title_font, map_area.width-30), map_area.x+14, map_area.y+10,
          term._theme['text'], term.title_font)
    subtitle = f'{rank}  •  {archetype}  •  Population {int(getattr(town, "population", 0))}'
    label(fit(subtitle, term.small_font, map_area.width-30), map_area.x+14, map_area.y+39,
          term._theme['muted'])

    canvas = pg.Rect(map_area.x+14, map_area.y+70, map_area.width-28, map_area.height-104)
    pg.draw.rect(screen, (16,19,20), canvas, border_radius=3)
    pg.draw.rect(screen, term._theme['edge'], canvas, 1, border_radius=3)

    scale = min(
        max(1, canvas.width-16)/max(1, snap.width),
        max(1, canvas.height-16)/max(1, snap.height),
    )
    map_w = max(1, min(canvas.width-16, int(round(snap.width*scale))))
    map_h = max(1, min(canvas.height-16, int(round(snap.height*scale))))
    detail_rect = pg.Rect(
        canvas.centerx-map_w//2,
        canvas.centery-map_h//2,
        map_w,
        map_h,
    )
    term._settlement_detail_rect = detail_rect
    term._ui_target(detail_rect, 'ATLAS_DETAIL_INSPECT')
    pg.draw.rect(screen, (20,24,24), detail_rect)

    def cell_rect(x, y):
        x0 = detail_rect.x + (int(x)-snap.left)*detail_rect.width//max(1,snap.width)
        x1 = detail_rect.x + (int(x)-snap.left+1)*detail_rect.width//max(1,snap.width)
        y0 = detail_rect.y + (int(y)-snap.top)*detail_rect.height//max(1,snap.height)
        y1 = detail_rect.y + (int(y)-snap.top+1)*detail_rect.height//max(1,snap.height)
        return pg.Rect(x0, y0, max(1,x1-x0), max(1,y1-y0))

    for cell in snap.cells.values():
        rect = cell_rect(cell.x, cell.y)
        if cell.land_use:
            pg.draw.rect(screen, LAND_USE_COLORS.get(cell.land_use, LAND_USE_COLORS['reserve']), rect)
        if cell.road_ids:
            inner = rect.inflate(-max(0,rect.width//4), -max(0,rect.height//4))
            if inner.width < 1 or inner.height < 1:
                inner = rect
            pg.draw.rect(screen, ROAD_COLOR, inner)
        if cell.structure_id and cell.structure_function not in {'farm_field','animal_pen','mine_site','logging_camp'}:
            pg.draw.rect(screen, BUILDING_COLOR, rect)
        if cell.room_id and rect.width >= 4 and rect.height >= 4:
            inner = rect.inflate(-2,-2)
            if inner.width > 0 and inner.height > 0:
                pg.draw.rect(screen, ROOM_COLOR, inner)
        if cell.entrance:
            cx, cy = rect.center
            radius = max(1, min(3, min(rect.width,rect.height)//3))
            pg.draw.circle(screen, ENTRANCE_COLOR, (cx,cy), radius)

    labels_drawn = []
    building_by_uid = {row.uid: row for row in skeleton.structures}
    for kind, name, x, y in snap.labels:
        if kind != 'building':
            continue
        cell = snap.cell_at(x,y)
        structure = building_by_uid.get(cell.structure_id) if cell else None
        if structure is None or structure.function == 'residence':
            continue
        px = detail_rect.x + (x-snap.left)*detail_rect.width//max(1,snap.width)
        py = detail_rect.y + (y-snap.top)*detail_rect.height//max(1,snap.height)
        text = _humanize(structure.function or name)
        surf = term.small_font.render(text, True, (235,231,214))
        rect = surf.get_rect(midbottom=(px,py-3))
        rect.clamp_ip(detail_rect)
        if any(rect.colliderect(old.inflate(5,3)) for old in labels_drawn):
            continue
        shade = rect.inflate(6,4)
        pg.draw.rect(screen, (22,25,24), shade, border_radius=3)
        screen.blit(surf, rect)
        labels_drawn.append(rect)
        if len(labels_drawn) >= 10:
            break

    inspected_cell = None
    if state.detail_inspected is not None:
        ix, iy = state.detail_inspected
        if snap.contains(ix,iy):
            inspected_cell = snap.cell_at(ix,iy)
            pg.draw.rect(screen, term._theme['accent'], cell_rect(ix,iy), 2)

    p = sim.player_pos
    if p.z == 0 and snap.contains(p.x,p.y):
        rect = cell_rect(p.x,p.y)
        pg.draw.circle(screen, (245,218,131), rect.center,
                       max(2,min(5,min(rect.width,rect.height)//2)), 2)

    pg.draw.rect(screen, term._theme['edge_hi'], detail_rect, 1)
    label('Click a cell for land use, building and room details.',
          map_area.x+14, map_area.bottom-25, term._theme['muted'])

    sx, sy = side.x+12, side.y+12
    width = side.width-24
    label('EXPLORED AREA', sx, sy, term._theme['accent'])
    sy += 24

    buildings = {c.structure_id:c.structure_function for c in snap.cells.values() if c.structure_id}
    residences = sum(kind == 'residence' for kind in buildings.values())
    workplaces = len(buildings)-residences
    fields = len({c.parcel_id for c in snap.cells.values() if c.land_use=='farm'})
    rooms = len({c.room_id for c in snap.cells.values() if c.room_id})
    metrics = (
        ('Homes', str(residences)),
        ('Work buildings', str(workplaces)),
        ('Fields', str(fields)),
        ('Rooms', str(rooms)),
    )
    gap=6; card_w=(width-gap)//2; card_h=48
    for i,(title,value) in enumerate(metrics):
        rect=pg.Rect(sx+(i%2)*(card_w+gap),sy+(i//2)*(card_h+gap),card_w,card_h)
        pg.draw.rect(screen,(34,39,40),rect,border_radius=5)
        pg.draw.rect(screen,term._theme['edge'],rect,1,border_radius=5)
        label(title,rect.x+8,rect.y+5,term._theme['muted'])
        label(value,rect.x+8,rect.y+23,term._theme['text'],term.font)
    sy += card_h*2+gap+16

    label('LAND USE', sx, sy, term._theme['accent'])
    sy += 22
    legend = (
        ('Residential','residential'),('Civic','civic'),
        ('Farms','farm'),('Industrial','industrial'),
    )
    legend_w=(width-gap)//2
    for i,(title,key) in enumerate(legend):
        lx=sx+(i%2)*(legend_w+gap);ly=sy+(i//2)*24
        swatch=pg.Rect(lx,ly+3,13,13)
        pg.draw.rect(screen,LAND_USE_COLORS[key],swatch)
        pg.draw.rect(screen,term._theme['edge_hi'],swatch,1)
        label(title,lx+20,ly,term._theme['muted'])
    sy += 58

    label('ALERTS & CURRENT PROBLEMS', sx, sy, term._theme['accent'])
    sy += 23
    if not detail.alerts:
        label('No reported problems.',sx,sy,term._theme['muted'])
        sy += 20
    else:
        alert = detail.alerts[state.alert_index % len(detail.alerts)]
        if len(detail.alerts)>1:
            term._button((sx,sy,width,24),f'Next report   {state.alert_index+1} / {len(detail.alerts)}','ATLAS_DETAIL_ALERT')
            sy += 28
        for line in term._wrap_pixel_text(alert.text,term.small_font,width):
            label(line,sx,sy)
            sy += term.small_font.get_linesize()
    sy += 10

    label('INSPECT', sx, sy, term._theme['accent'])
    sy += 22
    inspect_bottom = side.bottom-58
    old_clip = screen.get_clip()
    screen.set_clip(pg.Rect(sx,sy,width,max(1,inspect_bottom-sy)))
    try:
        if state.detail_inspected is None:
            lines=['Select an explored location.']
        else:
            ix,iy=state.detail_inspected
            lines=[f'Cell {ix}, {iy}']
            cell=inspected_cell
            if cell is None:
                lines.append('No known details.')
            else:
                if cell.land_use:
                    lines.append(f'Land use: {_humanize(cell.land_use)}')
                if cell.parcel_purpose:
                    lines.append(f'Purpose: {_humanize(cell.parcel_purpose)}')
                if cell.road_ids:
                    lines.append('Road access')
                if cell.building_type:
                    lines.append(f'Building: {_humanize(cell.building_type)}')
                if cell.structure_function and _humanize(cell.structure_function) != _humanize(cell.building_type):
                    lines.append(f'Function: {_humanize(cell.structure_function)}')
                if cell.room_kind:
                    lines.append(f'Room: {_humanize(cell.room_kind)}')
                if cell.entrance:
                    lines.append('Entrance')
        line_h=term.small_font.get_linesize()+3
        for i,line in enumerate(lines[:7]):
            label(fit(line,term.small_font,width),sx,sy+i*line_h,
                  term._theme['text'] if i==0 else term._theme['muted'])
    finally:
        screen.set_clip(old_clip)

    term._button((sx,side.bottom-40,width,28),'Back to atlas','ATLAS_DETAIL_BACK')
    pg.display.flip()


def draw_atlas(term, sim):
    pg, screen = term.pg, term.screen
    if screen is None:
        return
    if not hasattr(term, '_atlas_controls'):
        begin_atlas(term, sim)
    state = term._atlas_controls
    if state.detail is not None:
        _draw_settlement_detail(term, sim, state)
        return
    if not hasattr(term, '_atlas_art'):
        term._atlas_art = AtlasArt(pg)
    from .atlas_panel import present_chart
    present_chart(term, sim, state, term._atlas_art)

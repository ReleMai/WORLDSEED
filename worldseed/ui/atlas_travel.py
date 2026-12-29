"""Travel controls and overland ink on the existing exact terrain survey."""
from __future__ import annotations

from worldseed.entities.components import Vitals
from worldseed.sim.commands import HexTravelCommand
from worldseed.world.hex_grid import VERTICES, at, containing, in_bounds
from .atlas_symbols import DARK, OUTLINE as GOLD, PANEL as INK, TEAL

HEX_ZOOM = 64


def stop_walk(term):
    """A held sprint must not resume when a gate or pursuer closes the map."""
    held = getattr(term,'_held_movement',None)
    if held is not None:
        held.clear()
        term._active_movement_key = None
        term._movement_next_repeat_ms = 0
        term._movement_redraw_pending = False
        term._free_movement_last_ms = 0


def _vertices(hexagon,view,rect):
    center = hexagon.center
    sx,sy = rect.width/view.span,rect.height/view.height
    return [(rect.x+round((center.x+dx+.5-view.left)*sx),
             rect.y+round((center.y+dy+.5-view.top)*sy)) for dx,dy in VERTICES]


def survey_grid(ui,state,rect):
    """Bake only the fine edges into the detached chart once per pan or zoom."""
    pg,view = ui.pg,state.snapshot
    layer = pg.Surface(rect.size,pg.SRCALPHA)
    bounds = layer.get_rect()
    opacity = max(20,min(66,round(6*rect.width/view.span)))
    for cell in in_bounds(view.left,view.top,view.span,view.height):
        pg.draw.lines(layer,(*INK,opacity),True,_vertices(cell,view,bounds))
    state.raster.blit(layer,(0,0))


def _heading(term,sim):
    from .atlas_map import pointer_cell
    point = pointer_cell(term)
    if point:
        origin = containing(sim.player_pos)
        destination = at(*point)
        if origin!=destination:
            return origin.toward(destination)


def _stroke(ui,view,rect,cell,color,width):
    points = _vertices(cell,view,rect)
    ui.pg.draw.lines(ui.screen,DARK,True,points,width+2)
    ui.pg.draw.lines(ui.screen,color,True,points,width)


def outlines(ui,sim,state,rect):
    """A town's actual marker identifies its central hex. Do not fill its fog."""
    view = state.snapshot
    if state.places:
        for marker in view.markers:
            if marker.kind in ('village','city') and not marker.z:
                _stroke(ui,view,rect,at(marker.x,marker.y),GOLD,1)
    if not state.travelling:
        return
    current = containing(sim.player_pos)
    # These six outlines show choices of direction. Passability is resolved
    # by the command against live, newly visible cells, never inferred here.
    for cell in current.neighbors():
        ui.pg.draw.lines(ui.screen,TEAL,True,_vertices(cell,view,rect),1)
    _stroke(ui,view,rect,current,(112,220,197),2)
    if not ui.term._atlas_dragging and (heading:=_heading(ui.term,sim)):
        _stroke(ui,view,rect,heading,GOLD,2)


def step(term,sim,state):
    """Only a released click in travel mode can commit an overland leg."""
    heading = _heading(term,sim)
    if not heading:
        state.detail_notice = 'You are here. Choose a neighboring hex or return to local view.'
        return False
    outcome = sim.execute(HexTravelCommand(sim.player_id,heading.q,heading.r)).travel
    state.selected = ''
    state.inspected = None
    state.center = (sim.player_pos.x,sim.player_pos.y)
    state.invalidate()
    state.detail_notice = outcome.message
    if outcome.stop=='danger':
        # See the local surroundings first, with normal turn-based controls.
        term._tactics_closed_turn = sim.turn
    live = getattr(term,'_live_panels',None)
    if outcome.steps and live:
        live.refresh()
    return outcome.local


def footer(ui,sim,state,foot,side):
    """Reuse the map's existing foot and sidebar. Preserve the terrain viewport."""
    x,y,w,h = side.x+4,foot.y+2,side.width-8,foot.height-4
    if state.travelling:
        width = w//2-2
        ui.button((x,y,width,h),'ESC','Back to atlas')
        ui.button((x+width+4,y,width,h),'ATLAS:local','Local view',active=True)
        v = sim.entities.get(sim.player_id,Vitals)
        supplies = f'Food {100-v.hunger}   Water {100-v.thirst}'
        hint = 'Click to travel one hex   ·   Zoom in for local view'
        if ui.small:
            hint = 'Click to travel one hex'
        return f'{supplies}     ·     {hint}'
    width = min(w,max(110,ui.font(15,True).size('Fast travel')[0]+28))
    ui.button((x+w-width,y,width,h),'ATLAS:travel','Fast travel',active=True)
    from .atlas_map import pointer_cell
    mx,my = state.center if ui.term._atlas_dragging else pointer_cell(ui.term) or state.center
    ui.label(f'{mx:,}, {my:,}',(x+(w-width)//2,foot.centery),14,TEAL,True,'center',w-width-6)


def contact_at(term):
    token = term._hit_token(term._last_mouse)
    if token and token.startswith('ATLAS_SPRITE:'):
        index = int(token.partition(':')[2])
        rows = term._atlas_controls.contacts
        if 0<=index<len(rows):
            return rows[index]

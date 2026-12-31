"""Front-facing examination plate. Illustration and hits use one transform."""
from dataclasses import replace
from worldseed.presentation.character_models import player_look
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.anatomy_plate import Brush, SCALE, plate
from worldseed.presentation.injury_marks import add_marks, grouped, position, priority, visible_marks
from .field_style import GOLD, RULE, tile

# Anatomical left appears on the viewer's right.
ZONES = {
    'head': (69,2,42,46), 'neck': (74,48,32,14),
    'chest': (60,62,60,49), 'abdomen': (60,111,60,72),
    'right_arm': (22,62,38,99), 'left_arm': (120,62,38,99),
    'right_hand': (10,161,34,40), 'left_hand': (136,161,34,40),
    'right_leg': (47,183,43,143), 'left_leg': (90,183,43,143),
    'right_foot': (37,326,48,27), 'left_foot': (95,326,48,27),
}


def injury_flags(wounds, internal):
    return {part:max(records,key=priority) for part,records in grouped(wounds,internal).items()}


def illustration(pg,state,internal,focus_part='',wound=None):
    look=replace(player_look(state),gear=(),uniform=None,pose=Pose())
    base=plate(pg,look,internal)
    b=Brush(pg)
    b.canvas.blit(base,(0,0))
    if focus_part in ZONES:
        box=pg.Rect(*(z*SCALE for z in ZONES[focus_part]))
        region=base.subsurface(box)
        mask=pg.mask.from_surface(region)
        tint=mask.to_surface(setcolor=(*GOLD,54),unsetcolor=(0,0,0,0))
        b.canvas.blit(tint,box)
        for contour in mask.connected_components(20):
            points=contour.outline()
            if len(points)>1:
                pg.draw.lines(b.canvas,GOLD,True,[(x+box.x,y+box.y) for x,y in points],3)
    add_marks(b,state.player_wounds,internal,wound)
    return b.canvas


def draw_chart(t, area, state, internal, selected, wound=None, targets=None):
    pg,draw=t.pg,t.pg.draw
    tile(t,area)
    for k in range(1,16):
        y=area.y+k*area.h//16
        for x,sign in ((area.left+7,1),(area.right-8,-1)):
            draw.line(t.screen,RULE,(x,y),(x+sign*(9 if k%2==0 else 4),y))
        if k%2==0:
            draw.line(t.screen,(27,50,52),(area.left+18,y),(area.right-18,y))
    scale=max(.01,min((area.w-12)/180,(area.h-10)/360))
    origin=(area.centerx-round(scale*90),area.centery-round(scale*180))
    hover=''
    for part,(x,y,w,h) in ZONES.items():
        box=pg.Rect(origin[0]+round(x*scale),origin[1]+round(y*scale),
                    round((x+w)*scale)-round(x*scale),round((y+h)*scale)-round(y*scale))
        t._ui_target(box,'UI_ACTION:part:'+part)
        if box.collidepoint(t._last_mouse):
            hover=part
    token=t._hit_token(t._last_mouse) or ''
    if token.startswith('UI_ACTION:part:'):
        hover=token.split(':')[-1]
    # Hover changes only the highlight. Never replace the plate with the
    # clothed equipment portrait, whose posture and hit regions differ.
    focus_index=0
    if targets is not None:
        for part, records in grouped(state.player_wounds, internal).items():
            for i, record in reversed(list(enumerate(visible_marks(records, wound)))):
                if record is wound:
                    focus_index=i
                x,y=position(part,record,i,internal)
                size=max(9,round(scale*12))
                marker=pg.Rect(0,0,size,size)
                marker.center=origin[0]+round((90+x)*scale),origin[1]+round(y*scale)
                key=f'mark:{part}:{i}'
                targets[key]=record
                t._ui_target(marker,'UI_ACTION:'+key)
                if marker.collidepoint(t._last_mouse):
                    hover=part
    canvas=illustration(pg,state,internal,hover or selected,wound)
    mount(t,area,canvas)
    t._wound_zoom=None
    if wound and selected in ZONES:
        from worldseed.presentation.injury_marks import internal_injury
        if not internal or internal_injury(wound):
            x,y=position(selected,wound,focus_index,internal)
            sample=pg.Rect(0,0,42*SCALE,42*SCALE)
            sample.center=((x+90)*SCALE,y*SCALE)
            sample.clamp_ip(canvas.get_rect())
            t._wound_zoom=pg.transform.smoothscale(canvas.subsurface(sample).copy(),(90,90))
    return hover


def mount(t,area,canvas):
    pg=t.pg
    center=area.center
    scale=max(.01,min((area.w-12)/180,(area.h-10)/360))
    origin=(area.centerx-round(scale*90),area.centery-round(scale*180))
    size=round(180*scale),round(360*scale)
    pg.draw.ellipse(t.screen,(8,22,27),(center[0]-round(51*scale),origin[1]+round(343*scale),
                                        round(102*scale),round(11*scale)))
    t.screen.blit(pg.transform.smoothscale(canvas,size),origin)

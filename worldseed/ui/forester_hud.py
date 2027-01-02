"""Forester rails. The player, time and weather are read from the displayed world."""
from .field_style import ART, CREAM, GOLD, face, diamond
from .gpu_hud import vital_bars, _location_or_sight
from .layout import field_viewport, field_docks
from worldseed.systems.progression import summary

MUTED = (194, 207, 184)
BRASS = (173, 131, 78)
DEEP = (19, 34, 27)
DANGER = (255, 159, 119)


def viewport(owner):
    return owner.pg.Rect(field_viewport(*owner.screen.get_size()))


def split(rect, left, right, count=100):
    r = rect.copy()
    r.left = rect.left + rect.w * left // count
    r.width = rect.left + rect.w * right // count - r.left
    return r


def label(owner, box, value, size, color=CREAM, *, title=False, left=False, stroke=False):
    font = face(owner, max(10, int(size)), display=title, bold=stroke)
    value = owner._fit_ui_text(str(value), font, max(1, box.w-4))
    ink = font.render(value, True, color)
    dest = ink.get_rect(center=box.center)
    if left:
        dest.x = box.x+2
    if stroke:
        shade = font.render(value, True, (30, 19, 11))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1)):
            owner.screen.blit(shade, dest.move(dx, dy))
    owner.screen.blit(ink, dest)


def bar_line(owner, x, rect):
    pg, screen = owner.pg, owner.screen
    y = rect.centery
    pg.draw.line(screen, (15, 23, 16), (x-1, rect.top), (x-1, rect.bottom), 3)
    pg.draw.line(screen, BRASS, (x, rect.top), (x, rect.bottom))
    diamond(pg, screen, x, y, 4, BRASS)
    diamond(pg, screen, x, y, 2, GOLD)


def art(owner, source, size):
    pg = owner.pg
    if not hasattr(owner, '_forester_sheet'):
        owner._forester_sheet = pg.image.load(str(ART/'sprites/ui/forester_hud.png'))
        owner._forester_parts = {}
    cache = owner._forester_parts
    key = source, size
    if key not in cache:
        if len(cache) >= 128:
            cache.clear()
        cache[key] = pg.transform.scale(owner._forester_sheet.subsurface(source), size)
    return cache[key]


def _band(owner, rect, *, corner=None):
    """Stretch only the straight runs, leaving all four corner fittings intact."""
    corner = corner or min(29, max(10, rect.h//4), rect.w//3)
    for a, w, x, width in ((7,20,0,corner), (27,224,corner,rect.w-2*corner),
                           (251,20,rect.w-corner,corner)):
        for b, h, y, height in ((93,20,0,corner), (113,25,corner,rect.h-2*corner),
                                (138,20,rect.h-corner,corner)):
            if a == 27 and b == 113:
                continue  # The solid lining covers the entire centre.
            owner.screen.blit(art(owner,(a,b,w,h),(width,height)), (rect.x+x,rect.y+y))
    inside = rect.inflate(-corner, -corner)
    owner.pg.draw.rect(owner.screen, DEEP, inside)
    inner = inside.inflate(0,-4)
    owner.pg.draw.rect(owner.screen, (30, 51, 40), inner)
    return inner


def _vitals(owner, area, vitals):
    for i, bar in enumerate(vital_bars(vitals)):
        box = split(area,i,i+1,4).inflate(-max(3,area.w//65),0)
        h = min(42, box.h-2, max(20, box.w//4))
        cap = min(h+5, box.w//4)
        right = int(h*.39)
        x, y, sy = box.x, box.centery-h//2, (4,25,45,66)[i]
        # Keep PixelLab's icon and bevel. Fill only the inner track.
        track = box.w-cap-right
        for sx, sw, dest, width in ((95,21,0,cap),(115,7,cap,6),
                                    (251,9,cap+6,track-6),(262,8,cap+track,right)):
            if width > 0:
                owner.screen.blit(art(owner,(sx,sy,sw,18),(width,h)), (x+dest,y))
        bar_box = owner.pg.Rect(x+cap+5, y+h//4, max(1,track-5), h-2*(h//4))
        fill = bar_box.copy()
        fill.w = round(bar_box.w*bar.fraction)
        owner.screen.fill((20,31,24), bar_box)
        if fill.w:
            color = ((176,52,55),(92,152,70),(200,127,54),(54,126,178))[i]
            owner.screen.fill(color, fill)
            owner.screen.fill(tuple(v+38 for v in color), (fill.x,fill.y,fill.w,max(1,h//14)))
            owner.screen.fill(tuple(v*2//3 for v in color), (fill.x,fill.bottom-2,fill.w,2))
        if bar.warning:
            owner.pg.draw.rect(owner.screen,DANGER,bar_box.inflate(2,2),1)
        numbers = bar.label.split()[-1]
        font_size = min(19, max(11,h//2), max(10, (bar_box.w-1)*17//max(1,face(owner,17,bold=True).size(numbers)[0])))
        label(owner,bar_box.inflate(8,6),numbers,font_size,stroke=True)
        owner._hud_tooltips.append((box, bar.label + (' · '+bar.warning if bar.warning else ''), bar.detail))


def _identity(owner, box, state):
    from worldseed.presentation.character_models import player_look
    from worldseed.presentation.conversation_art import conversation_portrait
    s = min(86, box.h+10, box.w//2)
    x, y = box.x+2, box.centery-s//2
    owner._pointer_targets.append((owner.pg.Rect(x,y,s,s),"RAIL:sheet"))
    owner.screen.blit(art(owner,(8,2,80,82),(s,s)), (x,y))
    d = round(s*.72)
    image = owner.pg.transform.smoothscale(conversation_portrait(player_look(state),128),(d,d))
    mask = owner.pg.Surface((d,d),owner.pg.SRCALPHA)
    owner.pg.draw.circle(mask,(255,255,255,255),(d//2,d//2),d//2)
    mask.blit(image,(0,0),special_flags=owner.pg.BLEND_RGBA_MULT)
    owner.screen.blit(mask,(x+(s-d)//2,y+(s-d)//2))
    info = summary(state)
    text = box.copy()
    text.left = x+s+max(2,box.w//24)
    text.width = box.right-text.left-3
    text.h //= 2
    label(owner,text,state.player_name,min(24,max(12,box.w//9)),title=True,left=True)
    text.y += text.h
    label(owner,text,('Level ' if text.w>=70 else 'Lv ')+str(info.level),min(17,max(12,box.w//12)),GOLD,left=True)
    owner._hud_tooltips.append((box,state.player_name,f'Level {info.level} · {info.xp} / {info.needed} XP'))


def _clock(owner, box, combat):
    state = owner.read_time_controls()
    paused = state['paused'] or state.get('held',False) or combat
    pg = owner.pg
    for i, token in enumerate(('pause','1','2','3')):
        hit = split(box,i,i+1,4).inflate(-2,0)
        btn = hit.inflate(0,-max(2,hit.h//4))
        chosen = paused if not i else (not paused and state['speed']==i)
        if chosen or hit.collidepoint(owner._last_mouse):
            pg.draw.rect(owner.screen,(76,63,37),btn)
            pg.draw.rect(owner.screen,BRASS,btn,2 if chosen else 1)
        cx,cy = btn.center
        color = GOLD if chosen else CREAM
        if not i:
            if combat:
                for sign in [-1,1]:
                    pg.draw.line(owner.screen,DANGER,(cx-6,cy+sign*6),(cx+6,cy-sign*6),3)
            elif paused:
                pg.draw.polygon(owner.screen,color,[(cx-5,cy-7),(cx+6,cy),(cx-5,cy+7)])
            else:
                for dx in (-5,2):
                    pg.draw.rect(owner.screen,color,(cx+dx,cy-6,3,13))
            title = 'Combat' if combat else 'Resume' if paused else 'Pause'
            hint = 'Act to advance combat.' if combat else 'Space · Pause or resume'
        else:
            title = ('1×','4×','8×')[i-1]
            label(owner,btn,title,min(20,max(12,btn.width//2)),color)
            hint = 'Set realtime speed to '+title
        if owner._input_mode == 'world':
            owner._pointer_targets.append((hit,'UI_TIME:'+token))
        owner._hud_tooltips.append((hit,title,hint))

def _conditions(owner, box, sim, place, weather, combat, vitals):
    from .temperature import display_temperature
    from .atlas_symbols import glyph
    player = sim.interiors.player_presence()
    date = sim.clock.label()
    trespass = False
    if player:
        from worldseed.systems.illumination import indoor_light, indoor_sources, light_description, interior_ambient
        plan = sim.interiors.current_plan()
        floor = getattr(plan,'floor_index',0)+1
        room = next((r.name for r in plan.rooms if r.rect.x <= player.x < r.rect.x+r.rect.w
                     and r.rect.y <= player.y < r.rect.y+r.rect.h),'Passage')
        minute = getattr(sim.clock,'minute',720)
        ambient = interior_ambient(getattr(sim,'environment',None),minute,plan)
        level = indoor_light(plan,player.x,player.y,minute,ambient_light=ambient,sources=indoor_sources(plan,sim))
        place = room
        location = f'{plan.name} · Floor {floor} · {light_description(level)}'
        trespass = getattr(sim.state,'player_trespass_property_id','') == getattr(plan,'building_id',None)
        weather = {}
    else:
        p = sim.player_pos
        location = f'{p.x}, {p.y}, z{p.z}'
    degree = display_temperature(weather['temp_c']) if 'temp_c' in weather else ''
    kind = weather.get('kind','clear')
    notice = ''
    if vitals.hp <= 0:
        notice = 'Incapacitated'
    elif getattr(vitals,'blood',100) < 50:
        notice = 'Low blood'
    elif not 20 <= getattr(vitals,'body_temp',50) <= 85:
        notice = 'Critical temperature'
    elif getattr(sim.state, 'player_infections', None):
        notice = 'Infection'
    elif combat:
        notice = 'Combat paused'
    elif trespass:
        notice = 'Trespassing'
    top = box.inflate(-max(4,box.w//10),0)
    top.h //= 2
    if not player and not notice and sim.state.player_hunting_stance == 'stalk' and top.w >= 105:
        _location_or_sight(owner,sim,top.x,top.centery-owner.small_font.get_height()//2,top.w,top.h)
    else:
        if weather and top.w>130 and not notice:
            icon = glyph(owner.pg, kind, GOLD, min(25,top.h))
            owner.screen.blit(icon,icon.get_rect(midleft=top.midleft))
            top.x += icon.get_width()+6
            top.w -= icon.get_width()+6
        label(owner,top,notice or place,min(21,max(12,box.w//12)),DANGER if notice else CREAM,title=True,left=True)
    lower = box.inflate(-max(4,box.w//10),0)
    lower.y += lower.h//2
    lower.h //= 2
    date_text,_,time = date.rpartition(', ')
    time = time or date
    short = date_text if box.w>=240 else date_text.partition(' ')[2]
    climate = (' · '+degree) if degree else ''
    desc = short+' · '+time+climate if box.w>=186 and short else time+climate
    if owner.read_time_controls()['paused'] and not combat:
        desc = 'Paused · Space to resume' if lower.w >= 180 else 'Paused · Space'
        label(owner,lower,desc,min(15,max(10,box.w//15)),GOLD,left=True)
    else:
        label(owner,lower,desc,min(16,max(12,box.w//14)),left=True)
    detail = f'{date} · {location}'
    if weather:
        detail += f" · {kind.title()} {degree} · Ground {weather.get('wetness',0)}% wet"
    owner._hud_tooltips.append((box,place,detail))


def draw(owner, sim, vitals, message, place, weather, *, equipment=None):
    from .field_controls import draw_controls
    owner._forester_hud = True
    owner._activity_footer_context = None
    bounds = owner.screen.get_rect()
    status, place_box, log, menus, stances = map(owner.pg.Rect, field_docks(*bounds.size))
    owner._field_regions = [status, place_box, menus, stances]
    top = _band(owner,status)
    right = _band(owner,place_box)
    combat = getattr(sim, "combat_active", lambda: False)()
    first_control = len(owner._pointer_targets)
    _vitals(owner,split(top,20,100),vitals)
    _identity(owner,split(top,0,20),sim.state)
    _conditions(owner,split(right,0,56),sim,place,weather,combat,vitals)
    _clock(owner,split(right,56,100),combat)
    if sim.interiors.player_presence() and getattr(sim.interiors.current_plan(),"function","")=="prison":
        from worldseed.systems.custody import active
        left = max((d["sentence"] - sim.clock.minute for d in active(sim) if "player" in d["captives"]), default=0)
        if left > 0:
            timer = owner.pg.Rect(place_box.right-208,place_box.bottom+3,208,27)
            owner.screen.fill(DEEP,timer)
            label(owner,timer,f"Sentence  ·  {left//60}h {left%60:02d}m left",15,GOLD)
    for box, stop in ((top,20),(right,56)):
        bar_line(owner,split(box,0,stop).right,box.inflate(0,-6))
    draw_controls(owner,log,_band(owner,menus),_band(owner,stances),sim,message,equipment)
    chart = getattr(owner, "_atlas_controls", None)
    if chart and chart.pin and getattr(owner, "_atlas_owner", None) == id(sim.state):
        from .atlas_panel import _distance
        bearing = "Head outside" if sim.interiors.player_presence() else _distance(sim.player_pos, chart.pin)
        caption = f"{chart.pin_label or 'Map pin'}  ·  {bearing}"
        box = owner.pg.Rect(0, 0, min(320,bounds.w-16), 29)
        box.midtop = (bounds.centerx, max(place_box.bottom,status.bottom)+5)
        owner.pg.draw.rect(owner.screen, DEEP, box, border_radius=4)
        owner.pg.draw.rect(owner.screen, BRASS, box, 1, border_radius=4)
        label(owner,box,caption,16,GOLD)
        owner._hud_tooltips.append((box,caption,"Open Map to find, replace or clear this pin."))
    if owner._input_mode=='world' and not combat:
        from .portrait_rail import draw as draw_rail
        draw_rail(owner,sim,vitals,status,place_box)
    if owner._input_mode == 'world' and (live := getattr(owner, '_live_panels', None)):
        # Keep only actual HUD targets. Earlier targets may be world objects.
        live.field_buttons = tuple(owner._pointer_targets[first_control:])
    owner._hud_tooltip_bounds = bounds
    if getattr(owner, '_pickups', None) and not getattr(owner, '_ui_gpu', None):
        from .pickup_notice import draw_software
        draw_software(owner, sim.registry)

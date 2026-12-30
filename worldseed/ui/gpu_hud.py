"""GPU gameplay HUD and a small, observational controls window.

The backend owns presentation and events; these helpers never dispatch player
commands. Toolbar regions keep the shared router's existing command tokens.
"""
from __future__ import annotations

from dataclasses import dataclass

from worldseed.entities.components import Inventory
from worldseed.systems.food import CRITICAL_RESERVE_MAX, REST_RESERVE_MINIMUM
from worldseed.ui.presentation_style import draw_floating_panel_frame
from worldseed.ui.router import DIRECTIONS, HUD_BUTTONS, classify_key
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.field_style import face, tile, jewel_track, meter_emblem, GOLD, CREAM, INK, RULE
from worldseed.ui.terminal import pause_realtime_callback


@dataclass(frozen=True, slots=True)
class VitalBar:
    key: str
    label: str
    fraction: float
    color: tuple[int, int, int]
    detail: str
    warning: str = ''
    action: str = ''


def _reserve(key, label, deficit, color, action):
    remaining = 100 - max(0, min(100, int(deficit)))
    # The meter falls as the underlying hunger or thirst value rises.
    if remaining <= CRITICAL_RESERVE_MAX:
        warning = 'DANGER'
        effect = 'You lose HP each hour.'
    elif remaining < REST_RESERVE_MINIMUM:
        warning = 'LOW'
        effect = f'Rest cannot restore HP below {REST_RESERVE_MINIMUM}.'
    else:
        warning = ''
        effect = f'Keep at least {REST_RESERVE_MINIMUM} to heal during rest.'
    return VitalBar(key, f'{label} reserve {remaining}/100', remaining / 100., color,
                    f'{effect} {action}', warning, action)


def vital_bars(vitals) -> tuple[VitalBar, ...]:
    """Read simulation values; hunger/thirst fills show remaining reserves."""
    hp = max(0, int(vitals.hp)); maximum = max(1, int(vitals.max_hp))
    stamina = max(0, min(100, int(vitals.stamina)))
    return (
        VitalBar('health', f'Health {hp}/{maximum}', min(1., hp / maximum),
                 (220, 83, 71), 'Health; empty means incapacitated'),
        VitalBar('stamina', f'Stamina {stamina}/100', stamina / 100.,
                 (103, 183, 118), 'Stamina available for movement and effort'),
        _reserve('hunger', 'Food', vitals.hunger, (224, 166, 67), 'E · Choose food to eat'),
        _reserve('thirst', 'Water', vitals.thirst, (78, 166, 197), 'Enter > Survival > Drink'),
    )


def _text(owner, text, point, *, color=None, width=None, font=None):
    font = font or owner.small_font
    if width is not None:
        text = owner._fit_ui_text(str(text), font, max(1, int(width)))
    owner.screen.blit(font.render(str(text), True, color or owner._theme['text']), point)


def _icon(owner, key, rect):
    from worldseed.ui.gpu_control_art import load_icon
    size = max(1, min(54, rect.width - 6, rect.height - 6))
    cache = getattr(owner, '_gpu_control_art_cache', None)
    if cache is None:
        cache = owner._gpu_control_art_cache = {}
    cache_key = (key, size)
    if cache_key not in cache:
        if len(cache) >= 64:
            cache.clear()
        cache[cache_key] = load_icon(owner.pg, key, size)
    surface = cache[cache_key]
    owner.screen.blit(surface, surface.get_rect(center=rect.center))


def _meter_caption(owner, meter, x, y, width):
    """Keep urgency and the remaining amount readable even at minimum width."""
    font = owner.small_font
    label, warning = meter.label, meter.warning
    color = owner._theme['danger' if warning == 'DANGER' else 'accent']
    if meter.action:
        if font.size(label + ' ' + warning)[0] > width:
            name = label.split()[0]
            label = f'{name} {round(meter.fraction * 100)}%'
            if not warning and font.size(label + ' left')[0] <= width:
                label += ' left'
        if warning and font.size(label + ' ' + warning)[0] > width:
            warning = '!!' if warning == 'DANGER' else '!'
    if warning:
        warning_width = font.size(warning)[0]
        _text(owner, warning, (x + width - warning_width, y), color=color)
        width -= warning_width + 4
    if width>=165 and not warning:
        title,value=label.rsplit(' ',1)
        _text(owner,title,(x,y),width=width-65,font=face(owner,15,bold=True))
        _text(owner,value,(x+width-font.size(value)[0],y),color=CREAM)
    else:
        _text(owner, label, (x, y), width=width)
    return label


def _empty_pack_hint(owner, sim, x, y, width, line):
    """Offer starting controls without searching the world for resources."""
    if (owner._input_mode != 'world' or getattr(owner, '_combat_targeting', False)
            or getattr(sim.state, 'prepared_meals', None)
            or 'player' in getattr(sim.state, 'interior_actors', {})):
        return
    entities = getattr(sim, 'entities', None)
    pack = entities.try_get(sim.player_id, Inventory) if entities else None
    if pack is None or pack.items:
        return
    hints = ('Right-click to gather', 'Enter · Survival & work')
    if all(owner.small_font.size(text)[0] <= width for text in hints):
        _text(owner, hints[0], (x, y), color=owner._theme['accent'])
        _text(owner, hints[1], (x, y + line), color=owner._theme['muted'])
        return line * 2


def _outdoor_conditions(owner, x, y, width, line):
    """Use the displayed scene's conditions, even when game time is paused."""
    snapshot = getattr(owner, '_snapshot', None)
    weather = dict(getattr(snapshot, 'weather', ()))
    if 'temp_c' not in weather:
        return 0
    from .atlas_relief import WEATHER_COLORS
    from .atlas_symbols import glyph
    kind = weather.get('kind', 'clear')
    from worldseed.ui.temperature import display_temperature
    title = f"{kind.title()} {display_temperature(weather['temp_c'])}"
    snow = weather.get("snow_depth",0)
    soil = f"Snow {snow} cm" if snow else f"Ground {weather.get('wetness', 0)}% wet"
    label = f'{title} · {soil}'
    size = min(line, 20)
    space = width - size - 5
    if owner.small_font.size(label)[0] > space:
        label = title
    if owner.small_font.size(label)[0] > space:
        return 0
    color = WEATHER_COLORS.get(kind, owner._theme['muted'])
    owner.screen.blit(glyph(owner.pg, kind, color, size), (x, y))
    _text(owner, label, (x + size + 5, y), width=space, color=owner._theme['muted'])
    detail = (f"{soil}. Wind {weather.get('wind_speed', 0)}%. Fog {weather.get('fog', 0)}%. "
              "Open the world map to compare conditions across explored land.")
    owner._hud_tooltips.append((owner.pg.Rect(x, y, width, line), title, detail))
    return line


def _location_or_sight(owner, sim, x, y, width, line):
    """Reuse the coordinates row in quiet stances. Never identify hidden NPCs."""
    coords = f'{sim.player_pos.x}, {sim.player_pos.y}, {sim.player_pos.z}'
    status = getattr(getattr(sim, 'stealth', None), 'status', None)
    if getattr(sim.state, 'player_hunting_stance', '') != 'stalk' or not status:
        _text(owner, coords, (x, y), width=width, color=owner._theme['muted'])
        return
    view = status(sim.player_pos, sim.clock.minute)
    count = len(view['seen_by'])
    tone = (255, 160, 115) if count else (126, 219, 190)
    label = f'Spotted ×{count}' if count else 'Hidden'
    light = view['light_label']
    full = f'{label} · {light}'
    pg, screen = owner.pg, owner.screen
    mid = y + owner.small_font.get_height() // 2
    pg.draw.lines(screen, tone, True, [(x, mid),(x+4,mid-4),(x+9,mid-4),
                                      (x+14,mid),(x+9,mid+4),(x+4,mid+4)], 1)
    if count:
        pg.draw.circle(screen, tone, (x+7,mid), 2)
    else:
        pg.draw.line(screen, tone, (x+1,mid+6), (x+13,mid-6), 2)
    text = full if owner.small_font.size(full)[0] <= width-21 else label
    _text(owner, text, (x+21,y), width=max(1,width-21), color=tone)
    from worldseed.systems.talents import effective
    skill = effective(sim.state, 'stealth')
    detail = (f"Stealth {skill} · Gear {view['gear_bonus']:+d}% · Cover up to {view['cover']}%. "
              f"Noise can still draw attention. Position {coords}.")
    owner._hud_tooltips.append((pg.Rect(x, y, width, line), full, detail))


def draw_hud(owner, rect, sim, vitals):
    """Draw metadata, visible bars and shared command buttons within sidebar."""
    pg = owner.pg; screen = owner.screen; colors = owner._theme
    old_clip = screen.get_clip(); screen.set_clip(rect.clip(old_clip))
    pg.draw.rect(screen, colors['panel'], rect, border_radius=7)
    pg.draw.rect(screen, colors['edge'], rect, 1, border_radius=7)
    line = owner.small_font.get_height() + 5
    margin = min(10, max(3, rect.width // 14))
    x = rect.x + margin; usable = max(1, rect.width - margin * 2)
    y = rect.y + 9
    owner._pack_view = None
    clock = sim.clock.label()
    if owner.small_font.size(clock)[0] > usable:
        # The hour and minute belong at the end of even the shortest date.
        date, _, time = clock.rpartition(', ')
        if date:
            clock = ' '.join(part[:3] if part.isalpha() else part for part in date.split()) + ' ' + time
            if owner.small_font.size(clock)[0] > usable:
                clock = time
    from .experience_hud import draw_identity
    roomy = rect.width >= 210 and rect.h >= 520
    if roomy:
        from worldseed.presentation.character_models import player_look
        from worldseed.presentation.conversation_art import field_portrait
        portrait=field_portrait(player_look(sim.state))
        medal = pg.Rect(x,y,58,58)
        pg.draw.rect(screen,INK,medal,border_radius=10)
        screen.blit(portrait,medal.topleft)
        pg.draw.rect(screen,colors['accent'],medal,1,border_radius=10)
        draw_identity(owner, sim.state, x+68, y, usable-68, face(owner,18,display=True))
        _text(owner, clock, (x+68,y+23), width=usable-68,color=GOLD)
        _location_or_sight(owner, sim, x+68, y+41, usable-68, line)
        y += 67
    else:
        draw_identity(owner, sim.state, x, y, usable, owner.small_font)
        y += line
        _text(owner,clock,(x,y),width=usable); y+=line
        _location_or_sight(owner, sim, x, y, usable, line)
        y+=line
    time_rect = pg.Rect(x, y, usable, 46 if roomy else 39)
    y += time_rect.height + (13 if roomy else 4)
    meter_h = max(25, min(52, (rect.height - (y - rect.y) - 309) // 4))
    if not roomy: meter_h=max(25,min(36,(rect.h-(y-rect.y)-188)//4))
    meters=vital_bars(vitals)
    for meter in meters:
        pad = 34 if roomy else 0
        if roomy:
            meter_emblem(pg,screen,meter.key,x+14,y+16,meter.color)
        caption = _meter_caption(owner,meter,x+pad,y,usable-pad)
        track = pg.Rect(x+pad, y+owner.small_font.get_height()+2, usable-pad, max(5,min(14,meter_h-22)))
        jewel_track(owner,track,meter)
        owner._hud_tooltips.append((pg.Rect(x,y,usable,track.bottom-y), caption,meter.detail))
        y+=meter_h
    # Leave a scrollable pack row at 720p. Expand to labelled controls
    # once there is enough room for both gear and the command grid.
    if rect.height>=875 and rect.w>=256:
        tool_height = min(455, rect.height-495)
    else:
        tool_height = 227 if roomy and rect.height>=700 else 191
    top = max(y+5, rect.bottom-tool_height)
    controls = pg.Rect(rect.x, top, rect.width, max(1,rect.bottom-top))
    combat = getattr(sim, 'combat_active', lambda: False)()
    temperature = getattr(vitals, 'body_temp', 50)
    if abs(temperature - 50) >= 5 and y + line <= controls.top:
        critical = temperature < 20 or temperature > 85
        label = ('Cold' if temperature < 50 else 'Hot') + f' · Body {temperature}/100'
        if owner.small_font.size(label)[0] > usable:
            label = f'Body {temperature}/100'
        _text(owner, label, (x, y), width=usable, color=colors['danger' if critical else 'accent'])
        y += line
    wetness = getattr(vitals, "wetness", 0)
    if wetness and y + line <= controls.top:
        label = f"{'Soaked' if wetness >= 70 else 'Wet'} {wetness}%"
        warning = wetness >= 50 and temperature < 40
        detail = ("Get under cover and dry near a fire. Cold, wet clothing raises "
                  "respiratory illness risk around infected residents.")
        if warning and owner.small_font.size(label + " · Seek warmth")[0] <= usable:
            label += " · Seek warmth"
        _text(owner, label, (x, y), width=usable, color=colors['danger' if warning else 'accent'])
        owner._hud_tooltips.append((pg.Rect(x, y, usable, line), label, detail))
        y += line
    # Never displace emergency actions or the empty-pack controls.
    if not combat and y + line * (1 + sum(bool(m.warning) for m in meters)) <= controls.top:
        y += _outdoor_conditions(owner, x, y, usable, line)
    if not combat and y + line * 2 <= controls.top and vitals.hp == vitals.max_hp and not any(m.warning for m in meters):
        y += _empty_pack_hint(owner, sim, x, y, usable, line) or 0
    for meter in meters:
        if meter.warning and y + line <= controls.top and owner.small_font.size(meter.action)[0] <= usable:
            _text(owner, meter.action, (x, y), width=usable, color=colors['muted'])
            y += line
    if roomy and controls.top-y>=80 and hasattr(sim,'registry'):
        from worldseed.ui.field_style import equipment_strip
        equipment_strip(owner,pg.Rect(x,y+8,usable,controls.top-y-18),sim)
    toolbar = draw_actions(owner, controls, str(getattr(sim.state, 'player_hunting_stance', 'normal')))
    # Append targets after the established action/stance regions; the time row
    # reads the session driver and emits tokens through the shared app router.
    draw_time_controls(owner, time_rect, combat=combat)
    owner._hud_tooltip_bounds = rect.copy()
    screen.set_clip(old_clip)
    return toolbar


def draw_time_controls(owner, rect, *, combat=False):
    """Show actual session pause/speed without advancing or changing its clock."""
    pg = owner.pg; colors = owner._theme; screen = owner.screen
    state = owner.read_time_controls()
    from worldseed.sim.realtime import PACE
    speed = max(1, min(3, state['speed']))
    paused = state['paused'] or state.get('held', False) or combat
    if combat:
        # Hostile intent stops realtime independently of the Space toggle.
        status = 'Combat · Act to advance'
        if owner.small_font.size(status)[0] > rect.width:
            status = 'Combat · Act'
        if state['paused']:
            status = 'Combat paused'
    else:
        status = f'{"Paused" if paused else "Running"} · {PACE[speed]}×'
        if owner.small_font.size('TIME  ' + status)[0] <= rect.width:
            status = 'TIME  ' + status
    _text(owner, status, (rect.x, rect.y), width=rect.width, color=colors['accent' if combat else 'muted'])
    gap = 3; top = rect.y + owner.small_font.get_height() + 2
    width = max(1, (rect.width - gap * 3) // 4)
    toggle = 'Tactics' if combat else 'Resume' if state['paused'] else 'Pause'
    for index, (label, token) in enumerate(((toggle, 'pause'), ('1×', '1'),
                                          ('4×', '2'), ('8×', '3'))):
        box = pg.Rect(rect.x + index * (width + gap), top, width,
                      max(1, rect.bottom - top)).clip(rect)
        chosen = state['paused'] if token == 'pause' else not paused and speed == int(token)
        tile(owner,box,chosen,hover=box.collidepoint(owner._last_mouse),raised=True)
        if token == 'pause' and owner.small_font.size(label)[0] > box.width - 4:
            # The Roman numeral two is missing in some Windows HUD fonts.
            cx, cy = box.center
            if combat:
                for dx in (-4,4):
                    pg.draw.line(screen,colors['text'],(cx-dx,cy+5),(cx+dx,cy-5),2)
            elif state['paused']:
                pg.draw.polygon(screen, colors['text'], ((cx-3,cy-5), (cx+5,cy), (cx-3,cy+5)))
            else:
                for dx in (-4, 2):
                    pg.draw.rect(screen, colors['text'], (cx+dx, cy-5, 3, 10))
        else:
            text = owner.small_font.render(owner._fit_ui_text(label, owner.small_font,
                                                max(1, box.width - 4)), True, colors['text'])
            screen.blit(text, text.get_rect(center=box.center))
        if owner._input_mode == 'world':
            owner._pointer_targets.append((box, 'UI_TIME:' + token))
        if token == 'pause':
            detail = 'Combat waits for each action. Enter or Space opens tactics.' if combat else 'Toggle pause [Space]'
        else:
            detail = f'Set {label} speed for realtime play' if combat else f'Run world time at {label} speed'
        owner._hud_tooltips.append((box, label, detail))


def _groups(owner,bar,stance):
    """Keep actions in the same order as the keyboard and compact strips."""
    pg,s = owner.pg,owner.screen
    gap = 5
    width = (bar.w-2*gap)//3
    row = (bar.h-65)//3
    for i,(name,token) in enumerate(HUD_BUTTONS):
        section,col = divmod(i,3)
        top = bar.top + section*row
        if col==0:
            title = ('Traveler','Fieldwork','Journey')[section]
            _text(owner,title,(bar.x+2,top),width=105,color=GOLD,font=face(owner,15,display=True))
            pg.draw.line(s,RULE,(bar.x+103,top+11),(bar.right-5,top+11))
            pg.draw.circle(s,GOLD,(bar.right-5,top+11),2)
        box = pg.Rect(bar.x+col*(width+gap),top+22,width,row-28)
        hover = box.collidepoint(owner._last_mouse)
        pg.draw.rect(s,(41,81,77) if hover else (17,43,46),box,border_radius=7)
        pg.draw.rect(s,GOLD if hover else RULE,box,1,border_radius=7)
        pg.draw.line(s,(212,161,83) if hover else (50,83,82),
                     (box.left+7,box.y+2),(box.right-8,box.y+2))
        caption = 'Pack & Gear' if name=='Inventory' else name
        label = face(owner,12 if width<88 else 13).render(caption,True,GOLD if hover else CREAM)
        if label.get_width()>width-3:
            label = face(owner,11).render(caption,True,CREAM)
        s.blit(label,label.get_rect(midbottom=(box.centerx,box.bottom-4)))
        icon = box.copy()
        icon.h -= 18
        _icon(owner,name.lower(),icon)
        owner._pointer_targets.append((box,token))
        owner._hud_tooltips.append((box,name,caption+f' [{_button_key(token)}]'))
    _draw_stances(owner,pg.Rect(bar.x,bar.bottom-60,bar.w,56),stance)


def draw_actions(owner, rect, stance='normal'):
    """Art controls retain canonical tokens and accessible tooltip labels."""
    pg = owner.pg; screen = owner.screen; colors = owner._theme
    margin = min(8, max(2, rect.width // 15))
    bar = rect.inflate(-2 * margin, -8)
    if bar.width < 1 or bar.height < 1:
        return bar
    old_clip = screen.get_clip(); screen.set_clip(bar.clip(old_clip))
    wide=bar.h>=345 and bar.w>=237
    if wide and owner._input_mode == 'world':
        _groups(owner,bar,stance)
        screen.set_clip(old_clip)
        return bar
    _text(owner, 'Field tools', (bar.x+3,bar.y+1),width=bar.width-69,color=GOLD,
          font=face(owner,15,display=True))
    if bar.w>180:pg.draw.line(screen,RULE,(bar.x+107,bar.y+12),(bar.right-72,bar.y+12))
    gap=4; inset=2; columns=2 if wide else 6
    button_w=max(1,(bar.width-2*inset-(columns-1)*gap)//columns)
    header=25
    stance_h=min(59,max(25,bar.height//3))
    rows=(len(HUD_BUTTONS)+columns)//columns  # Inventory spans two columns.
    button_h=max(1,min(66,(bar.height-header-stance_h-13)//rows-gap))
    buttons = HUD_BUTTONS if owner._input_mode == 'world' else (('Confirm', '\r'), ('Cancel', 'ESC'))
    for i, (name, token) in enumerate(buttons):
        cell = i + int(i > 0 and buttons is HUD_BUTTONS)
        span = 2 * button_w + gap if name=='Inventory' else button_w
        box = pg.Rect(bar.x + inset + (cell % columns) * (button_w + gap),
                      bar.y + header + (cell // columns) * (button_h + gap), span, button_h).clip(bar)
        if i == len(HUD_BUTTONS)-1:
            box.width = bar.right-inset-box.x
        hover = box.collidepoint(owner._last_mouse)
        tile(owner,box,hover=hover,raised=True)
        screen.set_clip(box.clip(old_clip))
        title = 'Inventory & Gear' if name=='Inventory' else name
        short = {'Inventory':'Pack + Gear','Crafting':'Craft'}.get(name, name)
        label = not wide and box.height>=49 and owner.small_font.size(short)[0]<=box.w-1
        icon_box = pg.Rect(box.x+3,box.y,40,box.height) if wide else box.copy()
        if label:icon_box.h-=16
        _icon(owner,name.lower(),icon_box)
        if wide:
            _text(owner,title,(box.x+45,box.centery-9),width=box.w-46,color=CREAM)
        elif label:
            caption=owner.small_font.render(short,True,CREAM)
            screen.blit(caption,caption.get_rect(midbottom=(box.centerx,box.bottom-1)))
        screen.set_clip(bar.clip(old_clip))
        owner._pointer_targets.append((box, token))
        key = _button_key(token)
        owner._hud_tooltips.append((box, name, title + f' [{key}]'))
    if owner._input_mode == 'world':
        y = bar.bottom - stance_h - 5
        pg.draw.line(screen, colors['edge'], (bar.x + 5, y - 4), (bar.right - 5, y - 4))
        _draw_stances(owner, pg.Rect(bar.x + inset, y, bar.width - inset * 2, stance_h), stance)
    screen.set_clip(old_clip)
    return bar


def _draw_stances(owner, rect, active):
    pg = owner.pg; screen = owner.screen; colors = owner._theme
    details = (('normal', 'Normal', 'Normal movement; fastest'),
               ('stalk', 'Sneak', 'Sneak · enables theft and lockpicking'),
               ('aggressive', 'Aggro', 'Aggressive stance; lockpicking and door bashing'))
    gap = 2; width = max(1, (rect.width - (len(details)-1) * gap) // len(details))
    for i, (key, name, detail) in enumerate(details):
        box = pg.Rect(rect.x + i * (width + gap), rect.y, width, rect.height).clip(rect)
        chosen = key == active
        tile(owner,box,chosen,hover=box.collidepoint(owner._last_mouse),raised=True)
        icon_box = pg.Rect(box.x, box.y, box.width, max(1, box.height - 15))
        old_clip = screen.get_clip(); screen.set_clip(box.clip(old_clip))
        _icon(owner, key, icon_box)
        label = name if box.width >= owner.small_font.size(name)[0] + 4 else name[0]
        surface = owner.small_font.render(label, True, colors['text'] if chosen else colors['muted'])
        screen.blit(surface, surface.get_rect(center=(box.centerx, box.bottom - 9)))
        screen.set_clip(old_clip)
        owner._pointer_targets.append((box, 'UI_STANCE:' + key))
        owner._hud_tooltips.append((box, name + ' movement', detail))
    owner._hud_stance_targets = owner._pointer_targets[-len(details):]


def _button_key(token):
    if token.startswith('UI_'):
        return 'Click'
    return {'\r': 'Enter', '\t': 'Tab', 'ESC': 'Esc'}.get(token,token.upper())


def keybinding_rows():
    """Read primary controls from the router; do not establish a second map."""
    rows = [('Movement', ' / '.join(key.upper() for key in DIRECTIONS if len(key) == 1) + ' / arrows')]
    rows.extend((('Actions', 'Enter'), ('World Console', 'Tab'),
                 ('Equip or lower', '1–8 or click slot'), ('Assign equipment', 'Right-click slot'),
                 ('Context actions', 'Right-click'), ('Inspect', 'Hold Ctrl'), ('World pause / resume', 'Space'),
                 ('World speed', 'HUD 1× / 4× / 8×')))
    rows.extend((label, _button_key(token)) for label, token in HUD_BUTTONS)
    for token, label, intent in (('e', 'Eat / review servings', 'direct_menu'),
                                  ('g', 'Harvest / mine', 'gather'), ('p', 'Pick up', 'pickup'),
                                  ('.', 'Wait 10 minutes', 'wait'), ('>', 'Descend', 'vertical'),
                                  ('<', 'Ascend', 'vertical')):
        if classify_key(token).kind == intent:
            rows.append((label, token.upper()))
    rows.extend((('Zoom', 'Wheel / + / -'), ('Screenshot', 'F12'),
                 ('Move controls window', 'Drag title'), ('Close controls', 'Esc / ?')))
    return tuple(rows)


class _HelpWindow:
    def __init__(self, owner):
        self.navigation = NavigationStack(RouteState('world', 'World'))
        self.navigation.push(RouteState('keybindings', 'Controls'))
        self.rect = None
        self.drag = None
        self.close_rect = None
        self.pause = pause_realtime_callback(owner)
        self.pause.__enter__()


def help_popup_open(owner):
    return getattr(owner, '_gpu_help_window', None) is not None


def _clear_movement(owner):
    owner._held_movement.clear(); owner._active_movement_key = None
    owner._movement_next_repeat_ms = 0
    owner._free_movement_last_ms = owner.pg.time.get_ticks()


def open_help_popup(owner):
    if help_popup_open(owner):
        return
    _clear_movement(owner)
    owner._gpu_help_window = _HelpWindow(owner)


def close_help_popup(owner):
    window = getattr(owner, '_gpu_help_window', None)
    if window is None:
        return
    window.navigation.back()
    owner._gpu_help_window = None
    window.pause.__exit__(None, None, None)
    _clear_movement(owner)


def _help_rect(owner, window):
    pg = owner.pg; bounds = owner.screen.get_rect()
    inset = min(12, min(bounds.width, bounds.height) // 12)
    bounds = bounds.inflate(-2 * inset, -2 * inset)
    width = min(500, max(1, bounds.width * 3 // 4))
    height = min(430, max(1, bounds.height * 4 // 5))
    if window.rect is None:
        window.rect = pg.Rect(0, 0, width, height)
        window.rect.center = bounds.center
    else:
        window.rect.size = (width, height)
    window.rect.clamp_ip(bounds)
    return window.rect


def draw_help_popup(owner):
    """Paint over the GPU world; no full-screen backdrop or hidden reads."""
    window = getattr(owner, '_gpu_help_window', None)
    if window is None:
        return
    pg = owner.pg; screen = owner.screen; colors = owner._theme
    rect = _help_rect(owner, window)
    old_clip = screen.get_clip(); screen.set_clip(rect.clip(old_clip))
    draw_floating_panel_frame(pg, screen, rect, colors)
    _text(owner, '?  CONTROLS', (rect.x + 13, rect.y + 12), color=colors['accent'], width=rect.width - 65)
    close = window.close_rect = pg.Rect(rect.right - 34, rect.y + 7, 26, 26)
    pg.draw.rect(screen, colors['panel'], close, border_radius=3)
    _text(owner, '×', (close.x + 6, close.y + 3))
    content = pg.Rect(rect.x + 14, rect.y + 53, max(1, rect.width - 28), max(1, rect.height - 88))
    row_h = owner.small_font.get_height() + 9
    capacity = max(1, content.height // row_h)
    rows = keybinding_rows(); route = window.navigation.current
    route.scroll = max(0, min(route.scroll, max(0, len(rows) - capacity)))
    screen.set_clip(content.clip(old_clip))
    left_width = min(220, content.width * 3 // 5)
    for i, (label, key) in enumerate(rows[route.scroll:route.scroll + capacity]):
        y = content.y + i * row_h
        if i % 2 == 0:
            pg.draw.rect(screen, (28, 34, 34), (content.x, y - 2, content.width, row_h))
        _text(owner, label, (content.x + 3, y), width=left_width - 8)
        _text(owner, key, (content.x + left_width, y), width=content.width - left_width - 3, color=colors['accent'])
    screen.set_clip(rect.clip(old_clip))
    _text(owner, 'Drag title · Wheel scrolls · Esc closes · Paused',
          (rect.x + 13, rect.bottom - 25), width=rect.width - 26, color=colors['muted'])
    if len(rows) > capacity:
        scrollbar = pg.Rect(rect.right - 9, content.y, 3, content.height)
        pg.draw.rect(screen, colors['edge'], scrollbar)
        thumb_h = max(12, scrollbar.height * capacity // len(rows))
        thumb_y = scrollbar.y + round((scrollbar.height - thumb_h) * route.scroll / max(1, len(rows) - capacity))
        pg.draw.rect(screen, colors['accent'], (scrollbar.x, thumb_y, 3, thumb_h))
    screen.set_clip(old_clip)


def handle_hud_event(owner, event):
    """Consume controls-window input before normal movement/menu routing."""
    pg = owner.pg; window = getattr(owner, '_gpu_help_window', None)
    question = event.type == pg.KEYDOWN and getattr(event, 'unicode', '') == '?'
    if window is None:
        if getattr(owner, '_input_mode', None) != 'world':
            return False
        help_click = (event.type == pg.MOUSEBUTTONDOWN and event.button == 1 and
                      any(token == '?' and rect.collidepoint(event.pos) for rect, token in owner._pointer_targets))
        if question or help_click:
            open_help_popup(owner)
            return True
        return False
    if getattr(owner, '_live_panels', None):
        if event.type in (pg.KEYDOWN, pg.KEYUP) and event.key in (pg.K_w, pg.K_a, pg.K_s, pg.K_d):
            return False
        if event.type == pg.MOUSEBUTTONDOWN and not _help_rect(owner, window).collidepoint(event.pos):
            close_help_popup(owner)
            return False
    if event.type == pg.KEYDOWN:
        if question or event.key == pg.K_ESCAPE:
            close_help_popup(owner)
        elif event.key in (pg.K_DOWN, pg.K_PAGEDOWN):
            window.navigation.current.scroll += 1 if event.key == pg.K_DOWN else 8
        elif event.key in (pg.K_UP, pg.K_PAGEUP):
            window.navigation.current.scroll = max(0, window.navigation.current.scroll - (1 if event.key == pg.K_UP else 8))
        return True
    if event.type == pg.KEYUP:
        return True
    if event.type == pg.MOUSEBUTTONDOWN:
        point = getattr(event, 'pos', owner._last_mouse)
        rect = _help_rect(owner, window)
        if event.button == 1:
            if window.close_rect is not None and window.close_rect.collidepoint(point):
                close_help_popup(owner)
            elif pg.Rect(rect.x, rect.y, rect.width, 42).collidepoint(point):
                window.drag = (point[0] - rect.x, point[1] - rect.y)
        elif event.button in (4, 5):
            window.navigation.current.scroll = max(0, window.navigation.current.scroll + (-1 if event.button == 4 else 1))
        return True
    if event.type == pg.MOUSEBUTTONUP:
        if event.button == 1:
            window.drag = None
        return True
    if event.type == pg.MOUSEMOTION:
        owner._last_mouse = event.pos
        if window.drag is not None:
            rect = _help_rect(owner, window)
            rect.topleft = (event.pos[0] - window.drag[0], event.pos[1] - window.drag[1])
            rect.clamp_ip(owner.screen.get_rect().inflate(-24, -24))
        return True
    if event.type == pg.MOUSEWHEEL:
        window.navigation.current.scroll = max(0, window.navigation.current.scroll - event.y)
        return True
    if event.type == getattr(pg, 'WINDOWFOCUSLOST', -1):
        window.drag = None
    return False

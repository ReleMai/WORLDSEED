"""Matching inventory and worn-equipment panels. The grid owns its hit targets."""
from .field_style import CREAM, GOLD, DEEP, RULE, SELECT, diamond
from .fieldbook import close
from .forester_hud import label
from . import guild_art

THREAD = (146,123,77)
LINING = (16,29,23)
HONEY = GOLD


def _back(pg, size, gear):
    """One shared lining under the controls for both tabs."""
    panel=pg.Surface(size,pg.SRCALPHA)
    guild_art.frame(pg, panel, panel.get_rect())
    pg.draw.line(panel, THREAD, (16, 53), (size[0]-16, 53))
    return panel


def button(term, rect, label, token, *, enabled=True, prominent=False, destructive=False):
    term._button(rect,label,token,enabled=enabled,prominent=prominent,destructive=destructive)


def pocket(term, rect, active=False, *, hover=False, raised=False, well=False):
    pg,screen=term.pg,term.screen
    fill=SELECT if active else (47,64,47) if hover else LINING if raised else DEEP
    line=term._theme['accent'] if active else THREAD if hover else RULE if well or raised else (55,75,55)
    pg.draw.rect(screen,fill,rect)
    pg.draw.rect(screen,line,rect,2 if active else 1)
    if active and rect.h>40:
        for point in (rect.topleft,rect.topright,rect.bottomleft,rect.bottomright):
            diamond(pg,screen,*point,3,GOLD)


def frame(term, panel_id, title, rect, gear, *, compare=False):
    pg,screen=term.pg,term.screen
    x,y,w,h=rect
    term._ui_target(pg.Rect(x+14,y+8,w-68,40),'UI_WINDOW_DRAG:'+panel_id)
    size = rect.size
    if getattr(term, '_pack_lining', None) is None or term._pack_lining.get_size() != size:
        term._pack_lining = _back(pg, size, gear)
    screen.blit(term._pack_lining, rect)
    screen.blit(guild_art.icon(pg, 'helmet' if gear else 'rucksack', 36), (x+29, y+13))
    reserved = 80 if compare else 310 if gear else toolbar_width(w) + 80
    title_box = pg.Rect(x+70, y+12, w-reserved-70, 36)
    label(term, title_box, title if compare else 'Worn equipment' if gear else 'Inventory',
          21 if w < 740 else 23, title=True, left=True)
    close(term,(x+w-41,y+32),'UI_ACTION:close_pack' if gear and panel_id=='inventory_unified' else 'ESC')
    grip=pg.Rect(rect.right-25,rect.bottom-24,18,18)
    for n in (6,11,16):
        pg.draw.line(screen,HONEY,(grip.right-n,grip.bottom),(grip.right,grip.bottom-n),2)
    term._ui_target(grip,'UI_WINDOW_RESIZE:'+panel_id)
    return x,y,w,h,x+16,y+(64 if gear else 57),w-32



def toolbar_width(width):
    return 409 if width >= 740 else 352


def pack_header(term, x, y, width, data):
    pg, screen = term.pg, term.screen
    left = x + width - 74 - toolbar_width(width)
    size = 77 if width >= 740 else 63
    for title, token, span in (
        ('Sort · ' + data.get('sort', 'Catalog'), 'sort', toolbar_width(width)-103-size*2),
        ('Find [/]', 'search', 85), ('Pack', '', size), ('Gear', 'gear', size),
    ):
        button(term, (left, y+17, span, 29), title,
               'UI_ACTION:' + token if token else 'UI_REDRAW', prominent=not token)
        left += span + 6
    bar = pg.Rect(x+17, y+57, width-34, 30)
    screen.fill((18, 36, 32), bar)
    items = data.get('items', {})
    summary = f"{data.get('stack_count', len(items))} slots   ·   {data.get('item_count', 0)} items"
    if data.get('query'):
        summary = 'Find · ' + data['query']
    label(term, pg.Rect(bar.x+7, bar.y, bar.w//3-8, 30), summary, 15, left=True)
    coins = bar.x + bar.w//3
    screen.blit(guild_art.icon(pg, 'coins', 25), (coins, bar.y+2))
    count = items.get('core:copper_coin', {}).get('count', 0)
    label(term, pg.Rect(coins+30, bar.y, bar.w//6-34, 30), f'{count:,}', 16, GOLD, left=True)
    screen.blit(guild_art.icon(pg, 'scales', 26), (bar.centerx-8, bar.y+2))
    load = data.get('load')
    span = (bar.w//2-32)//2
    for i, (attr, unit, tint) in enumerate((('mass', 'kg', GOLD), ('volume', 'L', (135,205,182)))):
        start = bar.centerx+24+i*span
        if not load:
            label(term, pg.Rect(start, bar.y, span, 30), f"{data.get('total_'+attr+'_'+unit.lower(), 0):.1f} {unit}", 14)
            continue
        value, limit = getattr(load, attr), getattr(load, attr+'_limit')
        ink = term._theme['danger'] if value > limit else tint
        label(term, pg.Rect(start, bar.y, span, 22), f'{value/1000:.1f} / {limit/1000:g} {unit}', 14, ink)
        track = pg.Rect(start+7, bar.y+22, span-14, 4)
        screen.fill((53,73,63), track)
        track.width = round(track.w * max(0, min(1, value / max(1, limit))))
        screen.fill(ink, track)


def slot(term, rect, *, occupied=False, active=False, hover=False):
    pg, screen = term.pg, term.screen
    fill = (57,68,48) if active else (44,64,54) if hover else (27,45,40) if occupied else (18,31,28)
    pg.draw.rect(screen, fill, rect, border_radius=5)
    if occupied:
        screen.fill((23,35,29) if not active else (49,49,31), (rect.x+2, rect.y+58, rect.w-4, rect.h-61))
    line = term._theme['accent'] if active else THREAD if hover else (70,88,69) if occupied else (34,52,43)
    pg.draw.rect(screen, line, rect, 2 if active else 1, border_radius=5)
    if active:
        diamond(pg, screen, *rect.midtop, 3, line)

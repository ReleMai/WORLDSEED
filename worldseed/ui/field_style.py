"""Shared graphical controls and ornaments. All geometry is in screen pixels."""
from pathlib import Path

ART = Path(__file__).resolve().parents[1] / 'assets'
INK = (14, 28, 22)
DEEP = (19, 35, 27)
TIDE = (38, 56, 43)
GOLD = (239, 192, 111)
CREAM = (250, 237, 206)
SELECT = (65, 77, 51)
RULE = (101, 95, 62)


def face(owner, size=15, *, display=False, bold=False):
    cache = owner.__dict__.setdefault('_field_faces', {})
    key = size, display, bold
    if key not in cache:
        font = owner.pg.font.Font(str(ART / ('gatehouse/Gatehouse.ttf' if display else 'body.ttf')), size)
        font.set_bold(bold)
        cache[key] = font
    return cache[key]


def diamond(pg, target, x, y, n, color):
    pg.draw.polygon(target, color, [(x, y-n), (x+n, y), (x, y+n), (x-n, y)])


def tile(owner, box, selected=False, *, hover=False, raised=False):
    pg, screen = owner.pg, owner.screen
    if raised and box.width >= 2 * box.height:
        if selected or hover:
            pg.draw.rect(screen,SELECT if selected else TIDE,box)
            pg.draw.rect(screen,GOLD if selected else RULE,(box.x,box.y,3,box.h))
        pg.draw.line(screen,RULE,(box.x+4,box.bottom-1),(box.right-5,box.bottom-1))
        return
    if box.width >= 2 * box.height and (raised or hover or selected):
        from .title_theme import button_frame
        button_frame(pg, screen, box, active=hover or selected)
        return
    edge = owner._theme['accent'] if selected else (109, 145, 132) if hover else RULE
    fill = SELECT if selected else (33, 62, 63) if hover else TIDE if raised else DEEP
    pg.draw.rect(screen, fill, box, border_radius=5)
    pg.draw.rect(screen, edge, box, 1, border_radius=5)
    if selected and box.h >= 14:
        pg.draw.line(screen, GOLD, (box.left+1,box.y+5), (box.left+1,box.bottom-6), 2)


def header(owner, title, width):
    pg, screen = owner.pg, owner.screen
    top = pg.Rect(10, 10, width-20, 40)
    pg.draw.rect(screen, DEEP, top, border_radius=6)
    if not getattr(owner, '_brand_mark', None):
        mark = pg.image.load(str(ART / 'worldseed.png'))
        owner._brand_mark = pg.transform.smoothscale(mark, (35, 35))
    screen.blit(owner._brand_mark, (18, 12))
    word = face(owner, 21, display=True, bold=True).render('WORLDSEED', True, CREAM)
    screen.blit(word, word.get_rect(midleft=(62, top.centery)))
    x = word.get_width()+82
    diamond(pg, screen, x, top.centery, 4, GOLD)
    label = title.partition('//')[-1].strip().replace('_',' ').title()
    if label:
        text = face(owner,16).render(owner._fit_ui_text(label, owner.small_font, width-x-85), True, GOLD)
        screen.blit(text, text.get_rect(midleft=(x+16,top.centery)))
    pg.draw.line(screen, RULE, (18,50), (width-19,50))
    pg.draw.line(screen, GOLD, (18,50), (x,50))
    if title.endswith(('LOCAL', 'INTERIOR')) and width >= 800:
        text = owner.small_font.render('Hold Ctrl   Inspect      /      Right-click   Interact      /      Right-click yourself   More',True,(181,206,195))
        screen.blit(text, text.get_rect(midright=(width-28, top.centery)))


def backdrop(owner, size):
    """One cover-cropped illustration per current window size."""
    pg=owner.pg
    cache=owner._menu_backdrop_cache
    if size not in cache:
        cache.clear()
        try:
            from .road_paintings import RoadPainting
            source=RoadPainting(pg,4).frame(0)
        except pg.error:
            # SDL_image can lose the optional JPEG codec when a host restarts SDL.
            scene=pg.Surface(size)
            scene.fill(DEEP)
            cache[size]=scene
            return scene
        w,h=size
        sw,sh=source.get_size()
        crop=pg.Rect(0,0,min(sw, round(sh*w/h)),min(sh, round(sw*h/w)))
        crop.center=(sw//2,sh//2)
        scene=pg.transform.scale(source.subsurface(crop),size)
        shade=pg.Surface(size,pg.SRCALPHA)
        shade.fill((5,21,26,177))
        scene.blit(shade,(0,0))
        cache[size]=scene
    return cache[size]


def meter_emblem(pg, surface, kind, x, y, color):
    pg.draw.circle(surface, INK, (x,y), 13)
    pg.draw.circle(surface, color, (x,y), 13, 1)
    def points(coords):
        pg.draw.polygon(surface,color,[(x+a,y+b) for a,b in coords])
    if kind=='health':
        for dx in (-3,3):
            pg.draw.circle(surface,color,(x+dx,y-2),4)
        points([(-7,-1),(7,-1),(0,7)])
    elif kind=='stamina':
        points([(1,-9),(-6,2),(-1,2),(-3,9),(6,-3),(1,-3),(5,-9)])
    elif kind=='hunger':
        pg.draw.line(surface,color,(x,y+8),(x,y-6),2)
        for n in (-5,-1,3):
            for d in (-1,1):
                points([(0,n),(5*d,n-3),(5*d,n),(0,n+3)])
    else:
        points([(0,-9),(-5,0),(5,0)])
        pg.draw.circle(surface,color,(x,y+2),5)
        pg.draw.line(surface,CREAM,(x-2,y),(x-3,y+2))


def jewel_track(owner, track, meter):
    pg, screen = owner.pg, owner.screen
    radius=min(5,track.h//2)
    pg.draw.rect(screen, (6,18,21),track,border_radius=radius)
    inner=track.inflate(-4,-4 if track.h>=9 else -2)
    inner.width=round(inner.width*meter.fraction)
    if inner.width:
        pg.draw.rect(screen,meter.color,inner,border_radius=radius)
        if inner.h>=4:
            light=tuple(min(255,c+48) for c in meter.color)
            pg.draw.line(screen,light,(inner.x+1,inner.y+1),(inner.right-1,inner.y+1))
    if track.h>=10:
        for m in (1,2,3):
            x=track.x+m*track.width//4
            pg.draw.line(screen,INK,(x,track.y+2),(x,track.bottom-3))
    pg.draw.rect(screen, GOLD if meter.warning else (102,125,113),track,1,border_radius=radius)

# Iconography matches the command bar. A bracketed terminal symbol on a
# category is decoration and must not look like a movement shortcut.
CATEGORY_ART = {
    'interact':'actions', 'survival':'health', 'work':'crafting',
    'combat':'aggressive', 'world':'world', 'wait':'pause',
    'alerts':'look', 'character':'normal', 'local':'build', 'society':'actions',
    'knowledge':'help', 'records':'map', 'system':'pause',
}


def pack_summary(owner, rect, sim):
    """Fit live inventory stacks into the free HUD space above the commands."""
    from worldseed.entities.components import Inventory
    from worldseed.systems.pack_load import player_load
    from worldseed.ui.router import HUD_BUTTONS

    owner._pack_view = None
    pack = sim.entities.try_get(sim.player_id, Inventory) if getattr(sim, 'entities', None) else None
    from worldseed.systems.reading import BOOK, has_read, title as book_title
    from worldseed.ui.volume_slots import draw_cover, hud_bindings

    stacks = []
    if pack:
        for key, n in pack.items.items():
            if n > 0 and key == BOOK:
                stacks.extend((key, 1, book) for book in hud_bindings(owner, sim.state, n))
            elif n > 0:
                stacks.append((key, n, None))
    if not stacks or rect.height < 58:
        owner._pack_offset = 0
        return 0
    pg, screen = owner.pg, owner.screen
    load = player_load(sim.state,sim.registry,pack)
    columns = max(1, rect.w//41)
    pitch = min(50, rect.h-25)
    rows = max(1, (rect.h-25)//pitch)
    required = (len(stacks)+columns-1)//columns
    # On medium windows prefer a few smaller icons to a needless extra page.
    if required > rows and rect.h-25 >= required*34:
        rows = required
        pitch = (rect.h-25)//required
    limit = max(0,required-rows)
    offset = max(0,min(limit,getattr(owner,'_pack_offset',0)))
    owner._pack_offset = offset
    shown = min(rows,required)
    height = shown*pitch+25
    title = face(owner,15,display=True).render('Backpack',True,GOLD)
    screen.blit(title,rect.topleft)
    right = rect.right
    if limit:
        if owner._input_mode == 'world':
            owner._pack_view = (pg.Rect(rect.x,rect.y,rect.w,height),limit)
        for step,token in ((1,'UI_PACK_NEXT'),(-1,'UI_PACK_PREV')):
            right-=24
            button=pg.Rect(right,rect.y,21,19)
            enabled=0<=offset+step<=limit
            tile(owner,button,hover=enabled and button.collidepoint(owner._last_mouse))
            x,y=button.center
            pg.draw.polygon(screen,GOLD if enabled else RULE,[(x-4,y-2*step),(x+4,y-2*step),(x,y+3*step)])
            if enabled and owner._input_mode=='world':
                owner._ui_target(button,token)
                owner._hud_tooltips.append((button,'Backpack',f'Rows {1+offset}–{offset+shown} of {required} · Wheel to scroll'))
    weight = f'{load.mass/1000:.1f} / {load.mass_limit/1000:g} kg'
    if owner.small_font.size(weight)[0] > right - rect.x - title.get_width()-8:
        weight=f'{load.mass/1000:.1f} kg'
    caption = owner.small_font.render(weight, True, CREAM)
    screen.blit(caption,caption.get_rect(topright=(right-2,rect.y)))
    from worldseed.systems.stolen_goods import records
    from worldseed.systems.gear_appearance import piece_for
    stolen={lot["item_id"] for lot in records(sim.state)}
    inventory_key = dict(HUD_BUTTONS)['Inventory']
    for i,(key,count,book) in enumerate(stacks[offset*columns:(offset+shown)*columns]):
        row,col=divmod(i,columns)
        box=pg.Rect(rect.x+col*rect.w//columns,rect.y+25+row*pitch,rect.w//columns-3,pitch-4)
        tile(owner,box,hover=box.collidepoint(owner._last_mouse))
        if key in stolen:
            pg.draw.rect(screen,(251,86,75),box,2,border_radius=4)
        if book:
            read = has_read(sim.state, book)
            draw_cover(owner, box, book.title, read)
            if owner._input_mode == 'world':
                owner._ui_target(box, 'UI_VOLUME:' + book.uid)
            status = 'Fully Read' if read else 'Unread'
            owner._hud_tooltips.append((box, book_title(sim.state,book), f'{status} · {book.author} · Open in pack'))
            continue
        item=sim.registry.items.get(key)
        piece=piece_for(sim.state,key,carried=True) if item and (item.category in ('tool','weapon') or item.equip_slot=='offhand') else None
        owner._panel_item_icon(key,box,piece.material if piece else '')
        quantity = owner.small_font.render(str(count),True,CREAM,INK)
        screen.blit(quantity,quantity.get_rect(bottomright=box.bottomright))
        if owner._input_mode == 'world':
            owner._ui_target(box,inventory_key)
        if item:
            owner._hud_tooltips.append((box,piece.name if piece else item.name,f'{count} carried · Open Inventory'))
    return height+8


def equipment_strip(owner, rect, sim):
    """The large sidebar can show the actual two hands and worn clothing."""
    offset = pack_summary(owner, rect, sim)
    rect.y += offset
    rect.height -= offset
    if rect.height < 62:
        return
    items=getattr(sim.registry,'items',{})
    gear=getattr(sim.state,'player_equipment',{})
    from worldseed.systems.gear_slots import in_hand
    from worldseed.systems.gear_appearance import worn_piece
    weapon=in_hand(sim.state)
    rows=[('Main hand',weapon or gear.get('hand')),('Off hand',gear.get('offhand')),
          ('Body',gear.get('body')),('Head',gear.get('head')),('Legs',gear.get('legs')),
          ('Hands',gear.get('hands'))]
    rows = [(label, key) for label, key in rows if key in items]
    if not rows:
        return
    pg,screen=owner.pg,owner.screen
    text=face(owner,15,display=True).render('Equipment',True,GOLD)
    screen.blit(text,(rect.x,rect.y))
    pg.draw.line(screen,RULE,(rect.x+text.get_width()+12,rect.y+11),(rect.right,rect.y+11))
    for i,(slot,key) in enumerate(rows[:(rect.height-28)//34]):
        row=pg.Rect(rect.x,rect.y+28+i*34,rect.width,31)
        slot_box=pg.Rect(row.topleft,(31,31))
        tile(owner,slot_box)
        item=items.get(key)
        hand = {'Main hand':'hand','Off hand':'offhand'}.get(slot)
        piece = worn_piece(sim.state,hand,key) if hand else None
        owner._panel_item_icon(key,slot_box.inflate(-3,-3),piece.material if piece else '')
        label=owner.small_font.render(slot,True,owner._theme['muted'])
        screen.blit(label,label.get_rect(midleft=(row.x+39,row.centery)))
        name = piece.components.get('gear',{}).get('base',item.name) if piece else item.name
        value=owner._fit_ui_text(name,owner.small_font,row.w-114)
        ink=owner.small_font.render(value,True,CREAM)
        screen.blit(ink,ink.get_rect(midright=(row.right,row.centery)))

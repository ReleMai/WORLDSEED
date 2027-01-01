"""Clickable field controls. All actions go through normal world input."""
from worldseed.entities.components import Inventory
from worldseed.systems.gear_slots import in_hand
from worldseed.systems.gear_traits import CRAFT_NOTICE
from worldseed.systems.gear_appearance import piece_for, worn_piece
from worldseed.systems.quick_equipment import KEYS, slots
from .field_style import CREAM, GOLD, diamond, face
from .forester_hud import BRASS, MUTED, DEEP, DANGER, label, split
from .gpu_hud import _icon, _button_key
from .layout import event_line
from .router import FIELD_MENUS, HUD_BUTTONS


def _target(owner, box, token, title, detail):
    owner._pointer_targets.append((box, token))
    owner._hud_tooltips.append((box, title, detail))


def _button(owner, box, active):
    hit = box.collidepoint(owner._last_mouse)
    owner.pg.draw.rect(owner.screen,(83,67,38) if active else (47,65,47) if hit else DEEP,box)
    edge = GOLD if active else BRASS if hit else (87,100,70)
    owner.pg.draw.rect(owner.screen,edge,box,2 if active else 1)


def _events(owner, box, sim, message):
    pg, screen = owner.pg, owner.screen
    combat = owner._world_activity_tab == 'combat'
    d = min(36,box.h//2-4,box.w//6)
    for i, tab in enumerate(('activity','combat')):
        btn = pg.Rect(box.x+3,box.centery-d-2+i*(d+4),d,d)
        _button(owner,btn,combat==bool(i))
        x,y = btn.center
        col = GOLD if combat==bool(i) else MUTED
        n = max(3,d//4)
        if i:
            for sign in (1,-1):
                pg.draw.line(screen,col,(x-n,y+n*sign),(x+n,y-n*sign),2)
                pg.draw.line(screen,BRASS,(x-n,y),(x,y+n*sign),2)
        else:
            pg.draw.rect(screen,col,(x-n,y-n+1,n*2,n+3),2)
            pg.draw.line(screen,col,(x-n+3,y+3),(x-n+3,y+n-2),2)
            pg.draw.line(screen,col,(x-n+3,y-2),(x+n-3,y-2))
        _target(owner,btn,'FOOTER_TAB:'+tab,'Combat log' if i else 'Events',
                'Recent damage' if i else 'Recent messages')
    area = pg.Rect(box.x+d+12,box.top,box.w-d-19,box.h)
    size = max(12,min(18,area.w//18))
    line = min(26,face(owner,size).get_height()+4)
    count = max(1,area.h//line)
    entries = []
    if combat:
        for record in sim.state.player_combat_log[-count:]:
            incoming = record.get('direction') == 'taken'
            who = record.get('source' if incoming else 'target','')
            dmg = record.get('amount',0)
            text = f"{'Took' if incoming else 'Dealt'} {dmg} HP · {who} · {record.get('kind','')}"
            entries.append((event_line(text),DANGER if incoming else MUTED))
        if not entries:
            entries.append(('No recent combat.',MUTED))
    else:
        for record in sim.log[-count:]:
            gain = getattr(record,'xp',0)
            tint = GOLD if record.message.startswith(CRAFT_NOTICE) else MUTED
            entries.append((event_line(record.message)+(f'  +{gain} XP' if gain else ''),tint))
        latest = event_line(message)
        if latest and (not entries or not entries[-1][0].startswith(latest)):
            entries.append((latest,CREAM))
        entries = entries[-count:]
    # Hover exposes the full text, including instructions for a blocked action.
    for i,(text,color) in enumerate(entries):
        row = pg.Rect(area.x+10,area.centery-len(entries)*line//2+i*line,area.w-10,line)
        current = i==len(entries)-1
        diamond(pg,screen,area.x+2,row.centery,3 if current else 2,GOLD if current else BRASS)
        label(owner,row,text,size,CREAM if current and not combat and color!=GOLD else color,left=True)
        owner._hud_tooltips.append((row,'Combat' if combat else 'Event',text))


def _menus(owner, area):
    pg = owner.pg
    buttons = HUD_BUTTONS[:-1] + FIELD_MENUS + HUD_BUTTONS[-1:]
    captions = area.w >= 565 and area.h>=42
    size = min(16,max(11,area.w//57))
    # Give Attributes and Inventory extra width without shrinking their icons.
    weights = [11,8,12,8,10,7,9,7,9,8,9]
    left = 0
    for (name,key),weight in zip(buttons,weights):
        box = split(area,left,left+weight,sum(weights))
        left += weight
        lit = box.collidepoint(owner._last_mouse)
        if box.x > area.x:
            pg.draw.line(owner.screen,(112,91,55),(box.x,box.top+4),(box.x,box.bottom-5))
        if lit:
            pg.draw.rect(owner.screen,(61,72,45),box.inflate(-2,0))
            pg.draw.line(owner.screen,BRASS,box.bottomleft,box.bottomright,2)
        image = box.copy()
        if captions:
            image.height -= size+1
            caption = pg.Rect(box.x,image.bottom,box.w,size+1)
            label(owner,caption,name,size,GOLD if lit else CREAM)
        _icon(owner,name.lower(),image)
        hint = _button_key(key)
        title = {'Actions':'Action Hub','World':'World Console','Inventory':'Pack & gear'}.get(name,name)
        _target(owner,box,key,title,'Open '+title+('  ['+hint+']' if hint!='Click' else ''))


def _reveal(owner, now):
    visible = getattr(owner,'display_options',{}).get('hotbar_visible',True)
    anim = getattr(owner,'_gear_slide',None)
    if anim is None:
        return float(visible)
    start, before = anim
    t = min(1., max(0., (now-start)/180))
    if t >= 1 or getattr(owner, '_reduced_motion', False):
        owner._gear_slide = None
        return float(visible)
    return before + (float(visible)-before)*t*t*(3-2*t)


def toggle_gear(owner):
    """One display preference, independent of the world's equipment and clock."""
    from .startup_options import save_settings
    now = owner.pg.time.get_ticks()
    before = _reveal(owner, now)
    prefs = owner.display_options
    prefs['hotbar_visible'] = not prefs.get('hotbar_visible',True)
    owner._gear_slide = (now,before)
    owner._gear_error = save_settings(owner)


def _equipment(owner, sim, equipment):
    from .layout import gear_layout
    pg, screen = owner.pg, owner.screen
    prefs = getattr(owner,'display_options',{})
    vertical = prefs.get('hotbar','Right edge') == 'Right edge'
    visible = prefs.get('hotbar_visible',True)
    now = pg.time.get_ticks()
    reveal = _reveal(owner,now)
    owner._gear_frame_ms = now
    slots_xy, limit, tab = gear_layout(*screen.get_size(),vertical,reveal)
    handle = pg.Rect(tab)
    owner._gear_handle = handle
    owner._field_regions.append(handle)
    _button(owner,handle,False)
    dx,dy = ((1 if visible else -1),0) if vertical else (0,(1 if visible else -1))
    u,v = handle.center
    pg.draw.lines(screen,GOLD,False,[(u-3*dx-6*dy,v-3*dy-6*dx),
                                   (u+4*dx,v+4*dy),(u-3*dx+6*dy,v-3*dy+6*dx)],2)
    _target(owner,handle,'UI_GEAR_TOGGLE','Hide hotbar' if visible else 'Show hotbar',
            getattr(owner,'_gear_error','') or 'Keys 1–8 remain available')
    if not reveal:
        return
    inv, registry = equipment or (sim.entities.get(sim.player_id, Inventory), sim.registry)
    held = in_hand(sim.state)
    ids = slots(sim.state, inv, registry)
    clip = screen.get_clip()
    screen.set_clip(clip.clip(pg.Rect(0,0,screen.get_width(),limit)))
    for key,iid,coords in zip(KEYS,ids,slots_xy):
        box = pg.Rect(coords)
        side = box.w
        owner._field_regions.append(box.inflate(8,8).clip(screen.get_clip()))
        pg.draw.rect(screen,(45,28,17),box.inflate(6,6))
        pg.draw.rect(screen,BRASS,box.inflate(4,4),1)
        item = registry.items.get(iid)
        available = bool(item and inv.count(iid)>0)
        active = bool(available and iid==held)
        _button(owner,box,active)
        piece = piece_for(sim.state,iid,carried=True) if available else None
        if item:
            owner._draw_item_icon(iid,box.inflate(-4,-4),material=piece.material if piece else '')
        elif not iid:
            diamond(owner.pg,owner.screen,*box.center,3,(81,93,70))
        if iid and not available:
            owner.pg.draw.line(owner.screen,DANGER,box.bottomleft,(box.right-1,box.y),2)
        mark = min(17,max(12,side//3))
        badge = owner.pg.Rect(box.x+1,box.y+1,mark,mark)
        owner.screen.fill((36,32,24),badge)
        label(owner,badge,key,mark-1,GOLD if active else CREAM)
        if key in getattr(sim.state,'player_quick_slots',{}):
            diamond(owner.pg,owner.screen,box.right-6,box.y+6,3,GOLD)
        if active:
            diamond(owner.pg,owner.screen,box.centerx,box.bottom,4,GOLD)
        action = 'Lower' if active else 'Equip' if available else 'Missing' if iid else 'Choose gear'
        hit = box.clip(screen.get_clip())
        if not hit.w or not hit.h:
            continue
        _target(owner,hit,key,f"{key} · {piece.name if piece else item.name if item else iid or 'Empty'}",
                f'{action} · Right-click to assign')
    from .cargo_view import held_kind
    from worldseed.presentation.freight_art import sprite
    from worldseed.systems.cargo_state import pulling
    cargo, _ = held_kind(sim.state)
    main = registry.items.get(held)
    off = getattr(sim.state,"player_equipment",{}).get("offhand","")
    towing = pulling(sim.state)
    for side,coords,iid in zip(("R","L"),slots_xy[8:],(held,held if main and main.two_handed else off)):
        box = pg.Rect(coords)
        hit = box.clip(screen.get_clip())
        if not hit.w or not hit.h:
            continue
        owner._field_regions.append(hit)
        _button(owner,box,bool(cargo or iid or towing))
        title = ("Right" if side=="R" else "Left")+" hand"
        desc = "Empty · Click for Hands & cargo"
        if cargo or towing:
            icon = sprite(pg,cargo or "cart",max(8,box.w-6))
            screen.blit(icon,icon.get_rect(center=box.center))
            desc = "Cart shafts · Click to park" if towing else ("Carcass" if cargo.startswith("body:") else cargo.title())+" · Right-click to place"
        elif iid in registry.items:
            piece = worn_piece(sim.state,'hand' if iid==held else 'offhand',iid)
            owner._draw_item_icon(iid,box.inflate(-4,-4),material=piece.material if piece else '')
            desc = (piece.name if piece else registry.items[iid].name)+" · Click for hand actions"
        badge = pg.Rect(box.x+1,box.y+1,15,15)
        screen.fill(DEEP,badge)
        label(owner,badge,side,12,GOLD)
        _target(owner,hit,"UI_HAND:"+side,title,desc)
    screen.set_clip(clip)


def _stances(owner, area, stance):
    info = [('normal','Normal','Walk at normal speed'),
            ('stalk','Sneak','Move quietly, steal or pick locks'),
            ('aggressive','Aggressive','Force doors or pick locks')]
    for i,(key,title,hint) in enumerate(info):
        box = split(area,i,i+1,3).inflate(-3,0)
        box.h = min(68,box.w+6,area.h-2)
        box.centery = area.centery
        _button(owner,box,key==stance)
        _icon(owner,key,box)
        if key==stance:
            diamond(owner.pg,owner.screen,box.centerx,box.bottom,4,GOLD)
        _target(owner,box,'UI_STANCE:'+key,title,hint)
    owner._hud_stance_targets = owner._pointer_targets[-3:]


def draw_controls(owner, log, middle, stances, sim, message, equipment):
    owner.screen.fill(DEEP,log)
    owner.pg.draw.rect(owner.screen,BRASS,log,1)
    _events(owner,log.inflate(-6,-5),sim,message)
    if owner._input_mode=='world':
        first = len(owner._pointer_targets)
        _equipment(owner,sim,equipment)
        menus = len(owner._pointer_targets)
        _menus(owner,middle.inflate(-6,-4))
        live = getattr(owner, '_live_panels', None)
        if live:
            live.gear_buttons = tuple(owner._pointer_targets[first+1:menus])
            live.menu_buttons = tuple(owner._pointer_targets[menus:])
            live.gear_handle = owner._gear_handle
        _stances(owner,stances.inflate(-6,-4),getattr(sim.state,'player_hunting_stance','normal'))
    else:
        for i,(name,token) in enumerate((('Confirm','\r'),('Cancel','ESC'))):
            box=split(middle,i,i+1,2).inflate(-10,-8)
            _button(owner,box,False)
            label(owner,box,name,18)
            _target(owner,box,token,name,'Accept target' if not i else 'Back')

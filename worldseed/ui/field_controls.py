"""Clickable field controls. All actions go through normal world input."""
from worldseed.entities.components import Inventory
from worldseed.systems.gear_slots import in_hand
from worldseed.systems.quick_equipment import KEYS, slots
from .field_style import CREAM, GOLD, diamond, face
from .forester_hud import BRASS, MUTED, DEEP, DANGER, bar_line, label, split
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
            entries.append((event_line(record.message)+(f'  +{gain} XP' if gain else ''),MUTED))
        latest = event_line(message)
        if latest and (not entries or not entries[-1][0].startswith(latest)):
            entries.append((latest,CREAM))
        entries = entries[-count:]
    # Hover exposes the full text, including instructions for a blocked action.
    for i,(text,color) in enumerate(entries):
        row = pg.Rect(area.x+10,area.centery-len(entries)*line//2+i*line,area.w-10,line)
        current = i==len(entries)-1
        diamond(pg,screen,area.x+2,row.centery,3 if current else 2,GOLD if current else BRASS)
        label(owner,row,text,size,CREAM if current and not combat else color,left=True)
        owner._hud_tooltips.append((row,'Combat' if combat else 'Event',text))


def _menus(owner, area):
    pg = owner.pg
    buttons = HUD_BUTTONS[:-1] + FIELD_MENUS + HUD_BUTTONS[-1:]
    captions = area.w >= 760 and area.h>=48
    size = min(18,max(12,area.w//61))
    # Give Attributes and Inventory extra width without shrinking their icons.
    weights = [11,8,12,8,10,7,9,7,9,8,9]
    left = 0
    for (name,key),weight in zip(buttons,weights):
        box = split(area,left,left+weight,sum(weights))
        left += weight
        lit = box.collidepoint(owner._last_mouse)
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


def _equipment(owner, area, sim, equipment):
    inv, registry = equipment or (sim.entities.get(sim.player_id, Inventory), sim.registry)
    held = in_hand(sim.state)
    ids = slots(sim.state, inv, registry)
    step = min(area.h+8, area.w//8)
    side = max(12,min(step-3,area.h))
    origin = area.centerx-step*4
    for index,(key,iid) in enumerate(zip(KEYS,ids)):
        box = owner.pg.Rect(origin+step*index+(step-side)//2,area.centery-side//2,side,side)
        item = registry.items.get(iid)
        available = bool(item and inv.count(iid)>0)
        active = bool(available and iid==held)
        _button(owner,box,active)
        if item:
            owner._draw_item_icon(iid,box.inflate(-4,-4))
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
        _target(owner,box,key,f"{key} · {item.name if item else iid or 'Empty'}",
                f'{action} · Right-click to assign')
    if area.w-8*step >= 206:
        margin = split(area,0,1,2)
        margin.w -= step*4+14
        detail = registry.items.get(held)
        label(owner,margin,detail.name if detail else 'Free hand',min(16,margin.w//10),GOLD)
        margin.x = area.right-margin.w
        label(owner,margin,'Right-click to pin',min(15,margin.w//10),MUTED)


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


def draw_controls(owner, area, sim, message, equipment):
    area = area.inflate(-max(4,area.w//70),-4)
    mid = split(area,26,88)
    _events(owner,split(area,0,26),sim,message)
    for x in (mid.left,mid.right):
        bar_line(owner,x,area.inflate(0,-4))
    middle = mid.inflate(-max(10,area.w//60),0)
    if owner._input_mode=='world':
        items = middle.copy()
        items.h = max(18,middle.h*42//100)
        first = len(owner._pointer_targets)
        _equipment(owner,items,sim,equipment)
        menus = len(owner._pointer_targets)
        middle.y = items.bottom+4
        middle.h = mid.bottom-middle.y
        _menus(owner,middle)
        live = getattr(owner, '_live_panels', None)
        if live:
            live.gear_buttons = tuple(owner._pointer_targets[first:menus])
            live.menu_buttons = tuple(owner._pointer_targets[menus:])
        _stances(owner,split(area,88,100).inflate(-10,0),getattr(sim.state,'player_hunting_stance','normal'))
    else:
        for i,(name,token) in enumerate((('Confirm','\r'),('Cancel','ESC'))):
            box=split(middle,i,i+1,2).inflate(-10,-8)
            _button(owner,box,False)
            label(owner,box,name,18)
            _target(owner,box,token,name,'Accept target' if not i else 'Back')

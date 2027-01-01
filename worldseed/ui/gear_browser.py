"""Interactive fittings read the live pack and issue regular equipment commands."""
from worldseed.entities.components import Inventory
from worldseed.systems.gear_slots import PAIRS, fits, storage_key, hand_tool, in_hand
from worldseed.sim.commands import ClearReadyWeaponCommand, EquipCommand, ReadyWeaponCommand, UnequipCommand
from .field_style import CREAM, GOLD, RULE, diamond
from .leatherwork import button, pocket
from .town_windows import label

MUTED=(206,176,144)
GHOSTS={'head':'iron_helmet','neck':'woven_scarf','arm':'forearm_wrap','hand':'leather_glove',
        'leg':'shin_guard','foot':'walking_boot','ring':'bone_ring','body':'leather_vest',
        'abdomen':'leather_sash','earrings':'copper_hoops','necklace':'bead_necklace',
        'offhand':'iron_heater_shield','shirt':'linen_shirt'}

SIDED = ('left_hand','right_hand','left_foot','right_foot')
# Preserve the original pair in the pack. In a slot, reveal just one piece
# after the material finish is applied. Each run ends at (row, right edge)
# on the 64px source. The overlapping cuffs need separate boundaries.
_PAIR_EDGES = {
    'core:plated_mining_gauntlets': ((64,32),),
    'core:riveted_work_gloves': ((64,32),),
    'core:layered_hunter_bracers': ((26,33),(43,35),(51,36),(54,33),(64,31)),
    'core:leather_bracers': ((15,33),(24,34),(33,35),(40,36),(46,37),(53,38),(64,36)),
    'core:wool_lined_mitts': ((18,44),(20,42),(22,41),(24,40),(26,39),
                              (32,37),(36,36),(39,34),(40,30),(64,25)),
}


def fitting_icon(pg,source,iid,slot):
    """Face shoes outward and glove thumbs inward in the front-facing view."""
    if slot not in SIDED:
        return source
    if iid in _PAIR_EDGES:
        source=source.copy()
        w,h=source.get_size()
        top=0
        for row,edge in _PAIR_EDGES[iid]:
            bottom,x=round(row*h/64),round(edge*w/64)
            source.fill((0,0,0,0),(x,top,w-x,bottom-top))
            top=bottom
    # The single glove artwork points the opposite way to the first glove
    # in each paired icon. The character's right sits on the viewer's left.
    flip=slot.startswith('left_') != (iid=='core:leather_glove')
    return pg.transform.flip(source,True,False) if flip else source


def _emboss(t, slot, rect):
    """Stamped impressions of the fitting, distinct from worn item sprites."""
    if rect.w<13:
        diamond(t.pg,t.screen,*rect.center,3,GOLD)
        return
    source='iron_sword' if slot=='hand' else GHOSTS[slot.split('_')[-1]]
    cache=t.__dict__.setdefault('_kit_impressions',{})
    key=(source,rect.w,slot if slot in SIDED else '')
    if key not in cache:
        if len(cache)>80:cache.clear()
        path=t._visuals.resolve(t._visuals.ref('items','core:'+source))
        art=t._load_sprite(path,rect.w,rect.h)
        if not art:return
        art=fitting_icon(t.pg,art,'core:'+source,slot)
        mask=t.pg.mask.from_surface(art)
        stamp=t.pg.transform.grayscale(art)
        stamp.fill((105,77,54,255),special_flags=t.pg.BLEND_RGBA_MULT)
        stamp.fill((36,22,17,0),special_flags=t.pg.BLEND_RGB_ADD)
        cache[key]=tuple(mask.to_surface(setcolor=color,unsetcolor=(0,0,0,0))
                         for color in ((145,93,57),(31,20,16)))+(stamp,)
    for surface,dy in zip(cache[key],(2,-1,0)):
        t.screen.blit(surface,surface.get_rect(center=(rect.centerx,rect.centery+dy)))


SIDES=(('head','neck','right_arm','right_hand','right_leg','right_foot','right_ring','earrings','hand'),
       ('body','shirt','abdomen','left_arm','left_hand','left_leg','left_foot','left_ring','necklace','offhand'))
LABELS={'body':'Outerwear','hand':'Main hand','offhand':'Off hand','left_ring':'Left ring',
        'neck':'Neckwear','abdomen':'Waist','earrings':'Earrings'}


def caption(slot):
    return LABELS.get(slot,slot.replace('_',' ').title())


def choices(sim,slot):
    inv=sim.entities.get(sim.player_id,Inventory)
    compatible=[]
    for iid,n in inv.items.items():
        item=sim.registry.items.get(iid)
        if item and n>0 and ((item.weapon_damage>0 or hand_tool(item)) if slot=='hand' else slot in fits(item)):
            compatible.append(item)
    return sorted(compatible,key=lambda item:item.name)


def wearing(sim,slot):
    state=sim.state
    key=storage_key(state.player_equipment,slot)
    iid=in_hand(state) if slot=='hand' else state.player_equipment.get(key)
    return key,sim.registry.items.get(iid)


def fitting_hint(sim,slot,command):
    if slot in SIDED and command:
        pair=sim.registry.items[command.item_id].equip_slot
        if pair in PAIRS:
            return f'A pair fits both {pair}. Replaced items return to your pack.'
        if wearing(sim,slot)[0] in PAIRS:
            return 'Equipping one piece returns the whole pair to your pack.'
    return 'Select a slot to compare fittings.   ·   Left / Right cycles available items.'


def draw_slots(t,r,sim,slot,portrait):
    from worldseed.systems.gear_appearance import worn_piece
    pg=t.pg
    width=r.w//3
    center=pg.Rect(r.x+width+10,r.y,r.w-2*width-20,r.h-4)
    portrait(t,center,sim.state)
    for side,slots in enumerate(SIDES):
        for i,key in enumerate(slots):
            storage,item=wearing(sim,key)
            pitch=r.h//len(slots)
            box=pg.Rect(r.x if not side else r.right-width,r.y+pitch*i,width,pitch-4)
            active=key==slot
            pocket(t,box,active,hover=box.collidepoint(t._last_mouse),raised=bool(item))
            size=max(4,min(49,box.h-6))
            icon=pg.Rect(box.x+6,box.centery-size//2,size,size)
            piece = worn_piece(sim.state,storage,item.id) if item else None
            item_name = item.name if item else 'Empty'
            if piece:
                item_name = piece.components.get('gear',{}).get('base',item_name)
            if item:
                t._panel_item_icon(item.id,icon.inflate(8,8) if size<32 else icon,piece.material if piece else '',
                                   fitting=key if key in SIDED else '')
            else:
                _emboss(t,key,icon)
            name=caption(key)
            if storage in PAIRS:name+='  ·  Pair'
            space=box.right-icon.right-16
            if box.h<38:
                if item:
                    name+='  ·  '+item_name
                label(t,name,pg.Rect(icon.right+8,box.y,space,box.h),GOLD if active else CREAM,size=13,bold=bool(item))
            else:
                label(t,name.upper(),pg.Rect(icon.right+8,box.y+1,space,box.h//2),GOLD,size=13,bold=True)
                label(t,item_name,pg.Rect(icon.right+8,box.centery,space,box.h//2-1),
                      CREAM if item else MUTED,size=15,bold=bool(item))
            t._ui_target(box,'UI_ACTION:slot:'+key)


def summary(item):
    if item.weapon_damage:return f'Damage {item.weapon_damage}   ·   Reach {item.reach}'
    if item.armor:return f'Armor {item.armor}   ·   Insulation {item.insulation}'
    return f'{item.mass_g} g   ·   {item.name}'


def draw_fittings(t,sim,rect,slot,index):
    """Return only commands corresponding to currently presented controls."""
    from .gear_text import fitting_text
    pg=t.pg
    pocket(t,rect,well=True)
    x,y,w,h=rect.inflate(-26,-12)
    left=w//2-8
    key,old=wearing(sim,slot)
    cmds={}
    pid=sim.player_id
    pg.draw.line(t.screen,RULE,(x+left+7,y+4),(x+left+7,y+h-4))
    art=sim.state.artifacts.get(sim.state.player_equipped_artifacts.get(key,''))
    if old and slot=='hand' and sim.state.artifacts:
        art=sim.artifacts.best_owned(old.id)
    worn_name=art.name if art else old.name if old else 'Empty'
    label(t,caption(slot)+'   /   '+worn_name,pg.Rect(x,y,left,25),GOLD,bold=True)
    if old:
        desc=fitting_text(sim,old,art) or summary(old)+(f'   ·   {art.condition}%' if art else '')
        label(t,desc,pg.Rect(x,y+26,left,23),size=14)
        button(t,(x,y+h-32,min(198,left),30),'Lower' if slot=='hand' else 'Remove pair' if key in PAIRS else 'Remove','UI_ACTION:remove')
        cmds['remove']=ClearReadyWeaponCommand(pid) if slot=='hand' else UnequipCommand(pid,key)
    else:
        label(t,'Select another slot or choose a fitting.',pg.Rect(x,y+30,left,25),MUTED,size=14)
    x+=left+23
    items=choices(sim,slot)
    if not items:
        label(t,'From your pack',pg.Rect(x,y,left-8,23),GOLD,bold=True)
        label(t,'No compatible items carried.',pg.Rect(x,y+30,left-8,26),MUTED)
        return cmds
    index%=len(items)
    item=items[index]
    piece=None
    if sim.state.artifacts:
        if slot=='hand':
            piece=sim.artifacts.best_owned(item.id)
        else:
            candidates=sim.artifacts.trade_candidates(item.id,'player')
            piece=candidates[0] if candidates else None
    offset=0
    if slot in SIDED and left>=260:
        t._panel_item_icon(item.id,pg.Rect(x,y,48,48),piece.material if piece else '',
                           fitting='' if item.equip_slot in PAIRS else slot)
        offset=54
    label(t,f'{index+1} / {len(items)}    {piece.name if piece else item.name}',pg.Rect(x+offset,y,left-8-offset,23),GOLD,bold=True)
    label(t,fitting_text(sim,item,piece) or summary(item),pg.Rect(x+offset,y+26,left-8-offset,23),size=14)
    if len(items)>1:
        button(t,(x,y+h-32,37,30),'<','UI_ACTION:prev')
        button(t,(x+43,y+h-32,37,30),'>','UI_ACTION:next')
    text='Ready' if slot=='hand' else 'Fit pair' if item.equip_slot in PAIRS else 'Equip'
    if slot in SIDED and item.equip_slot not in PAIRS:
        text='Equip '+slot.split('_')[0]
    if slot=='hand' and sim.entities.get(pid,Inventory).count(item.id)>1:
        from worldseed.systems.gear_appearance import hand_pieces
        if hand_pieces(sim.state,item.id):
            text='Compare'
    button(t,(x+88,y+h-32,min(170,left-98),30),text,'UI_ACTION:fit',prominent=True)
    cmds['fit']=ReadyWeaponCommand(pid,item.id) if slot=='hand' else EquipCommand(pid,item.id,slot)
    return cmds

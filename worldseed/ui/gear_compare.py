"""One detached inspection card for packs, storage, district chests and bodies."""
from worldseed.systems import gear_slots
from worldseed.systems.gear_appearance import worn_piece
from worldseed.systems.gear_traits import is_gear
from worldseed.systems.recovered_gear import next_piece
from .field_style import CREAM, GOLD, INK, RULE, diamond, face
from .gear_text import RARITY, trait_name

MUTED = (185, 200, 172)
GAIN, LOSS = (138, 230, 162), (255, 146, 122)


def _stats(sim, item, piece):
    effects = sim.artifacts.describe_effects(piece) if piece else {}
    values = {}
    if item.weapon_damage:
        values["Damage"] = max(1, item.weapon_damage*effects.get("damage_percent",100)//100)
        values["Reach"] = item.reach
    if item.shield_type:
        values["Block"] = item.shield_block
        values["Stability"] = item.shield_stability
        values["Coverage"] = item.shield_melee_coverage
    elif item.equip_slot:
        values["Armor"] = round(item.armor*effects.get("armor_percent",100)/100, 2)
        values["Warmth"] = item.insulation
    if item.category == "tool":
        percent = effects.get("tool_percent", 100)
        values["Tool power"] = percent
        base = item.quality("mine")
        if "pick" in item.tags:
            base = max(base, item.tool_power or 1)
        if base:
            values["Mining rating"] = gear_slots.scaled_power(base, percent)
    values["Durability"] = effects.get("durability_percent",100)
    values["Condition"] = piece.condition if piece else 100
    values["Trade value"] = effects.get("value_percent",100)
    return values


def inspect(sim, registry, item, piece, count):
    if not is_gear(item):
        return {}
    state = sim.state
    worn = state.player_equipment
    if item.equip_slot:
        keys = [gear_slots.storage_key(worn, side) for side in gear_slots.fits(item)]
        matches = [(key, worn.get(key)) for key in dict.fromkeys(keys)]
    else:
        matches = [("hand", gear_slots.in_hand(state))]
    comparisons = []
    for slot, iid in matches:
        current = registry.items.get(iid)
        if current:
            equipped = worn_piece(state, slot, iid)
            comparisons.append((slot.replace("_"," ").title(), equipped.name if equipped else current.name,
                                _stats(sim,current,equipped)))
    mark = piece.components.get("gear",{}) if piece else {}
    material = piece.material if piece else item.material
    mat = registry.materials.get(material)
    return dict(title=piece.name if piece else item.name, iid=item.id, count=count,
                finish=material or "", material=mat.name if mat else "", quality=piece.quality if piece else None,
                rarity=mark.get("rarity","Common"), stats=_stats(sim,item,piece), equipped=comparisons,
                traits=[(trait_name(stat).capitalize(), n)
                        for stat,n in mark.get("traits",{}).items()])


def loot(sim, owner, iid, count, origin=""):
    item = sim.registry.items.get(iid)
    if not is_gear(item):
        return {}
    return inspect(sim,sim.registry,item,next_piece(sim,owner,item,count,origin),count)


def _number(stat, value, sign=False):
    if value is None:
        return "—"
    suffix = "%" if stat in ("Condition","Durability","Tool power","Trade value","Coverage","Stability") else ""
    return (f"{value:+g}" if sign else f"{value:g}") + suffix


def draw(t, card, anchor):
    """Place beside the hovered row. Do not register hits or change selection."""
    if not card:
        return
    pg, screen = t.pg, t.screen
    bounds = screen.get_rect().inflate(-12,-12)
    w = min(398,bounds.w)
    color = RARITY.get(card["rarity"], CREAM)
    small, normal, title = face(t,14), face(t,16), face(t,18,bold=True)
    traits, stats, worn = card["traits"], card["stats"], card["equipped"]
    lines = t._wrap_pixel_text(card["title"],title,w-116)[:2]
    head = 88 + 22*(len(lines)-1)
    h = head + 23*len(traits) + max(1,len(worn))*23 + 40 + 23*len(stats)
    box = pg.Rect(anchor.right+9,anchor.centery-h//2,w,min(h,bounds.h))
    if box.right>bounds.right:
        box.right=anchor.left-9
    box.clamp_ip(bounds)
    old = screen.get_clip()
    screen.set_clip(box)
    pg.draw.rect(screen,(9,21,19),box,border_radius=8)
    pg.draw.rect(screen,color,box,2,border_radius=8)
    pg.draw.rect(screen,(51,64,50),box.inflate(-10,-10),1,border_radius=5)
    x,y,right = box.x+16,box.y+12,box.right-16
    def text(s, left, top, ink=CREAM, font=normal, end=None):
        image = font.render(t._fit_ui_text(s,font,(end or right)-left),True,ink)
        screen.blit(image,(left,top))
    def aligned(s, edge, top, ink):
        image = normal.render(s,True,ink)
        screen.blit(image,(edge-image.get_width(),top))
    icon = pg.Rect(x,y+4,57,57)
    pg.draw.rect(screen,(34,52,43),icon,border_radius=6)
    t._panel_item_icon(card["iid"],icon.inflate(-6,-6),card["finish"])
    tx = icon.right+11
    meta = [card["rarity"].upper(), card["material"]]
    if card["quality"] is not None:
        meta.append(f"Q{card['quality']}")
    if card["count"]>1:
        meta.append(f"1 of {card['count']}")
    text("  ·  ".join(filter(None,meta)),tx,y,color,small)
    for j,line in enumerate(lines):
        text(line,tx,y+21+j*22,color,title)
    y=box.top+head-11
    for stat,amount in traits:
        diamond(pg,screen,x+4,y+9,4,color)
        text(f"+{amount}%  {stat}",x+17,y,GAIN)
        y+=23
    pg.draw.line(screen,RULE,(x,y+3),(right,y+3))
    y+=10
    for i,(slot,label,_) in enumerate(worn):
        prefix = f"{slot}  ·  " if len(worn)>1 else "Equipped  ·  "
        text(prefix+label,x,y,GOLD,small)
        y+=23
    if not worn:
        text("Nothing equipped in this slot",x,y,MUTED,small)
        y+=23
    col = right-75*len(worn)
    text("ATTRIBUTE",x,y,MUTED,small)
    text("ITEM",col-36,y,MUTED,small)
    for i,(slot,_,_) in enumerate(worn):
        text(("vs "+slot.split()[0]) if len(worn)>1 else "Change",col+9+i*75,y,MUTED,small)
    y+=21
    for i,(stat,value) in enumerate(stats.items()):
        if i%2==0:
            pg.draw.rect(screen,(26,45,38),(x-4,y-1,w-24,23))
        text(stat,x,y)
        aligned(_number(stat,value),col,y,CREAM)
        for j,(_,_,reference) in enumerate(worn):
            other = reference.get(stat)
            diff = round(value-other,2) if other is not None else None
            ink = MUTED if not diff else GAIN if diff>0 else LOSS
            aligned(_number(stat,diff,True) if diff else "—" if diff is None else "=",col+75*(j+1),y,ink)
        y+=23
    screen.set_clip(old)
    return box

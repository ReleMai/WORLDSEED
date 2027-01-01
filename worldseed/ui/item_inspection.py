"""Readable item hierarchy. Color reinforces a written grade and theft record."""
from .field_style import CREAM, GOLD

RED = (255,101,89)
GRADES = ((90, "Masterwork", GOLD),(75,"Exceptional",(221,176,255)),
          (55,"Fine",(139,207,255)),(35,"Sound",(156,232,175)),(0,"Rough",(212,194,180)))


def grade(m):
    if m.get("quality") is None:
        return "",CREAM
    return next(((m.get("ore_label") or label, ink) for threshold,label,ink in GRADES if m["quality"]>=threshold),("",CREAM))


def color(m):
    from .gear_text import RARITY
    return RARITY.get(m.get("rarity"), grade(m)[1])


def mark(t,r,m):
    if m.get("stolen"):
        t.pg.draw.rect(t.screen,RED,r,2,border_radius=7)
        t.pg.draw.polygon(t.screen,RED,[(r.x+5,r.y+4),(r.x+17,r.y+4),(r.x+5,r.y+16)])


def stack_colors(t, r, variants):
    from worldseed.presentation.material_finishes import color
    for index,(material,_) in enumerate(variants[:6]):
        y = r.y + 10 + index * 9
        t.pg.draw.circle(t.screen, (12,20,21), (r.x+10,y), 5)
        t.pg.draw.circle(t.screen, color(material), (r.x+10,y), 4)


def description(m,iid):
    label,ink=grade(m)
    ink=color(m)
    book=m.get("book_uid")
    name=m.get("name",iid).split(" · Stolen")[0]
    result=[("book",m,name,ink) if book else ("item",m.get("iid",iid),name,ink,m.get("finish",""))]
    def line(text,tint=CREAM):
        if text:
            result.append(("text",text,tint))
    detail=m.get("detail_lines",[])
    for entry in detail:
        if str(entry).startswith("Stolen"):
            line(entry,RED)
    if label:
        condition = m.get("condition")
        if m.get('rarity') or m.get('variants'):
            label='Quality'
        line(f"{label}  ·  {m['quality']}/100" + (f"   ·   {condition}% intact" if condition is not None else ""),ink)
    line(m.get('gear_line'),GOLD)
    if m.get('variants'):
        line('Materials in this stack',GOLD)
        for index,(material,qty) in enumerate(m['variants']):
            title=material.removeprefix('core:').replace('_',' ').title() or 'Standard'
            held = '  ·  In hand' if index==0 and m.get('in_hand') else ''
            result.append(('item',iid,f'{title} ×{qty}{held}',GOLD if index==0 else CREAM,material))
    line(m.get("description",""))
    muted=(211,191,161)
    line(f"{m.get('count',0)} carried   ·   {m.get('unit_mass_kg',0):g} kg   ·   {m.get('unit_volume_l',0):g} L each",muted)
    stats=[]
    for field,title in (("armor","Armor"),("insulation","Warmth"),("weapon_damage","Damage"),("tool_power","Power")):
        if m.get(field):
            stats.append(f"{title}  {m[field]}")
    if stats:
        line("    ·    ".join(stats),GOLD)
    sections={"IN USE":[],"MATERIALS":[],"CRAFTSMANSHIP":[]}
    for entry in map(str,detail):
        if entry == m.get('gear_line'):continue
        if not entry or entry.startswith(("Stolen","Individual durable items:", "Equipment:", "Roles:")):continue
        if entry.startswith("Made from:") and m.get("material")==entry[10:].strip():continue
        if entry.startswith("Effective quality"):
            entry=entry.partition(" | ")[2]
        group=("CRAFTSMANSHIP" if ("condition " in entry or "×" in entry and "Durability" in entry or entry.startswith("Input:"))
               else "MATERIALS" if entry.startswith(("Material","Made from","Crafting material")) else "IN USE")
        if entry not in sections[group]:sections[group].append(entry)
    for heading,entries in sections.items():
        if entries:
            line("—  "+heading,GOLD)
            for entry in entries:
                line(entry.replace(" | ","  ·  "),muted)
    return result

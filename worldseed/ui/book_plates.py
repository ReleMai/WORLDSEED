"""Printed specimen plates for recipe books and illustrated reading copies."""
from dataclasses import dataclass
import math

from worldseed.systems.reading import anthology
from worldseed.ui.field_style import diamond

GOLD = (181, 132, 61)
FOIL = (218, 185, 123)
LEAF = (70, 103, 84)
LIGHT = (131, 146, 107)
RUST = (160, 65, 43)

# A work on a trade can accept several materials. Show the specimen called
# out in the text when available, while the printed key states the real tag.
SPECIMENS = {
    "cordage_stock": "brush", "line_stock": "plant_cordage",
    "short_haft": "stout_branch", "shaft_material": "stout_branch",
    "sharp_edge": "stone_flake", "binding_material": "plant_cordage",
    "textile_fiber": "fiber", "wood_stock": "wood", "fiber_source": "brush",
    "fibrous_plant": "reed_bundle", "fine_fiber_source": "cotton_grass_tuft",
    "cordage": "plant_cordage", "spinnable_plant_fiber": "fiber", "plant_material": "brush",
}
ESSAY_PLATES = {
    "tech:steelmaking": ("town", "steel_billet", "Two bars from the same bloom"),
    "knowledge:crop_rotation": ("fields", "wheat", "The resting field"),
    "knowledge:preservation": ("snow", "rack_dried_fish", "Provisions for the high winter"),
    "knowledge:surveying": ("bridge", "compass", "Two lights across a ravine"),
    "knowledge:medicine": ("town", "book", "The ward clerk’s register"),
    "knowledge:hydraulics": ("mill", "flour", "The mill on the upper stream"),
}


@dataclass(frozen=True)
class Plate:
    subject: str
    materials: tuple[str, ...] = ()
    scene: str = ""
    caption: str = ""
    primer: bool = False


def for_book(sim, book):
    from worldseed.systems.language_books import locked
    if locked(sim.state,book,anthology().get(book.knowledge)):
        return None
    if book.knowledge.startswith("recipe:"):
        recipe = sim.registry.recipes.get(book.knowledge[7:])
        if not recipe or not recipe.outputs:
            return None
        materials = list(recipe.inputs)
        for tag in recipe.input_tags:
            candidate = "core:" + SPECIMENS.get(tag,"")
            if candidate in sim.registry.items and tag in sim.registry.items[candidate].tags:
                materials.append(candidate)
        return Plate(next(iter(recipe.outputs)), tuple(materials))
    row = anthology().get(book.knowledge)
    if row and row.get("scene"):
        return Plate(row["figure"], scene=row["scene"], caption=row["caption"],
                     primer=bool(row.get("language")))
    scene, subject, caption = ESSAY_PLATES.get(book.knowledge, ("forest","book","The scribe’s copy"))
    return Plate(subject, scene=scene, caption=caption)


def _wreath(term, cx, cy, r, span):
    """Ochre compass rose framed by a pair of hand-coloured bay sprigs."""
    pg, s = term.pg, term.screen
    for i in range(48):
        a = i * math.tau / 48
        ca, sa = math.cos(a), math.sin(a)
        lo, hi = r*.75, r*(1 if i%4 else 1.10)
        pg.draw.line(s, FOIL, (cx+lo*ca,cy+lo*sa),(cx+hi*ca,cy+hi*sa))
    pg.draw.circle(s,GOLD,(cx,cy),round(r*.94),1)
    pg.draw.circle(s,FOIL,(cx,cy),round(r*.74),1)
    for sign in (-1,1):
        start = cx + sign*(r+6)
        width = max(0,min(span*.46-r-10, r*1.8))
        if width < 16:
            continue
        def branch(t):
            return start+sign*t*width, cy + r*(.22-.35*t-.22*t*t)
        pg.draw.lines(s,LEAF,False,[branch(i/8) for i in range(9)],2)
        for i in range(1,8):
            x,y=branch(i/9)
            upper = i%2
            dx=sign*width*(.19 if upper else .23)
            dy=r*(-.37 if upper else .16)
            points=[(x,y),(x+dx*.3-sign*3,y+dy*.62-2),(x+dx,y+dy),
                    (x+dx*.73+sign*3,y+dy*.33+2)]
            pg.draw.polygon(s, LEAF if upper else LIGHT,points)
            pg.draw.line(s,(221,203,148),(x,y),(x+dx*.74,y+dy*.74))
        for t in (.18,.53,.91):
            x,y=branch(t)
            pg.draw.circle(s,RUST,(int(x),int(y+1)),3 if r>45 else 2)
        x,y=branch(1)
        diamond(pg,s,int(x),int(y),4,GOLD)


def print_specimen(term, area, items):
    """A central outcome plate, or a row of materials in recipe order."""
    pg,screen=term.pg,term.screen
    n=len(items)
    if n == 0:
        return
    cy = area.centery
    r = min((area.h-12)//2,area.w//(n*2)-8)
    if r<7:
        return
    if n==1:
        _wreath(term, area.centerx, cy, r, area.w)
    step=min(2*r+24,area.w//n)
    for index,iid in enumerate(items):
        cx=area.centerx+round((index-(n-1)/2)*step)
        if n>1:
            pg.draw.circle(screen,FOIL,(cx,cy),r,1)
            pg.draw.arc(screen,GOLD,(cx-r+3,cy-r+3,2*r-6,2*r-6),.2,math.pi-.2,1)
            if index:
                diamond(pg,screen,cx-step//2,cy,4,LEAF)
        size=round(r*1.52)
        target=pg.Rect(0,0,size,size)
        target.center=(cx,cy)
        term._panel_item_icon(iid,target)


def print_scene(term, area, plate):
    from worldseed.ui.book_engraving import vignette
    from worldseed.ui.book_spread import _label, _rule
    if area.w < 60 or area.h < 55:
        return
    image_area = term.pg.Rect(area)
    if area.h>210:
        image_area.h -= 44
    vignette(term, image_area, plate)
    if area.h>210:
        y=min(image_area.bottom+5, image_area.centery+image_area.w*0.43+8)
        _rule(term,area.inflate(-int(area.w*.45),0),int(y))
        _label(term,plate.caption,(area.centerx,int(y)+22),15,LEAF,area.w-18,
               center=True,display=True)

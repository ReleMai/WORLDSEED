"""Illustrated station signs and a preview of the current order. No station queries."""
from .guild_art import icon
from .forester_hud import label
from .field_style import CREAM
from .recipe_picker import finish_id

# Each sign pairs the trade's own stock and product names with the recipe ledger.
SIGNS = {
    'core:campfire': ('Ingredients', 'Hearth'),
    'core:forge': ('Stock', 'Metalwork'),
    'core:workbench': ('Materials', 'Joinery'),
    'core:millstone': ('Grist', 'Ground goods'),
    'core:bakery_oven': ('Ingredients', 'Baked goods'),
    'core:butcher_table': ('Dressing', 'Cuts'),
    'core:tanning_frame': ('Materials', 'Tannery'),
    'core:loom': ('Fibers', 'Textiles'),
    'core:pottery_wheel': ('Materials', 'Pottery'),
    'core:brewery_vat': ('Ingredients', 'Brew'),
    'core:herbalist_table': ('Ingredients', 'Preparation'),
    'core:masonry_bench': ('Stock', 'Stonework'),
    'core:smoke_rack': ('Ingredients', 'Cure'),
}


def _part(term, area, title, part, count, tint):
    name = str(part.get('name') or title)
    iid = None if part.get('tag') else part.get('id')
    if iid:
        term._panel_item_icon(iid, term.pg.Rect(area.x, area.y+3, 34, 34),finish_id(part))
        area.x += 38
        area.w -= 38
    label(term, term.pg.Rect(area.x, area.y, area.w, 18), title + '   ' + count, 13, tint, left=True)
    label(term, term.pg.Rect(area.x, area.y+18, area.w, 21), name, 15, CREAM, left=True)


def sign(term, area, data, recipe, accent):
    """The first missing requirement takes precedence over the first stocked one."""
    pg, screen = term.pg, term.screen
    sid = data.get('station_id')
    art = sid.split(':')[1] if sid in SIGNS else 'workbench'
    plate = pg.Rect(area.x, area.y, 80, 80)
    bg = tuple((v+2*base)//6 for v, base in zip(accent, (27,45,36)))
    pg.draw.rect(screen, bg, plate, border_radius=9)
    pg.draw.rect(screen, accent, plate, 1, border_radius=9)
    screen.blit(icon(pg, art, 70), (plate.x+5, plate.y+5))
    band = pg.Rect(plate.right+8, area.y+35, area.w-244, 44)
    pg.draw.rect(screen, (16,32,29), band, border_radius=3)
    query = data.get('query')
    inputs = (recipe or {}).get('inputs') or []
    outputs = (recipe or {}).get('outputs') or []
    if query or not inputs or not outputs:
        profile = data.get('profile') or {}
        text = f'Matching “{query}” · Search again to clear' if query else profile.get('purpose')
        term._panel_text(text or 'Move beside a workstation to use it.', band.inflate(-12,-4), max_lines=2)
        return
    source = next((row for row in inputs if row.get('have',0) < row.get('need',0)), inputs[0])
    names = SIGNS.get(sid, ('Supplies', 'Result'))
    width = (band.w-42)//2
    have, need = source.get('have',0), source.get('need',0)
    ink = term._theme['good' if have >= need else 'danger']
    _part(term, pg.Rect(band.x+5, band.y+2, width, 40), names[0], source, f'{have}/{need}', ink)
    result = outputs[0]
    _part(term, pg.Rect(band.centerx+15, band.y+2, width, 40), names[1], result,
          f"×{result.get('qty',1)}", CREAM)
    x, y = band.center
    pg.draw.line(screen, accent, (x-10,y), (x+5,y), 2)
    pg.draw.polygon(screen, accent, ((x+2,y-5),(x+10,y),(x+2,y+5)))



def materials(term, area, recipe):
    """Up to three stocked or missing ingredients. The full list stays in Details."""
    rows = recipe.get('inputs') or ()
    for index, row in enumerate(rows[:3]):
        cell = term.pg.Rect(area.x+index*53, area.y+4, 48, area.h-8)
        have, need = row.get('have', 0), row.get('need', 0)
        ink = term._theme['good' if have >= need else 'danger']
        term.pg.draw.rect(term.screen, (18,33,30), cell, border_radius=4)
        art = term.pg.Rect(cell.x+4, cell.y+1, 40, 40)
        if row.get('id') and not row.get('tag'):
            term._panel_item_icon(row['id'], art)
        else:
            # A role can accept many items. Avoid implying one is mandatory.
            role = (row.get('name') or 'Any').removeprefix('Any ').removesuffix(' source')
            for line, word in enumerate(role.title().split(' ', 1)):
                box = art if ' ' not in role else term.pg.Rect(art.x-3, art.y+line*19, art.w+6, 20)
                label(term, box, word, 12, CREAM)
        count = term.pg.Rect(cell.x, cell.bottom-20, cell.w, 18)
        label(term, count, f'{have}/{need}', 13, ink)
        if cell.collidepoint(term._last_mouse):
            unit = ' ' + row['unit_label'] if row.get('unit_label') else ''
            text = f"{row.get('name', '')} · {have}/{need}{unit}"
            tip = term.pg.Rect(cell.x, cell.bottom+3, term.small_font.size(text)[0]+20, 25)
            term._crafting_tab_tooltip = (text, tip)
    if len(rows)>3:
        label(term, term.pg.Rect(area.x+157, area.y, 31, area.h), f'+{len(rows)-3}', 12, CREAM)

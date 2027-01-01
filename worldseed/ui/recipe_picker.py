"""Clickable product types and material choices for the two order views."""
from .field_style import CREAM, GOLD, INK, RULE, SELECT
from .fieldbook import tab
from .forester_hud import label
from .material_choices import PREFERENCES, piece_label


def _hint(term, box, message):
    if box.collidepoint(term._last_mouse):
        width = min(term.screen.get_width()-8, term.small_font.size(message)[0]+20)
        text = term._fit_ui_text(message, term.small_font, width-14)
        term._crafting_tab_tooltip = text, term.pg.Rect(box.x,box.bottom+5,width,25)


def type_bar(term, area, data):
    """Keep the selected type visible when the panel or station changes."""
    types = data.get('types') or ()
    if len(types) < 2:
        return False
    current = data.get('selected_type', 'all')
    selected = next((i for i,row in enumerate(types) if row[0] == current),0)
    available = area.copy()
    first = 0
    if len(types) * 68 > area.w:
        capacity = max(1,(area.w - 56)//74)
        first = selected//capacity * capacity
        prev_key = types[first-1][0]
        next_key = types[(first+capacity) if first+capacity < len(types) else 0][0]
        term._button((area.x,area.y,25,area.h), '‹', 'UI_ACTION:type:'+prev_key)
        term._button((area.right-25,area.y,25,area.h), '›', 'UI_ACTION:type:'+next_key)
        available.inflate_ip(-56,0)
        types = types[first:first+capacity]
    for i,(key,title,count) in enumerate(types):
        left = available.x + i*available.w//len(types)
        right = available.x + (i+1)*available.w//len(types)
        box = term.pg.Rect(left,area.y,right-left-2,area.h)
        text = f'{title} {count}' if box.width >= 100 or key == 'all' else title
        tab(term, box, text, key==current, 'UI_ACTION:type:'+key, size=13 if box.width<91 else 15)
        _hint(term, box, f'{title} · {count} learned')
    return True


def finish_id(output):
    return (output.get('material') or '') if output.get('show_finish',True) else ''


def material_bar(term, area, recipe):
    """Give each available order a direct hit target, including at minimum size."""
    from worldseed.presentation.material_finishes import color
    choices = recipe.get('material_choices') or ()
    if not choices:
        return 0
    pg,screen = term.pg,term.screen
    rows = 2 if area.w < 58*len(choices) else 1
    columns = (len(choices)+rows-1)//rows
    large = area.h >= 275 and rows == 1
    height = 83 if large else 44 if area.h >= 132+rows*43 else 27
    for i,choice in enumerate(choices):
        row,column = divmod(i,columns)
        left = area.x + column*(area.w+4)//columns
        right = area.x + (column+1)*(area.w+4)//columns-4
        box = pg.Rect(left,area.y+row*(height+4),right-left,height)
        key = choice.get('key', choice['preferences'][0])
        active = recipe.get('material_preference','auto') in choice['preferences']
        hover = box.collidepoint(term._last_mouse)
        result = (choice.get('outputs') or [{}])[0]
        material = finish_id(result)
        tone = color(material) if material else RULE
        pg.draw.rect(screen,SELECT if active else (43,72,60) if hover else INK,box,border_radius=5)
        pg.draw.rect(screen,GOLD if active else CREAM if hover else RULE,box,2 if active else 1,border_radius=5)
        pg.draw.line(screen,tone,(box.x+6,box.y+3),(box.right-7,box.y+3),3)
        if large and result.get('id'):
            art = pg.Rect(0,box.y+5,46,44)
            art.centerx = box.centerx
            term._panel_item_icon(result['id'],art,material)
        text = choice.get('label',PREFERENCES.get(key,key))
        short = {'crude_metal':'Crude', 'refined':'Refined','recovered':'Reused','wood':'Wood'}
        name = short.get(key,text) if box.w < 97 else text
        title = pg.Rect(box.x+1,box.y+(46 if large else 5),box.w-2,18)
        label(term,title,name,14 if box.w>=65 else 12,GOLD if active else CREAM)
        maximum = choice.get('max_batches',0)
        grade = result.get('quality')
        smaller = choice.get('batches',1) < recipe.get('batches',1)
        if height>28:
            caption = f'Max {maximum}' if smaller or grade is None else f'Q{grade}'
            label(term,title.move(0,16),caption,12,term._theme['danger' if smaller else 'muted'])
        term._ui_target(box,'UI_ACTION:material:'+key)
        if hover:
            cost = ', '.join(piece_label(piece) for piece in choice.get('changed',()))
            _hint(term,box,' · '.join(p for p in (text, f'Max {maximum}', cost) if p))
    return rows*(height+4) + 4

"""The pack's piece list and two-column equipment comparison."""
from .field_style import CREAM, GOLD, RULE, face
from .hand_picker import measure
from .leatherwork import button, pocket
from .town_windows import label


MUTED = (206, 191, 164)
MINT = (139, 220, 172)
CORAL = (255, 144, 117)
RARITY = {'Masterwork': GOLD, 'Rare': (215, 169, 245), 'Uncommon': (147, 209, 244)}


def capacity(t):
    panel = t._floating_panel_state('inventory_unified')
    return max(1, (panel['h'] - 152) // (62 if panel['w'] < 810 else 77))


def _card(t, rect, iid, row, heading, active):
    pg = t.pg
    pocket(t, rect, well=True)
    if active:
        pg.draw.line(t.screen, GOLD, rect.topleft, rect.topright, 2)
    size = 13 if rect.w < 188 else 16
    def caption(text, top, color, bold=False):
        label(t, text, pg.Rect(rect.x+4, top, rect.w-8, size+5), color,
              center=True, size=size, bold=bold)
    caption(heading, rect.top+4, GOLD if active else MUTED, True)
    name = row['name']
    lines = t._wrap_pixel_text(name, face(t, size), rect.w-14)
    line = size+4
    start = rect.bottom-10-(len(lines)+1)*line
    side = max(16,min(136, start-rect.y-24))
    icon = pg.Rect(0,0,side,side)
    icon.center = rect.centerx, (rect.y+24+start)//2
    t._panel_item_icon(iid, icon, row['material'])
    for i, text in enumerate(lines):
        caption(text, start+line*i, CREAM)
    rarity = row['rarity']
    source = row['origin'] if rect.w > 175 else ''
    caption(' · '.join(filter(None,(rarity, source))), rect.bottom-line-6, RARITY.get(rarity, MUTED))


def draw(t, selected, start, data):
    pg = t.pg
    x,y,w,h,cx,cy,cw = t._floating_feature_shell('inventory_unified','Compare','Compare equipment',
                                                 show_heading=False)
    t._panel_reset_input_regions()
    copies, iid = data['copies'], data['iid']
    current = start+selected
    reference = data['reference']
    before, after = copies[reference], copies[current]
    narrow = w < 810
    left = pg.Rect(cx+4,cy+4,int(cw*.39),h-138)
    area = pg.Rect(left.right+16,left.y,cx+cw-left.right-20,left.h)
    page = capacity(t)
    end = min(len(copies), start+page)
    label(t, f'In pack   ·   {start+1}–{end} of {len(copies)}', pg.Rect(left.x,left.y,left.w,26),
          GOLD, size=15, bold=True)
    pitch = min(90,(left.h-32)//page)
    for i in range(start,end):
        row = copies[i]
        rect = pg.Rect(left.x,left.y+32+(i-start)*pitch,left.w,pitch-5)
        pocket(t,rect,i==current,hover=rect.collidepoint(t._last_mouse),raised=True)
        side = min(rect.h-8, 41 if narrow else 63)
        icon = pg.Rect(rect.left+3,rect.centery-side//2,side,side)
        t._panel_item_icon(iid,icon,row['material'])
        text = pg.Rect(icon.right+4,rect.y+3,rect.right-icon.right-11,rect.h-6)
        q = row['stats']['Quality']
        grade = f'Q{q}' if q is not None else 'Plain'
        status = 'In hand' if row['held'] else 'Broken' if not row['stats']['Condition'] else row['rarity']
        band = text.h//2
        label(t, row['name'], pg.Rect(text.x,text.y,text.w,band), CREAM, size=13 if narrow else 16)
        tail = f"{grade} · {row['stats']['Condition']}% · {status}"
        label(t,tail,pg.Rect(text.x,text.y+band,text.w,band),GOLD if i==current else
              MINT if row['held'] else RARITY.get(status,MUTED),size=12 if narrow else 14)
        t._ui_target(rect,'UI_ACTION:focus:'+str(i))
    footer = y+h-57
    if len(copies)>page:
        button(t,(left.x,footer,64,30),'Prev','PGUP',enabled=start>0)
        button(t,(left.right-64,footer,64,30),'Next','PGDN',enabled=end<len(copies))
    else:
        label(t,'Arrow keys to compare' if narrow else 'Select a piece to preview its stats.',
              pg.Rect(left.x,footer,left.w,30), MUTED,size=14)
    stats = after['stats']
    compact = area.h < 410 or narrow
    row_h = min(47, max(19, (area.h-140)//(len(stats)+2)))
    notes = 0 if compact else 58
    card_h = min(255,area.h-row_h*(len(stats)+1)-notes-7)
    col = (area.w-8)//2
    for i, piece in enumerate((before,after)):
        rect = pg.Rect(area.x+i*(col+8),area.y,col,card_h)
        heading = 'Selected' if i else 'In hand' if piece['held'] else 'Reference'
        _card(t,rect,iid,piece,f'{heading}   #{(current if i else reference)+1}',i==1)
    top = area.y+card_h+5
    size = 13 if compact else 16
    # Differences in multipliers and condition are displayed in percentage points.
    for i, key in enumerate(['Stat',*stats]):
        labels = ['Stat', 'Before', 'Selected', 'Change']
        tint = MUTED
        if i:
            a,b = before['stats'][key],stats[key]
            delta = b-a if a is not None and b is not None else 0
            tint = MINT if delta>0 else CORAL if delta<0 else MUTED
            suffix = '' if key in ('Damage','Quality') else ' pp'
            labels = [key,measure(key,a),measure(key,b),f'{delta:+d}{suffix}' if delta else '—']
        rect = pg.Rect(area.x,top+row_h*i,area.w,row_h)
        pg.draw.line(t.screen,RULE,rect.bottomleft,rect.bottomright)
        for j, (a,b) in enumerate(((0,34),(34,55),(55,79),(79,100))):
            box = pg.Rect(rect.x+a*rect.w//100,rect.y,(b-a)*rect.w//100,rect.h)
            label(t,labels[j],box,GOLD if not i else tint if j==3 else CREAM if j!=1 else MUTED,
                  size=size,bold=j==2 or not i,center=j!=0)
    if notes:
        text = '   ·   '.join(f'{k} +{v}%' for k,v in after['traits']) or 'No special bonuses'
        label(t,text,pg.Rect(area.x,rect.bottom+5,area.w,27),GOLD,size=15)
        label(t,'Changes in percentages use percentage points (pp).',
              pg.Rect(area.x,rect.bottom+32,area.w,22),MUTED,size=13)
    button(t,(area.x,footer,col,32),'Set reference','UI_ACTION:pin',enabled=current!=reference)
    enabled = after['stats']['Condition'] > 0
    button(t,(area.x+col+8,footer,col,32),'Equip [Enter]' if enabled else 'Broken',
           'UI_ACTION:equip',enabled=enabled,prominent=True)
    pg.display.flip()
    t.clock.tick(120)

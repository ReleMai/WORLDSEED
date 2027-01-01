"""Shared fittings for the field windows and title panels. All sizes are logical pixels."""
from .field_style import CREAM, GOLD, DEEP, RULE, SELECT, diamond
from .forester_hud import _band, BRASS, label
from .gpu_hud import _icon

MARKS = {
    'crafting':'crafting', 'encounter':'aggressive', 'inventory_unified':'inventory',
    'gear':'gear', 'character':'health', 'atlas':'map', 'container_inventory':'inventory',
    'build_catalog':'build', 'npc_dialogue':'actions', 'conversation':'actions',
    'market':'world', 'caravan':'world', 'strongbox':'inventory',
}


def frame(t, rect, heading=0):
    """Preserve the PixelLab wood and metal corners around a dark, quiet interior."""
    inner = _band(t,rect,corner=18)
    t.screen.fill(DEEP,inner)
    t.pg.draw.rect(t.screen,RULE,inner,1)
    if heading:
        head = inner.inflate(-2,0)
        head.y += 1
        head.h = heading-10
        t.screen.fill((43,62,46),head)
        t.pg.draw.line(t.screen,BRASS,head.bottomleft,head.bottomright)
        diamond(t.pg,t.screen,*head.midbottom,4,GOLD)
    return inner


def close(t, center, token='ESC', diameter=30):
    r = t.pg.Rect(0,0,diameter,diameter)
    r.center=center
    for radius,col in ((diameter//2,(226,177,101)), (diameter//2-2,
            (169,65,37) if r.collidepoint(t._last_mouse) else (118,49,34))):
        t.pg.draw.circle(t.screen,col,center,radius)
    x,y=center
    for d in (-5,5):
        t.pg.draw.line(t.screen,CREAM,(x-5,y+d),(x+5,y-d),2)
    t._ui_target(r,token)


def heading(t, box, name, icon):
    size = min(box.h,54)
    mark = t.pg.Rect(box.x,box.centery-size//2,size,size)
    _icon(t,icon,mark)
    line = t.pg.Rect(mark.right+6,box.y,max(1,box.w-size-6),box.h)
    if line.w > 24:
        font = t.title_font
        ink = font.render(t._fit_ui_text(str(name),font,line.w-4),True,CREAM)
        t.screen.blit(ink,ink.get_rect(midleft=(line.x+2,line.centery)))


def tab(t, rect, text, selected, token, *, size=16, art=None):
    hover = rect.collidepoint(t._last_mouse)
    if selected or hover:
        t.screen.fill(SELECT if selected else (42,63,47),rect)
    title = rect.inflate(-6, 0)
    if art and title.w >= 125:
        from .guild_art import icon
        t.screen.blit(icon(t.pg, art, 26), (title.x+3, title.centery-13))
        title.x += 28
        title.w -= 28
    label(t,title,text,size,GOLD if selected else CREAM)
    t.pg.draw.line(t.screen, GOLD if selected else RULE,rect.bottomleft,
                   (rect.right-1,rect.bottom),2 if selected else 1)
    if selected:
        diamond(t.pg,t.screen,*rect.midbottom,3,GOLD)
    t._ui_target(rect,token)


def badge(t, center, diameter, iid, material=''):
    for pad, color in ((0,BRASS),(2,(53,39,23)),(4,(48,66,48))):
        t.pg.draw.circle(t.screen,color,center,diameter//2-pad)
    r=t.pg.Rect(0,0,diameter-12,diameter-12)
    r.center=center
    t._draw_item_icon(iid,r,material=material)
    for pt in (r.midtop,r.midbottom,r.midleft,r.midright):
        diamond(t.pg,t.screen,*pt,3,GOLD)

"""Matching inventory and worn-equipment panels. The grid owns its hit targets."""
from .field_style import CREAM, GOLD, DEEP, RULE, SELECT, diamond
from .fieldbook import close, frame as wood_frame, heading

THREAD = (146,123,77)
LINING = (16,29,23)
HONEY = GOLD


def _back(pg, size, gear):
    """One shared lining under the controls for both tabs."""
    panel=pg.Surface(size,pg.SRCALPHA)
    panel.fill(DEEP)
    pg.draw.rect(panel,(43,62,46),(0,0,size[0],44))
    pg.draw.line(panel,THREAD,(0,44),(size[0],44))
    return panel


def button(term, rect, label, token, *, enabled=True, prominent=False, destructive=False):
    term._button(rect,label,token,enabled=enabled,prominent=prominent,destructive=destructive)


def pocket(term, rect, active=False, *, hover=False, raised=False, well=False):
    pg,screen=term.pg,term.screen
    fill=SELECT if active else (47,64,47) if hover else LINING if raised else DEEP
    line=term._theme['accent'] if active else THREAD if hover else RULE if well or raised else (55,75,55)
    pg.draw.rect(screen,fill,rect)
    pg.draw.rect(screen,line,rect,2 if active else 1)
    if active and rect.h>40:
        for point in (rect.topleft,rect.topright,rect.bottomleft,rect.bottomright):
            diamond(pg,screen,*point,3,GOLD)


def frame(term, panel_id, title, rect, gear):
    pg,screen=term.pg,term.screen
    x,y,w,h=rect
    term._ui_target(pg.Rect(x+14,y+8,w-68,40),'UI_WINDOW_DRAG:'+panel_id)
    inside=wood_frame(term,rect)
    size=inside.inflate(-2,-2).size
    if getattr(term,'_pack_lining',None) is None or term._pack_lining.get_size()!=size:
        term._pack_lining=_back(pg,size,gear)
    screen.blit(term._pack_lining,inside.inflate(-2,-2))
    name = ('Worn equipment' if gear else 'Inventory')
    heading(term,pg.Rect(x+18,y+12,w-(300 if gear else 536),39),name,'gear' if gear else 'inventory')
    close(term,(x+w-41,y+32),'UI_ACTION:close_pack' if gear and panel_id=='inventory_unified' else 'ESC')
    grip=pg.Rect(rect.right-25,rect.bottom-24,18,18)
    for n in (6,11,16):
        pg.draw.line(screen,HONEY,(grip.right-n,grip.bottom),(grip.right,grip.bottom-n),2)
    term._ui_target(grip,'UI_WINDOW_RESIZE:'+panel_id)
    return x,y,w,h,x+16,y+(64 if gear else 57),w-32

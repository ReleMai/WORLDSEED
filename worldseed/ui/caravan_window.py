"""Floating trade panel using the actual leader, livery, cargo and purses."""
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.caravan_art import LIVERIES, caravan_surface, member
from .caravan_exchange import itinerary
from .field_style import CREAM, GOLD, RULE, tile
from .town_windows import label, paging


def _banner(t, view, area, coin):
    pg, screen = t.pg, t.screen
    leader = member(view, 'leader')
    dye = LIVERIES[leader.color]
    pg.draw.rect(screen, (19, 35, 36), area, border_radius=5)
    pg.draw.rect(screen, RULE, area, 1, border_radius=5)
    pg.draw.line(screen, dye, (area.x+7,area.y+2), (area.right-7,area.y+2), 3)
    for look, x in ((leader, area.x+49), (member(view, 'wagon', pose=Pose(-1, 1)), area.right-69)):
        art = caravan_surface(pg, look)
        shadow = pg.Rect(0, 0, 44 if look is leader else 90, 8)
        shadow.center = (x, area.bottom-10)
        pg.draw.ellipse(screen, (8, 20, 20), shadow)
        if look is not leader:
            art = pg.transform.smoothscale(art, (116, 96))
        screen.blit(art, art.get_rect(midbottom=shadow.center))
    x, y, w = area.x+95, area.y+6, area.w-220
    label(t, view.leader, pg.Rect(x,y,w,26), GOLD, size=21, display=True)
    label(t, itinerary(view), pg.Rect(x,y+28,w,21), bold=True)
    roster = ' · '.join(f'{n} {role}' + ('s' if n!=1 else '')
                        for n, role in ((view.wagons,'wagon'), (view.porters,'porter'), (view.guards,'guard')))
    label(t, roster, pg.Rect(x,y+49,w,20), (162,202,185))
    loaded = sum(n for _, n in view.goods)
    label(t, f'Cargo {loaded}/{view.capacity}    ·    Leader {view.wealth} copper    ·    You {coin} copper',
          pg.Rect(x,y+70,w,20), GOLD, size=14)


def draw(t, title, rows, selected, *, subtitle, page_start, total, data):
    pg = t.pg
    if data['step'] == 'caravan':
        title = 'Caravan leader'
    x,y,w,h,cx,cy,cw = t._floating_feature_shell('caravan','Roadside trade',title,show_heading=False)
    _banner(t, data['view'], pg.Rect(cx,cy,cw,106), data['coin'])
    cy += 108
    if data['step'] == 'caravan':
        subtitle = 'Road closed' if data['view'].blocked else ('Returning home' if data['view'].returning else 'Outbound')
        subtitle += '   /   Choose how to trade'
    elif data['step'] == 'goods':
        subtitle = 'Choose goods to see quantities and the full price.'
    label(t,subtitle,pg.Rect(cx+3,cy,cw-6,27),GOLD,bold=True)
    cy += 30
    step = min(65, max(30, (y+h-54-cy)//max(1,len(rows))))
    for i,row in enumerate(rows):
        r = pg.Rect(cx, cy+i*step, cw, step-5)
        tile(t,r,i==selected,hover=r.collidepoint(t._last_mouse),raised=i%2==0)
        left = r.x + 17
        if row.key in data['icons']:
            t._draw_item_icon(data['icons'][row.key], pg.Rect(r.x+10,r.y,r.h,r.h))
            left += r.h
        primary, _, detail = row.label.partition(' — ')
        width = r.right-left-12
        region = pg.Rect(left,r.y,width//2 if detail else width,r.h)
        label(t,primary,region,GOLD if i==selected else CREAM,size=16,bold=True)
        if detail:
            label(t,detail,region.move(width//2,0),(174,210,194))
        t._ui_target(r,f'UI_SELECT:{i}')
    paging(t,pg.Rect(cx,y+h-44,cw,28),page_start,len(rows),total)
    pg.display.flip()
    t.clock.tick(120)

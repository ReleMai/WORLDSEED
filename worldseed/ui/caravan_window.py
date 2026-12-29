"""Merchant's charter, spoken replies and a live two-purse order ledger."""
from worldseed.presentation.caravan_art import leader_portrait
from .caravan_exchange import COIN, itinerary
from .field_style import CREAM, GOLD, diamond, face
from .town_windows import label

LEATHER = (51, 32, 30)
WINE = (106, 43, 42)
BRASS = (186, 132, 69)
PAPER = (237, 215, 173)
INK = (54, 35, 29)
SEPIA = (112, 75, 47)
RUBY = (130, 50, 39)
OLIVE = (42, 84, 70)
ITEMS = {'buy':'core:copper_coin','sell':'core:woven_cloth','directions':'core:parchment',
         'cargo':'core:bread','patron':'core:book','news':'core:small_ale'}


def _rule(t, box, y, color):
    t.pg.draw.line(t.screen,color,(box.x+12,y),(box.right-12,y))
    diamond(t.pg,t.screen,box.centerx,y,3,color)


def _paragraph(t, text, box, size=18, *, color=INK):
    while True:
        f = face(t,size)
        lines = t._wrap_pixel_text(text,f,box.w)
        pitch = f.get_linesize()+2
        if size<=13 or len(lines)*pitch<=box.h:
            break
        size -= 1
    y = box.y + max(0,(box.h-len(lines)*pitch)//2)
    for line in lines:
        if y+pitch>box.bottom:
            break
        t.screen.blit(f.render(line,True,color),(box.x,y))
        y += pitch


def _charter(t, r, view, coin):
    pg,screen = t.pg,t.screen
    small = r.h<395
    size = max(52,min(r.w-34,166,r.h-219 if small else r.h-302))
    pg.draw.rect(screen,LEATHER,r,border_radius=5)
    # The pennant hangs behind the same livery and face as the world sprite.
    y = r.y+size+16
    pg.draw.polygon(screen,WINE,[(r.x+8,r.y+8),(r.right-8,r.y+8),
                               (r.right-8,y-16),(r.centerx,y+5),(r.x+8,y-16)])
    for dx in (13,17):
        pg.draw.lines(screen,BRASS,False,[(r.x+dx,r.y+8),(r.x+dx,y-21),
                                        (r.centerx,y-1),(r.right-dx,y-21),(r.right-dx,r.y+8)])
    portrait = leader_portrait(pg,view,size)
    frame = portrait.get_rect(midtop=(r.centerx,r.y+9))
    screen.blit(portrait,frame)
    pg.draw.rect(screen,BRASS,frame.inflate(2,2),1)
    pg.draw.rect(screen,BRASS,r,1,border_radius=5)
    for x in (r.x+6,r.right-7):
        for yy in (r.y+7,r.bottom-8):
            diamond(pg,screen,x,yy,3,GOLD)
    def line(text,top,height,color=CREAM,**kwargs):
        label(t,text,pg.Rect(r.x+8,top,r.w-16,height),color,center=True,**kwargs)
    line(view.leader,y+5,30,size=18 if small or r.w<220 else 23,display=True)
    line('CARAVAN LEADER',y+35,19,GOLD,bold=True,size=12)
    base = r.bottom-(73 if small else 90)
    _rule(t,r,base,BRASS)
    roster = f'{view.wagons} wagon'+('s' if view.wagons!=1 else '')
    roster += f'   ·   {view.guards} guard'+('s' if view.guards!=1 else '')
    loaded = sum(q for _,q in view.goods)
    gauge = pg.Rect(r.x+19,base-16,r.w-38,6)
    pg.draw.rect(screen,(26,19,17),gauge,border_radius=2)
    fill = round(gauge.w*loaded/max(1,view.capacity))
    if fill:
        pg.draw.rect(screen,GOLD,(*gauge.topleft,fill,gauge.h),border_radius=2)
    line(f'Cargo   {loaded} / {view.capacity}',base-45,23,GOLD,bold=True,size=14)
    line(roster,base-68,22,size=14)
    if not small:
        status = 'Road closed' if view.blocked else 'At rest' if view.stopped else 'Homebound' if view.returning else 'Outbound'
        _rule(t,r,y+64,BRASS)
        line(status.upper(),y+73,23,GOLD,bold=True,size=13)
        line(itinerary(view),y+99,22,size=15)
        if base-y>227:
            _rule(t,r,y+132,BRASS)
            line(f'{view.porters} porter'+('s' if view.porters!=1 else ''),base-91,22,size=14)
    for i,(caption,value) in enumerate((('Your purse',coin),('Caravan',view.wealth))):
        top = base+6+i*(30 if small else 37)
        t._draw_item_icon(COIN,pg.Rect(r.x+12,top+3,22,22))
        label(t,caption,pg.Rect(r.x+40,top,r.w-110,28),size=13 if small else 15)
        label(t,f'{value} c',pg.Rect(r.right-77,top,72,28),GOLD,bold=True,size=15,center=True)


def _button(t,r,text,token,*,active=False,color=WINE):
    pg,screen = t.pg,t.screen
    hover = r.collidepoint(t._last_mouse)
    pg.draw.rect(screen,color if active or hover else (214,185,140),r,border_radius=4)
    pg.draw.rect(screen,BRASS if active else SEPIA,r,1,border_radius=4)
    label(t,text,r.inflate(-10,0),CREAM if active or hover else INK,bold=True,center=True)
    t._ui_target(r,token)


def _row(t,r,i,selected,icon=None):
    active = i==selected or r.collidepoint(t._last_mouse)
    if active:
        t.pg.draw.rect(t.screen,WINE,r,border_radius=4)
        t.pg.draw.rect(t.screen,BRASS,r,1,border_radius=4)
        diamond(t.pg,t.screen,r.x+9,r.centery,3,GOLD)
    else:
        t.pg.draw.line(t.screen,(199,165,118),(r.x+9,r.bottom),(r.right-9,r.bottom))
    if icon:
        s = min(38,r.h-2)
        t._draw_item_icon(icon,t.pg.Rect(r.x+14,r.centery-s//2,s,s))
    t._ui_target(r,f'UI_SELECT:{i}')
    return (CREAM,GOLD) if active else (INK,SEPIA)


def _talk(t,area,title,rows,selected,subtitle,data):
    pg = t.pg
    reply = data['step']=='answer'
    receipt = data['receipt'] and not reply
    height = min(57,max(32,(area.h-91)//len(rows)))
    body = pg.Rect(area.x+14,area.y,area.w-28,area.h-height*len(rows)-9)
    caption = title if reply else 'Trade receipt' if receipt else data['view'].leader
    label(t,caption,pg.Rect(body.x,body.y+6,body.w,25),OLIVE if receipt else RUBY,
          size=17,bold=True)
    _paragraph(t,subtitle if receipt else '“'+subtitle+'”',
               pg.Rect(body.x,body.y+31,body.w,body.h-33),size=19 if reply else 18)
    _rule(t,area,body.bottom+1,BRASS)
    for i,row in enumerate(rows):
        r = pg.Rect(area.x+4,body.bottom+8+i*height,area.w-8,height-3)
        fg,detail = _row(t,r,i,selected,ITEMS.get(row.key))
        x = r.x+58 if row.key in ITEMS else r.x+20
        tag = {'buy':'BUY','sell':'SELL'}.get(row.key,'')
        label(t,row.label,pg.Rect(x,r.y,r.right-x-63,r.h),fg,size=17 if area.w>470 else 15,bold=True)
        if tag:
            label(t,tag,pg.Rect(r.right-63,r.y,54,r.h),detail,bold=True,size=12,center=True)
        else:
            diamond(pg,t.screen,r.right-20,r.centery,3,detail)


def _goods_detail(t,r,rows,selected,data):
    pg = t.pg
    selected = max(0,selected)
    row = rows[selected]
    key = data['icons'][row.key]
    item = data['sim'].registry.items[key]
    _,stock,price,limit = data['offers'][key]
    quantity = data['step']=='quantity'
    n = int(row.key) if quantity else 1
    s = min(119,r.h-24,r.w//4)
    pg.draw.rect(t.screen,(224,198,151),r,border_radius=5)
    tall = r.h>=210
    icon = pg.Rect(r.x+11,r.y+10 if tall else r.centery-s//2,s,s)
    t._draw_item_icon(key,icon)
    x = icon.right+13
    text = pg.Rect(x,r.y+8,r.right-x-12,r.h-16)
    label(t,item.name,pg.Rect(x,text.y,text.w,25),RUBY,bold=True,size=18)
    if text.h>=97:
        kind = item.category.replace('_',' ').title()
        detail = f'{kind}   ·   {item.mass_g/1000:g} kg   ·   {item.volume_ml/1000:g} L each'
        label(t,detail,pg.Rect(x,text.y+32,text.w,21),SEPIA,size=15)
    if text.h>=151:
        held = data['pack'].count(key)
        carried = dict(data['view'].goods).get(key,0)
        label(t,f'Pack  {held}    ·    Wagons  {carried}',
              pg.Rect(x,text.y+64,text.w,21),INK,size=15,bold=True)
    if tall:
        line = icon.bottom+8
        _rule(t,r,line,BRASS)
        if r.bottom-line>=141:
            name = data['view'].leader.split()[0]
            partner = name if data['buy'] else 'You'
            words = (f'{partner} can supply {stock} at {price} copper each. '
                     f'A lot of {limit} weighs {item.mass_g*limit/1000:g} kg '
                     f'and takes {item.volume_ml*limit/1000:g} L of space.') if limit else (
                     f'One unit costs {price} copper. The buyer has insufficient funds.')
            _paragraph(t,words,pg.Rect(r.x+18,line+4,r.w-36,r.bottom-line-85),size=16)
    if limit:
        verb = 'Buy' if data['buy'] else 'Sell'
        info = f'{verb} {n} for {n*price} copper' if quantity else f'{verb} up to {limit} for {limit*price} copper'
    else:
        info = 'You need more copper.' if data['buy'] else 'The caravan needs more copper.'
    if tall and limit and r.h>=247:
        button = pg.Rect(r.x+15,r.bottom-55,r.w-30,42)
        _button(t,button,'Review trade' if quantity else 'Choose quantity',
                f'UI_SELECT:{selected}',active=True,color=OLIVE)
        label(t,info,button.move(0,-34),OLIVE,bold=True,center=True)
    else:
        label(t,info,pg.Rect(x,text.bottom-23,text.w,23),OLIVE if limit else RUBY,size=14,bold=True)


def _catalogue(t,area,rows,selected,subtitle,data):
    pg = t.pg
    goods = data['step']=='goods'
    buy = data['buy']
    if goods:
        for i,caption in enumerate(('Buy from wagons','Sell from pack')):
            r = pg.Rect(area.x+3+i*(area.w//2),area.y+3,area.w//2-7,39)
            _button(t,r,caption,'UI_ACTION:'+('buy' if i==0 else 'sell'),active=buy==(i==0),color=OLIVE)
    else:
        label(t,subtitle,pg.Rect(area.x+8,area.y+4,area.w-16,36),RUBY,bold=True,size=16)
    if rows[0].key=='back':
        if goods:
            _paragraph(t,rows[0].label.partition(' — ')[0],area.inflate(-30,-116))
        _button(t,pg.Rect(area.x+10,area.bottom-49,area.w-20,42),'Back','ESC',active=True)
        return
    headers = ('GOODS','STOCK','EACH','LIMIT') if goods else ('QUANTITY','EACH','TOTAL','PURSE')
    col = min(81,area.w//6)
    def field(r,j):
        return (pg.Rect(r.x+15,r.y,r.w-col*3-18,r.h) if j==0 else
                pg.Rect(r.right-(4-j)*col,r.y,col,r.h))
    head = pg.Rect(area.x+4,area.y+47,area.w-8,26)
    for j,value in enumerate(headers):
        label(t,value,field(head,j),SEPIA,bold=True,center=j!=0,size=12)
    pg.draw.line(t.screen,BRASS,head.bottomleft,head.bottomright)
    h = min(58,max(28,(area.h-80)//len(rows)))
    for i,row in enumerate(rows):
        r = pg.Rect(head.x,head.bottom+6+i*h,head.w,h-3)
        key = data['icons'][row.key]
        fg,detail = _row(t,r,i,selected,key)
        name,stock,price,limit = data['offers'][key]
        if goods:
            fields = (name,str(stock),f'{price} c',str(limit) if limit else '—')
        else:
            n = int(row.key)
            after = data['coin']+(-1 if buy else 1)*price*n
            fields = (f'{n} × {name}',f'{price} c',f'{price*n} c',f'{after} c')
        for j,value in enumerate(fields):
            rect = field(r,j)
            if j==0:
                rect.x+=42
                rect.w-=42
            label(t,value,rect,fg if j!=2 else detail,bold=j in (0,2),center=j>0,
                  size=16 if area.w>460 else 14)
    free = area.bottom-r.bottom-14
    if free>=80:
        _goods_detail(t,pg.Rect(head.x,r.bottom+12,head.w,free),rows,selected,data)


def _review(t,area,rows,selected,subtitle,data):
    if rows[0].key!='confirm':
        _paragraph(t,subtitle,area.inflate(-32,-114))
        _button(t,t.pg.Rect(area.x+6,area.bottom-52,area.w-12,47),'Back','ESC',active=True)
        return
    pg = t.pg
    order = data['order']
    n = order['quantity']
    total = n*order['unit']
    delta = -total if data['buy'] else total
    item = order['item']
    header = pg.Rect(area.x+6,area.y+6,area.w-12,max(67,min(133,area.h-248)))
    t._draw_item_icon(item,pg.Rect(header.x+6,header.y,header.h,header.h))
    x = header.x+header.h+17
    name = data['offers'][item][0]
    label(t,name,pg.Rect(x,header.centery-35,header.right-x,34),RUBY,bold=True,size=21)
    label(t,f'{n} × {order["unit"]} copper',pg.Rect(x,header.centery+2,header.right-x,29),INK,size=17)
    _rule(t,area,header.bottom+6,BRASS)
    balances = [('Your purse',data['coin'],delta),('Caravan purse',data['view'].wealth,-delta),
                ('In your pack',data['pack'].count(item),n if data['buy'] else -n)]
    h = (area.bottom-111-header.bottom)//3
    for i,(key,count,change) in enumerate(balances):
        row = pg.Rect(area.x+20,header.bottom+12+i*h,area.w-40,h)
        label(t,key,row,INK,size=16)
        label(t,f'{count}    to    {count+change}',pg.Rect(row.right-145,row.y,145,row.h),OLIVE,
              size=17,bold=True,center=True)
    for i,row in enumerate(rows):
        caption = ('Pay ' if data['buy'] else 'Receive ')+str(total)+' copper' if i==0 else row.label
        r = pg.Rect(area.x+6,area.bottom-93+i*48,area.w-12,43)
        _button(t,r,caption,f'UI_SELECT:{i}',active=i==selected,color=OLIVE if i==0 else WINE)


def draw(t, title, rows, selected, *, subtitle, page_start, total, data):
    pg,screen = t.pg,t.screen
    step = data['step']
    heading = 'Speak with '+data['view'].leader if step in ('caravan','answer') else title
    x,y,w,h,cx,cy,cw = t._floating_feature_shell('caravan','Merchants’ Guild',heading,show_heading=False)
    body = pg.Rect(cx,cy,cw,y+h-53-cy)
    side = pg.Rect(cx,cy,max(177,cw*31//100),body.h)
    _charter(t,side,data['view'],data['coin'])
    paper = pg.Rect(side.right+10,body.y,body.right-side.right-10,body.h)
    pg.draw.rect(screen,PAPER,paper,border_radius=5)
    pg.draw.rect(screen,BRASS,paper,2,border_radius=5)
    pg.draw.rect(screen,(202,169,116),paper.inflate(-10,-10),1,border_radius=3)
    area = paper.inflate(-24,-20)
    if step in ('caravan','answer','highway','crew','cargo_raid'):
        _talk(t,area,title,rows,selected,subtitle,data)
    elif step=='review':
        _review(t,area,rows,selected,subtitle,data)
    else:
        _catalogue(t,area,rows,selected,subtitle,data)
    footer = pg.Rect(cx,y+h-44,cw,29)
    t._button((cx,footer.y,93,29),'Back','ESC')
    if total>len(rows):
        t._button((footer.right-199,footer.y,92,29),'Previous','PGUP',enabled=page_start>0)
        t._button((footer.right-100,footer.y,97,29),'Next','PGDN',enabled=page_start+len(rows)<total)
        hint = f'{page_start+1} – {page_start+len(rows)} of {total}'
    else:
        hint = 'Click a reply or use the arrow keys and Enter' if step in ('caravan','answer') else 'Click to choose    ·    Esc to go back'
    label(t,hint,pg.Rect(cx+106,footer.y,cw-318 if total>len(rows) else cw-118,footer.h),
          GOLD if total>len(rows) else CREAM,center=True,size=14)
    pg.display.flip()
    t.clock.tick(120)

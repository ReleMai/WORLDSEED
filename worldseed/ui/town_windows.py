"""Shared page geometry, pinned notices and the market awning."""
from worldseed.ui.field_style import face, tile, CREAM, GOLD

PAPERS = ((238,213,164), (214,218,183), (238,199,163), (235,222,190), (191,213,199), (234,204,187))
CHARCOAL = (55,37,28)


def label(t, text, box, color=CREAM, *, size=15, bold=False, display=False, center=False):
    font = face(t, size, bold=bold, display=display)
    ink = font.render(t._fit_ui_text(str(text), font, max(1,box.w)), True, color)
    t.screen.blit(ink, ink.get_rect(center=box.center) if center else ink.get_rect(midleft=box.midleft))


def capacity(t, mode):
    board = mode == 'notice_board'
    p = t._floating_panel_state('notices' if board else 'market')
    if board:
        return (3 if p['w'] >= 720 else 2) * (2 if p['h'] >= 420 else 1)
    return max(1, (p['h']-202)//54)


def paging(t, area, start, count, total):
    t._button((area.x,area.y,90,28),'Back','ESC')
    t._button((area.right-204,area.y,96,28),'Previous','PGUP',enabled=start>0)
    t._button((area.right-100,area.y,100,28),'Next','PGDN',enabled=start+count<total)
    label(t, f'{start+1} – {start+count}   /   {total}', t.pg.Rect(area.x+100,area.y,area.w-315,28),
          GOLD, center=True)


def _wood(t, r):
    pg, screen = t.pg,t.screen
    pg.draw.rect(screen,(66,39,24),r,border_radius=5)
    for y in range(r.y+5,r.bottom-5,42):
        plank = pg.Rect(r.x+6,y,r.w-12,min(40,r.bottom-y-5))
        offset = (y-r.y)//42
        pg.draw.rect(screen, (115+offset%3*6,71+offset%4*3,44), plank)
        pg.draw.line(screen,(168,113,67),plank.topleft,plank.topright)
        for j in range(1,plank.h//6):
            for x in range(plank.x+10+(j*39+offset*5)%130,plank.right-12,164):
                end = min(plank.right-7,x+77+(offset*j)%61)
                pg.draw.line(screen,(102,63,38),(x,y+j*6),(end,y+j*6+(offset+j)%3-1))
        if plank.h>14:
            for x in (plank.x+5,plank.right-5):
                pg.draw.circle(screen,(71,42,30),(x,y+10),2)
    pg.draw.rect(screen,(186,130,74),r,2,border_radius=4)


def _paper(t, r, index, active):
    pg,screen=t.pg,t.screen
    x,y,w,h=r
    color = ((244,222,177),(238,217,182),(249,228,189))[index%3]
    points=[(x,y+index%5),(x+w-15,y),(r.right,y+15),(r.right-1,r.bottom-4)]
    points += [(x+u, r.bottom-2-(u*5+index)%6) for u in range(w-3,0,-9)]
    points.append((x,r.bottom-5))
    pg.draw.polygon(screen,(55,33,20),[(u+4,v+5) for u,v in points])
    pg.draw.polygon(screen,color,points)
    pg.draw.polygon(screen,(166,131,88),[(r.right-16,y),(r.right-16,y+16),(r.right,y+16)])
    if active:
        pg.draw.polygon(screen,(255,219,110),points,3)
        pg.draw.rect(screen,(140,84,42),r.inflate(-12,-17),1)
    center = (r.centerx,y+6)
    pg.draw.circle(screen,(96,52,35),center,10)
    pg.draw.circle(screen,(152,62,42) if index%2 else (44,89,79),center,8)
    from .field_style import diamond
    diamond(pg,screen,*center,4,CREAM)


def notices(t, title, rows, selected, *, subtitle, page_start, total, data, **_):
    pg = t.pg
    x,y,w,h,cx,cy,cw = t._floating_feature_shell('notices','Town notices',title,show_heading=False)
    from .notice_paper import chest
    frame = pg.Rect(x,y,w,h)
    _wood(t,frame)
    label(t,data["town"],pg.Rect(x+22,y+7,w-248,32),size=23,display=True)
    label(t,"Town notices",pg.Rect(x+w-190,y+8,126,30),GOLD,bold=True,center=True)
    t._button((x+w-46,y+9,30,28),"×","ESC")
    board = pg.Rect(x,y+39,w,h-98)
    cols = 3 if w>=720 else 2
    across = (board.w-20)//cols
    down = (board.h-10)//(2 if h>=420 else 1)
    for i,row in enumerate(rows):
        index = i+page_start
        r=pg.Rect(board.x+16+(i%cols)*across,board.y+14+i//cols*down+(index*7)%5,
                  across-13,down-15)
        active = i==selected or r.collidepoint(t._last_mouse)
        _paper(t,r,index,active)
        category,subject,detail,stamp=data['messages'][row.key]
        tag=(139,56,36) if category in ('Work wanted','Contract') else (38,86,77)
        label(t,category.upper(),pg.Rect(r.x+12,r.y+16,r.w-24,16),tag,bold=True,size=13,center=True)
        pg.draw.line(t.screen,(173,139,93),(r.x+18,r.y+37),(r.right-18,r.y+37))
        body=pg.Rect(r.x+16,r.y+43,r.w-32,r.h-80)
        sy=body.y
        for message,size,bold in ((subject,17,True),(detail,15,False)):
            for line in t._wrap_pixel_text(message,face(t,size,bold=bold),body.w):
                if sy+19>body.bottom:break
                label(t,line,pg.Rect(body.x,sy,body.w,20),CHARCOAL,size=size,bold=bold,center=True)
                sy+=20
            sy+=3
        size=min(54,body.bottom-sy)
        item=data.get('items',{}).get(row.key)
        if item and size>=26:
            t._draw_item_icon(item,pg.Rect(body.centerx-size//2,sy+(body.bottom-sy-size)//2,size,size))
        label(t,stamp,pg.Rect(r.x+12,r.bottom-33,r.w-24,20),tag,size=14,bold=True,center=True)
        t._ui_target(r,f'UI_SELECT:{i}')
    foot = frame.bottom-49
    t._button((x+18,foot+4,56,32),"‹","PGUP",enabled=page_start>0)
    t._button((x+148,foot+4,56,32),"›","PGDN",enabled=page_start+len(rows)<total)
    n=capacity(t,"notice_board")
    pg.draw.rect(t.screen,(79,46,27),pg.Rect(x+76,foot+4,70,32),border_radius=3)
    label(t,f"{page_start//n+1} / {(total+n-1)//n}",pg.Rect(x+75,foot,72,40),GOLD,center=True)
    box=pg.Rect(frame.right-236,foot-4,220,46)
    t._button(box, f"Drop-off · {data['ready']} ready", "UI_ACTION:box")
    chest(t,pg.Rect(box.x+6,box.y+2,34,42))
    pg.display.flip()
    t.clock.tick(120)


def market(t, title, rows, selected, *, subtitle, page_start, total, data, **_):
    from worldseed.systems.market_theft import quote
    pg,screen=t.pg,t.screen
    sim,town=data['sim'],data['town']
    x,y,w,h,cx,cy,cw=t._floating_feature_shell('market','Trading post',town.name+' Market',show_heading=False)
    for i in range(23):
        left,right=cx+i*cw//23,cx+(i+1)*cw//23
        block=pg.Rect(left,cy,right-left,18)
        color=(155,65,47) if i%2==0 else (230,201,152)
        pg.draw.rect(screen,color,block,border_bottom_left_radius=8,border_bottom_right_radius=8)
        pg.draw.line(screen,tuple(n-36 for n in color),(left+2,cy+1),(right-3,cy+1),2)
    cy+=26
    width=(cw-132)//3
    for i,mode in enumerate(('buy','sell','barter')):
        r=pg.Rect(cx+i*width,cy,width-5,31)
        t._button(r,mode.title(),'UI_ACTION:market:'+mode,prominent=data['mode']==mode)
    stalking=sim.state.player_hunting_stance=='stalk'
    t._button((cx+3*width,cy,cw-3*width,31),'Leave Sneak' if stalking else 'Enter Sneak','UI_ACTION:stalk')
    cy+=37
    browsing=data['step'] in ('buy','sell','offer','request')
    if browsing:
        t._button((cx+cw-164,cy,80,26),'Sort · O','UI_ACTION:sort')
        t._button((cx+cw-80,cy,80,26),'Find · /','UI_ACTION:search')
    label(t,subtitle,pg.Rect(cx+2,cy,cw-(176 if browsing else 6),26),GOLD,size=14)
    cy+=32
    step=min(62,max(32,(y+h-58-cy)//max(1,len(rows))))
    for i,row in enumerate(rows):
        item=sim.registry.items.get(row.key) if browsing else None
        r=pg.Rect(cx,cy+i*step,cw,step-4)
        take=item and data['step']=='buy'
        main=r.copy()
        if take:main.w-=156
        tile(t,main,i==selected,hover=main.collidepoint(t._last_mouse),raised=i%2==0)
        text=main.inflate(-24,-2)
        if item:
            t._draw_item_icon(row.key,pg.Rect(text.x,r.y+1,r.h-2,r.h-2))
            text.x+=r.h+3
            text.w-=r.h+3
            name,_,rest=row.label.partition(' — ')
            label(t,name,pg.Rect(text.x,text.y,text.w,text.h//2),bold=True,size=16)
            label(t,rest,pg.Rect(text.x,text.centery,text.w,text.h//2),GOLD,size=14)
        else:
            label(t,row.label,text,bold=True)
        t._ui_target(main,f'UI_SELECT:{i}')
        if take:
            chance=quote(sim,town.uid,row.key)
            action=f'Steal   {chance.success_percent}%' if chance.can_attempt else 'Steal · review'
            t._button((r.right-151,r.y,151,r.h),action,'UI_ACTION:steal:'+row.key,destructive=True)
    paging(t,pg.Rect(cx,y+h-44,cw,28),page_start,len(rows),total)
    pg.display.flip()
    t.clock.tick(120)

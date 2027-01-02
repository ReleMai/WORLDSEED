"""A face, one exchange, and a short column of things the player can say."""
from .field_style import face, diamond, GOLD, CREAM, RULE, SELECT
from .forester_hud import MUTED as FADED
from .town_windows import label

CORAL = (242, 153, 121)
HINTS = {"local":"Directions and local knowledge", "trade":"Goods, prices and paying work",
         "personal":"Life, family and friendship", "confront":"Threaten or fight", "introduce":"Exchange names"}
DANGER = {"confront", "threat", "punch", "attack"}


def _symbol(t, key, center, color):
    pg, screen = t.pg, t.screen
    x, y = center
    if key == "local":
        pg.draw.circle(screen,color,center,13,1)
        pg.draw.polygon(screen,color,[(x-7,y+8),(x-3,y-3),(x+7,y-8),(x+3,y+3)],2)
    elif key == "trade":
        for dx, dy in ((-4, 5), (4, -2)):
            pg.draw.ellipse(screen,color,(x+dx-9,y+dy-4,18,10),2)
            pg.draw.arc(screen,color,(x+dx-9,y+dy-8,18,10),0,3.15,2)
    elif key in ("personal", "introduce"):
        for dx, dy in ((6,-2),(-6,1)):
            pg.draw.circle(screen,color,(x+dx,y+dy-5),4,2)
            pg.draw.arc(screen,color,(x+dx-6,y+dy+1,13,14),0,3.15,2)
    elif key == "confront":
        for d in (1,-1):
            pg.draw.line(screen,color,(x+d*10,y-11),(x-d*10,y+11),2)
            pg.draw.line(screen,color,(x-d*10,y+2),(x-d*2,y+10),2)
    else:
        diamond(pg,screen,x,y,4,color)


def _reply(t, box, data, small):
    pg, screen = t.pg,t.screen
    pg.draw.line(screen,RULE,box.topleft,box.topright)
    font = face(t,16 if small else 19)
    step = font.get_linesize()+3
    pad = 12 if small else 18
    text = box.inflate(-pad*2,-pad*2)
    lines = []
    if data["question"]:
        lines += [(line,GOLD) for line in t._wrap_pixel_text(data["question"],font,text.w)]
        lines.append(("",GOLD))
    lines += [(line,CREAM) for line in t._wrap_pixel_text(data["opening"],font,text.w)]
    capacity = max(1, text.h//step)
    if len(lines)>capacity:
        capacity = max(1, (text.h-31)//step)
    pages = max(1,(len(lines)+capacity-1)//capacity)
    page = min(data["transcript_page"], pages-1)
    data.update(transcript_pages=pages, transcript_page=page)
    previous = screen.get_clip()
    screen.set_clip(box)
    for i,(line,color) in enumerate(lines[page*capacity:(page+1)*capacity]):
        screen.blit(font.render(line,True,color),(text.x,text.y+i*step))
    if pages>1:
        y = text.bottom-26
        t._button((text.x,y,36,26),"←","UI_ACTION:transcript_previous",enabled=page>0)
        t._button((text.right-36,y,36,26),"→","UI_ACTION:transcript_next",enabled=page+1<pages)
        label(t,f"{page+1} / {pages}",pg.Rect(text.x+40,y,text.w-80,26),GOLD,center=True)
    screen.set_clip(previous)


def draw(t, title, rows, selected, start, total, data):
    pg, screen = t.pg,t.screen
    titlebar = 'Trading' if data['topic'] in ('trade','buy','sell') else 'Conversation'
    x,y,w,h,*_ = t._floating_feature_shell('conversation','Talk',titlebar,show_heading=False)
    cx=x+30
    cy=y+59
    cw=w-60
    footer = pg.Rect(cx,y+h-56,cw,29)
    small = w<750 or h<500
    left = pg.Rect(cx,cy,cw*43//100,footer.y-cy-12)
    right = pg.Rect(left.right+27,cy,cw-left.w-27,left.h)
    pg.draw.rect(screen,(32,50,40),left.inflate(18,13))
    pg.draw.rect(screen,RULE,left.inflate(18,13),1)
    if data.get("plan_map"):
        from .property_maps import draw as draw_map
        draw_map(t,left,data,start+selected)
    else:
        side = min(left.w//3, left.h//3, 142)
        rect = pg.Rect(cx,cy,side,side)
        t._draw_npc_portrait(data["portrait"],rect)
        info = pg.Rect(rect.right+12,cy,left.w-side-12,side)
        label(t,data["speaker"],pg.Rect(info.x,cy,info.w,27),CREAM,display=True,size=13 if small else 20)
        label(t,data["role"],pg.Rect(info.x,cy+27,info.w,20),GOLD,size=15 if small else 17,bold=True)
        if data["bond"] and (info.h>=91 or data["topic"] in ("parley","warrants")):
            label(t,data["bond"],pg.Rect(info.x,cy+49,info.w,18),FADED,size=14)
        if data["topic"] not in ("parley","warrants"):
            inspect=pg.Rect(info.x,info.bottom-24,min(108,info.w),24) if info.h>=74 else pg.Rect(info.x,info.bottom,78,21)
            t._button(inspect,"Inspect","UI_ACTION:inspect")
        _reply(t,pg.Rect(left.x,rect.bottom+14,left.w,left.bottom-rect.bottom-14),data,small)
    heading = "Choose a topic" if data["root"] else "What do you say?"
    if data["topic"]=="warrants":heading=title
    if data.get("foreign") and data["root"]:
        heading = "Try to understand"
    if data["topic"] in ("confirm","buy","sell","gift","lesson"):
        heading = "Your choice"
    if data["topic"] in ("languages","vocabulary"):
        heading = "Choose a language" if data["topic"]=="languages" else title
    if tabs := data.get("tabs"):
        width = right.w//len(tabs)
        for i,(key,caption) in enumerate(tabs):
            t._button((right.x+i*width,right.y,width-3,28),caption,"UI_ACTION:chat:"+key,
                      prominent=key == data["topic"])
    else:
        label(t,heading,pg.Rect(right.x+4,right.y,right.w-8,28),GOLD,size=16,bold=True,display=True)
    pg.draw.line(screen,RULE,(right.x,right.y+32),(right.right,right.y+32))
    top = right.y+42
    step = min(90 if data["root"] else 63, (right.bottom-top)//max(1,len(rows)))
    for i,row in enumerate(rows):
        r = pg.Rect(right.x,top+step*i,right.w,max(1,step-6))
        hover = r.collidepoint(t._last_mouse)
        active = i==selected
        color = CORAL if row.key in DANGER or row.key=="confirm" and data.get("danger") else GOLD if active else CREAM
        if active or hover:
            pg.draw.rect(screen,SELECT if active else (47,67,50),r,border_radius=4)
            pg.draw.rect(screen,GOLD,(r.x,r.y,3,r.h))
        else:
            pg.draw.line(screen,RULE,r.bottomleft,r.bottomright)
        item = data.get("items",{}).get(row.key)
        icon = 48 if row.key in HINTS or item else 30
        if item:
            side = min(38, r.h-2)
            t._draw_item_icon(item,pg.Rect(r.x+5,r.centery-side//2,side,side))
        else:
            _symbol(t,row.key,(r.x+icon//2,r.centery),color)
        hint = HINTS.get(row.key) if r.h>=60 else None
        line = pg.Rect(r.x+icon,r.y,r.w-icon-10,r.h)
        label(t,row.label,line.move(0,-10 if hint else 0),color,size=14 if small and data["topic"]=="warrants" else 16 if small else 18,bold=data["root"] or active)
        if hint:
            label(t,hint,line.move(0,12),FADED,size=14)
        t._ui_target(r,f"UI_SELECT:{i}")
    back="Leave" if data["topic"]=="warrants" else "Flee" if data["topic"]=="parley" and data.get("accused") else "Back" if not data["root"] else "Say goodbye"
    if data.get("start_button"):
        t._button(pg.Rect(cx,footer.y,112,footer.h),"Back to start","UI_ACTION:chat:root",prominent=True)
    else:
        t._button(pg.Rect(cx,footer.y,106,footer.h),back,"ESC",prominent=True)
    if data["topic"] in ("trade","buy","sell","confirm") and not data["danger"]:
        label(t,f'{data["copper"]} copper',pg.Rect(cx+120,footer.y,left.w-120,29),GOLD)
    if total>len(rows):
        t._button((footer.right-146,footer.y,70,29),"Previous","PGUP",enabled=start>0)
        t._button((footer.right-72,footer.y,72,29),"Next","PGDN",enabled=start+len(rows)<total)
        label(t,f"{start+1}–{start+len(rows)} of {total}",pg.Rect(right.x,footer.y,right.w-153,29),GOLD)
    elif data.get("foreign") and data["root"]:
        from worldseed.systems.language import FLUENT
        note = f"Talk freely at {FLUENT}% · Mistakes can cost trust"
        label(t,note,pg.Rect(right.x,footer.y,right.w,29),GOLD,size=14,center=True)
    else:
        label(t,"Click to choose    ·    Esc to go back",pg.Rect(right.x,footer.y,right.w,29),FADED,size=14,center=True)
    pg.display.flip()
    t.clock.tick(120)

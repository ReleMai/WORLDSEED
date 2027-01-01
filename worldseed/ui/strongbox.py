"""Storage furniture and district stock share a visual language, never a goods ledger."""
from .field_style import face, GOLD, CREAM, INK
from .session import RouteState
from .widgets import select_menu
from worldseed.sim.commands import FrontierCommand
from worldseed.systems.frontier_actions import fixture_options

SITES={"treasury":"Treasury vault","loot_tent":"Frontier loot chest","armory":"Garrison armory"}
# Lining, trim and cabinet silhouette.
STYLES = (
    ("tavern bar|brass-tapped|tavern_counter", (52,36,24), (238,178,91), "bar"),
    ("loot|bandit", (69,32,30), (244,165,85), "chest"),
    ("treasury|vault", (33,42,61), (255,202,99), "safe"),
    ("armory|locker|weapon", (31,44,59), (172,201,222), "locker"),
    ("medicine|herbal", (19,59,53), (154,228,176), "medicine"),
    ("wardrobe|cloth", (56,36,53), (221,168,204), "wardrobe"),
    ("archive|book", (54,39,33), (234,191,118), "books"),
    ("grain|seed|basket", (63,52,29), (236,197,99), "basket"),
    ("barrel|cask", (54,39,26), (192,173,139), "barrel"),
    ("pantry|cabinet", (46,53,34), (198,210,138), "pantry"),
    ("crate|box|tool|artisan", (54,40,32), (215,159,98), "crate"),
    ("table|desk", (37,47,49), (169,197,184), "desk"),
    ("natural|cache|hollow|nest", (28,53,43), (187,202,133), "cache"),
)


def style(name):
    for matches,*result in STYLES:
        if any(key in name.lower() for key in matches.split("|")):
            return tuple(result)
    return (46,35,29),(227,177,105),"chest"


def emblem(t,box,theme):
    """Two-times supersampled woodwork with iron fittings and an inlaid lock."""
    pg=t.pg
    cache=t.__dict__.setdefault('_storage_emblems',{})
    if theme[2] == "bar":
        if theme not in cache:
            from worldseed.config import PACKAGE_ROOT
            cache[theme] = pg.image.load(str(PACKAGE_ROOT / "assets/sprites/items/brown_ale.png"))
        size = min(box.width,box.height)
        t.screen.blit(pg.transform.scale(cache[theme], (size,size)), box.topleft)
        return
    if theme not in cache:
        base,trim,kind=theme
        art=pg.Surface((240,200),pg.SRCALPHA)
        d=pg.draw
        wood=(132,72,42)
        light=(184,116,62)
        iron=(42,42,44)
        d.ellipse(art,(0,0,0,83),(12,154,218,33))
        cabinet=kind in ('medicine','pantry','wardrobe','locker','books','safe')
        x,w,y=(48,144,13) if cabinet else (19,202,43)
        if kind=='barrel':x,w,y=56,128,21
        r=pg.Rect(x,y,w,168-y)
        radius=31 if kind in ('chest','barrel','basket','cache') else 7
        d.rect(art,iron,r,border_radius=radius)
        d.rect(art,base if kind in ('locker','safe') else wood,r.inflate(-10,-10),border_radius=radius)
        for u in range(x+16,x+w-12,14):
            d.line(art,base,(u,y+19),(u,149),3)
            d.line(art,light,(u+4,y+21),(u+4,147))
        if kind in ('books','pantry','basket','cache'):
            for v in range(y+30,159,34 if kind in ('books','pantry') else 13):
                if kind in ('books','pantry'):
                    for u in range(x+11,x+w-15,14):
                        color=((66,118,101),(154,56,44),trim)[(u+v)%3]
                        d.rect(art,color,(u,v-21-u%7,10,24+u%7))
                        d.line(art,GOLD,(u,v-5),(u+9,v-5),2)
                d.rect(art,light,(x+6,v,w-12,5))
        elif kind=='crate':
            for a,b in ((20,147),(147,20)):
                d.line(art,light,(x+12,max(y+13,a)),(x+w-12,max(y+13,b)),10)
        elif kind=='desk':
            for v in range(58,148,34):
                d.rect(art,base,(x+9,v,w-18,28),3)
                d.circle(art,trim,(120,v+13),5)
        else:
            d.rect(art,iron,(x+3,y+38,w-6,10))
            for u in (x+17,x+w-31):
                d.rect(art,iron,(u,y+5,14,r.h-10))
                for v in (y+16,y+48,151):
                    d.circle(art,trim,(u+7,v),3)
            if kind=='medicine':
                d.rect(art,trim,(105,62,30,86))
                d.rect(art,trim,(77,90,86,30))
            elif kind in ('wardrobe','locker'):
                d.line(art,iron,(120,y),(120,164),6)
                for u in (109,131):d.circle(art,trim,(u,100),5)
            elif kind=='barrel':
                d.rect(art,iron,(x+2,132,w-4,12))
            else:
                d.rect(art,trim,(100,y+26,40,53),border_radius=8)
                d.circle(art,iron,(120,y+46),7)
                d.rect(art,iron,(116,y+47,9,15))
        d.rect(art,trim,r,3,border_radius=radius)
        cache[theme]=art
    w=min(box.w,box.h*6//5)
    art=pg.transform.smoothscale(cache[theme],(w,max(1,w*5//6)))
    t.screen.blit(art,art.get_rect(center=box.center))


def panel(t,rect,theme,*,badge=True):
    pg=t.pg
    base,trim,_=theme
    pg.draw.rect(t.screen,base,rect,border_radius=8)
    pg.draw.rect(t.screen,trim,rect,1,border_radius=8)
    pg.draw.line(t.screen,trim,(rect.x+12,rect.y+2),(rect.right-12,rect.y+2),2)
    if badge:
        emblem(t,pg.Rect(rect.x+7,rect.y+7,46,44),theme)


def browse(ctx,t,nav,plan,furniture):
    sim=ctx.sim
    site=plan.function
    route=nav.push(RouteState("strongbox",SITES[site]))
    status=""
    try:
        while sim.interiors.current_plan() is plan and sim.interiors.furniture_in_reach(furniture.uid):
            rows=fixture_options(sim,plan,furniture)
            choices=dict(rows)
            if not rows:
                rows=[("back","Empty · Leave")]
            from worldseed.systems.outlaws import active
            stock=next((d["loot"] for d in active(sim) if d["sites"].get(site)==plan.building_id),{}) if site=="loot_tent" else {}
            key=select_menu(t,route.title,rows,state=route,subtitle=status,presentation="strongbox",
                            presentation_data=dict(status=status,site=site,count=len(choices),sim=sim,
                                                   holder=plan.building_id,stock=stock))
            if not key or key=="back":
                return status
            if key in choices:
                result=sim.execute(FrontierCommand(ctx.player_id,furniture.uid,key))
                status=result.chat_reply
                live=getattr(t,"_live_panels",None)
                if live:live.refresh()
                if sim.combat_active():return status
        return "Move closer to the chest."
    finally:
        nav.back()


def draw(t,title,rows,selected,start,total,data):
    pg=t.pg
    theme=style(SITES[data["site"]])
    base,trim,_=theme
    x,y,w,h,cx,cy,cw=t._floating_feature_shell("strongbox","STORES",title,show_heading=False)
    t._panel_reset_input_regions()
    side=pg.Rect(cx,cy,cw//3,h-(cy-y)-86)
    panel(t,side,theme,badge=False)
    emblem(t,side.inflate(-24,-56).move(0,-14),theme)
    t._panel_text(f"{data['count']} lots remaining",pg.Rect(side.x,side.bottom-41,side.w,26),color=trim,center=True)
    left=side.right+15
    width=cx+cw-left
    t._panel_text("CONTENTS",pg.Rect(left,cy+4,width,25),font=face(t,17,bold=True),color=trim)
    step=min(70,(side.h-40)//max(1,len(rows)))
    from . import gear_compare
    hover=None
    for i,row in enumerate(rows):
        r=pg.Rect(left,cy+36+i*step,width,step-5)
        hot=r.collidepoint(t._last_mouse) or i==selected
        pg.draw.rect(t.screen,base if hot else INK,r,border_radius=6)
        pg.draw.rect(t.screen,trim if hot else (68,94,87),r,2 if hot else 1,border_radius=6)
        iid=row.key.removeprefix("take:") if row.key.startswith("take:") else "core:copper_coin"
        count=data.get("stock",{}).get(iid,0)
        card=gear_compare.loot(data["sim"],data["holder"],iid,count,"chest") if count else {}
        if row.key!="back":t._panel_item_icon(iid,pg.Rect(r.x+4,r.y+1,r.h-2,r.h-2),card.get("finish",""))
        caption=row.label
        if card:
            caption=caption.replace(data["sim"].registry.items[iid].name,card["title"])
            if r.collidepoint(t._last_mouse):hover=(card,r)
        ink=gear_compare.RARITY.get(card.get("rarity"),CREAM)
        t._panel_text(caption,(r.x+r.h+8,r.centery-10,r.w-r.h-16,22),color=ink,max_lines=1)
        t._ui_target(r,f"UI_SELECT:{i}")
    if total>len(rows):
        t._button((x+w-180,y+h-68,73,25),"Prev","PGUP",enabled=start>0)
        t._button((x+w-100,y+h-68,73,25),"Next","PGDN",enabled=start+len(rows)<total)
    note=data["status"] or "Choose an item to take it. The chest stays open."
    t._panel_text(note,(cx,side.bottom+9,cw-182,41),color=GOLD,max_lines=2)
    t._draw_floating_footer(x,y,w,h,"Click or press Enter to take one   ·   Esc closes")
    if hover:gear_compare.draw(t,*hover)
    pg.display.flip()
    t.clock.tick(60)

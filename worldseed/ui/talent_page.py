"""A discipline's four indexed paths, each read in six-node spreads."""
from worldseed.sim.commands import SpendTalentCommand
from worldseed.systems import talents, progression
from worldseed.systems.skill_catalog import SKILLS
from . import skill_pages
from .book_spread import _label
from .skill_binding import GREEN, RED, PAPER, GILT, RULE, FAINT, INK, flourish, link, plate
from .session import RouteState

PATHS = (("Foundations", 0, 30), ("Day & night", 30, 90),
         ("Seasons", 90, 210), ("Fellowship", 210, 240))
POSITIONS = ((0, 0), (-1, 1), (1, 1), (-1, 2), (1, 2), (0, 3))


def _missing(state, node):
    for uid in node.requires:
        parent = talents.lookup(uid)
        if not talents.owned(state, parent):
            return parent


def _index(term, sim, route, box, stats):
    key = route.payload["skill"]
    item = SKILLS[key]
    bits = sim.state.player_talent_tree.get(key, 0)
    small = box.h < 440 or box.w < 340
    size = 13 if small else 18
    pg, s = term.pg, term.screen
    _label(term, f"Level {stats.level}    ·    {stats.talent_points} talent points",
           (box.centerx, box.top + 10), size, RED, box.w, center=True, bold=True)
    _label(term, item.title, (box.centerx, box.top + (38 if small else 58)),
           22 if small else 32, GREEN, box.w, center=True, display=True)
    y = box.top + (59 if small else 94)
    flourish(term, box, y)
    pitch = min(55, max(27, box.h // 10))
    for i, (title, first, stop) in enumerate(PATHS):
        row = pg.Rect(box.x, y + 9 + pitch*i, box.w, pitch - 3)
        active = first <= route.selected < stop
        learned = ((bits >> first) & ((1 << (stop-first)) - 1)).bit_count()
        if active or row.collidepoint(term._last_mouse):
            pg.draw.rect(s, (224, 195, 140), row, border_radius=3)
            pg.draw.line(s, GREEN, row.topleft, row.bottomleft, 3)
        _label(term, title, (row.left+9,row.centery), size, GREEN if active else INK, row.w-88, bold=active)
        _label(term, f"{learned} / {stop-first}", (row.right-39,row.centery), size-1, RED, 76, center=True)
        term._ui_target(row, f"BOOK:path:{first}")
    start = y + 4*pitch + 10
    _label(term, f"PgUp    {route.selected//6+1} / {talents.SIZE//6}    PgDn",
           (box.centerx,start+7),size-1,FAINT,box.w,center=True)
    start += 16 if small else 26
    side = min(175, box.bottom-start-84, box.w-50)
    if side >= 34:
        group = next(g for g in skill_pages.CATEGORIES[route.payload["tab"]] if key in skill_pages.GROUPS[g])
        plate(term, (box.centerx, (start+box.bottom-42)//2), side, skill_pages.illustration(sim,key,group))
    flourish(term, box, box.bottom-39)
    link(term, pg.Rect(box.left,box.bottom-33,box.w//2,32), "BOOK:chapter", "< Chapter",size=size)
    _label(term, f"{bits.bit_count()} / {talents.SIZE}", (box.right-box.w//4,box.bottom-17),
           size, FAINT, box.w//2, center=True)


def _fork(term, state, box, nodes, selected):
    pg, s = term.pg, term.screen
    r = min(32, box.h//9, box.w//10)
    step = min(box.w//4, box.h//4)
    centers = [(box.centerx+step*x, box.top+r+4+round((box.h-2*r-8)*y/3)) for x,y in POSITIONS]
    for i, parents in enumerate(talents.PARENTS):
        for parent in parents:
            pg.draw.line(s, GREEN if talents.owned(state,nodes[parent]) else RULE,
                         centers[parent], centers[i], max(2,r//6))
    for i, node in enumerate(nodes):
        pt = centers[i]
        rect = pg.Rect(0, 0, r*2+4, r*2+4)
        rect.center = pt
        picked = node.index == selected
        learned = talents.owned(state,node)
        if picked or rect.collidepoint(term._last_mouse):
            pg.draw.circle(s, RED if picked else GREEN, pt, r+4, 2)
        pg.draw.circle(s, RULE, pt, r)
        pg.draw.circle(s, GREEN if learned else GILT if talents.available(state,node) else PAPER, pt, r-2)
        _label(term,str(i+1),pt,max(12,r),PAPER if learned else INK,bold=True,center=True)
        term._ui_target(rect, f"BOOK:node:{node.index}")


def draw(term, sim, route, pages):
    stats = progression.summary(sim.state)
    left, right = pages
    _index(term, sim, route, left, stats)
    rows = talents.tree(route.payload["skill"])
    node = rows[route.selected]
    first = node.index // 6 * 6
    small = right.h < 440 or right.w < 340
    size = 13 if small else 17
    pg = term.pg
    for x, token, title in ((right.x, "PGUP", "<"), (right.right-29,"PGDN",">")):
        link(term, pg.Rect(x,right.y,29,30),token,title,size=19)
    _label(term, f"{node.branch} · {node.condition}", (right.centerx,right.y+15), size,
           RED, right.w-57, bold=True, center=True)
    top = right.top + 36
    bottom = right.bottom - (143 if small else 187)
    _fork(term, sim.state, pg.Rect(right.x,top,right.w,bottom-top),rows[first:first+6],node.index)
    _label(term,talents.TITLES[node.index%6],(right.centerx,bottom+19),21 if small else 28,
           GREEN,right.w,display=True,center=True)
    area = pg.Rect(right.x,bottom+39,right.w,right.bottom-bottom-83)
    skill_pages._notes(term,route,area,node.effect,size)
    button = pg.Rect(right.x,right.bottom-34,right.w,33)
    parent = _missing(sim.state,node)
    if parent:
        destination = (str(parent.index%6+1) if parent.index//6 == node.index//6 else
                       parent.branch + " · " + parent.condition)
        link(term,button,"BOOK:requires","Requires " + destination + " >",size=size)
    elif talents.owned(sim.state,node):
        text = "Learned · Active" if talents.active(sim.state,node) else "Learned · Inactive"
        _label(term,text,button.center,size,GREEN,button.w,bold=True,center=True)
    elif stats.talent_points:
        link(term,button,"BOOK:learn","Learn · 1 point",main=True,size=size)
    else:
        _label(term,"Earn points by leveling up",button.center,size,FAINT,button.w,center=True)
    return rows


def handle(sim, nav, route, key, rows):
    old = route.selected
    if key in ("ESC","BOOK:chapter"):
        nav.back()
    elif key.startswith(("BOOK:path:", "BOOK:node:")):
        pick = key.split(":")[-1]
        if pick.isdecimal() and len(pick) <= 3 and int(pick) < len(rows):
            route.selected = int(pick)
    elif key in ("PGUP","PGDN"):
        route.selected = (old+(-6 if key == "PGUP" else 6)) % len(rows)
    elif key in ("UP","DOWN","LEFT","RIGHT"):
        offset = -1 if key in ("UP","LEFT") else 1
        route.selected = old//6*6 + (old+offset)%6
    elif key in ("HOME","END"):
        route.selected = 0 if key == "HOME" else len(rows)-1
    elif key in ("BOOK:earlier","BOOK:later","[","]"):
        step = -1 if key in ("BOOK:earlier","[") else 1
        route.scroll = max(0,min(route.payload["last_page"],route.scroll+step))
    elif key in ("BOOK:requires","BOOK:learn","ENTER","\n","\r"):
        node = rows[old]
        parent = _missing(sim.state,node)
        if parent:
            route.selected = parent.index
        elif key != "BOOK:requires" and talents.available(sim.state,node) and progression.summary(sim.state).talent_points:
            sim.execute(SpendTalentCommand(sim.player_id,node.id))
    if route.selected != old:
        route.scroll = 0


def text_tree(term, sim, nav, key):
    from .widgets import select_menu
    route = nav.push(RouteState("talent-tree",SKILLS[key].title))
    try:
        tree = talents.tree(key)
        while True:
            points = progression.summary(sim.state).talent_points
            rows = [(node.id, f"{node.branch} / {node.condition} / {talents.TITLES[node.index%6]}"
                     + (" · learned" if talents.owned(sim.state,node) else "")) for node in tree]
            uid = select_menu(term,route.title,rows,subtitle=f"{points} talent points",state=route)
            if not uid:
                return
            node = talents.lookup(uid)
            detail = nav.push(RouteState("talent",node.title))
            try:
                options = [("back","Back")]
                if talents.available(sim.state,node) and points:
                    options.insert(0,("learn","Learn for 1 talent point"))
                if select_menu(term,node.title,options,subtitle=node.effect,state=detail)=="learn":
                    sim.execute(SpendTalentCommand(sim.player_id,uid))
            finally:
                nav.back()
    finally:
        nav.back()

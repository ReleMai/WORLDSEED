"""The player ledger. Selecting an attribute previews the explicit purchase."""
from worldseed.sim.commands import SpendAttributeCommand
from worldseed.systems.progression import summary

from worldseed.systems.skills import score, MAX_RANK
from worldseed.systems.skill_catalog import ATTRIBUTES, SKILLS
from .field_style import face
from .book_spread import _label, typeset, _rule, _button, INK, TEAL, RED, FAINT, RULE
from .session import NavigationStack, RouteState

KEYS=tuple(ATTRIBUTES)
GOLD,CREAM,JADE,RIM=RED,INK,TEAL,RULE


def details(sim,key):
    level=sim.state.player_attributes.get(key,5)
    effective=score(sim,key)
    name,use=ATTRIBUTES[key]
    progress=sim.state.player_attribute_xp.get(key,0)
    growth=(f'{progress} / {level} rank gains toward {name} {level+1}.' if level<MAX_RANK
            else 'Further growth requires attribute points.' if level<20 else 'Maximum score reached.')
    links=', '.join(item.title for item in SKILLS.values() if item.attribute==key)
    return f'{use}\n{growth}\n\nLINKED SKILLS\n{links}',f'{effective-5:+d} on rolls'


def _notes(term,sim,route,rect):
    pg,s=term.pg,term.screen
    key=KEYS[route.selected]
    size=14 if rect.w<449 or rect.h<211 else 17
    text,modifier=details(sim,key)
    name=ATTRIBUTES[key][0]
    _label(term,name,(rect.x,rect.y+16),size+2 if rect.w<315 else size+7,GOLD,rect.w-94,display=True)
    _label(term,modifier,(rect.right-45,rect.y+16),size,JADE,90,center=True,bold=True)
    pg.draw.line(s,RIM,(rect.x,rect.y+34),(rect.right,rect.y+34))
    leaves=typeset(term,text,rect.w,max(31,rect.h-73),size)
    route.payload['last_page']=len(leaves)-1
    route.scroll=max(0,min(route.scroll,len(leaves)-1))
    for dy,line,heading in leaves[route.scroll]:
        font=face(term,size-1 if heading else size,display=heading,bold=heading)
        s.blit(font.render(line,True,GOLD if heading else CREAM),(rect.x,rect.y+42+dy))
    if len(leaves)>1:
        for step,label in ((-1,'< Back'),(1,'More >')):
            if 0<=route.scroll+step<len(leaves):
                hit=pg.Rect(rect.x if step<0 else rect.right-83,rect.bottom-26,83,26)
                col=GOLD if hit.collidepoint(term._last_mouse) else JADE
                _label(term,label,hit.center,14,col,center=True,bold=True)
                term._ui_target(hit,'PGUP' if step<0 else 'PGDN')
        _label(term,f'{route.scroll+1} / {len(leaves)}',(rect.centerx,rect.bottom-13),13,FAINT,center=True)



def _stage(sim,route,index,delta):
    route.selected=index
    route.scroll=0
    key=KEYS[index]
    draft=route.payload.setdefault("draft",{})
    count=draft.get(key,0)
    if delta>0 and (sum(draft.values())>=summary(sim.state).attribute_points
                    or sim.state.player_attributes.get(key,5)+count>=20):
        return
    if count+delta<=0:
        draft.pop(key,None)
    else:
        draft[key]=count+delta


def _apply(sim,route):
    draft=route.payload.get("draft",{})
    if draft:
        sim.execute(SpendAttributeCommand(sim.player_id,"",tuple(draft.items())))
        draft.clear()


def draw(term,sim,route):
    pg=term.pg
    from . import skill_binding,skill_pages
    cover,right,left=skill_binding.spread(term,'Attributes',skill_pages.FOLIO_TABS)
    route.payload['cover']=cover
    term._current_presentation="attribute_chart"
    draft=route.payload.get("draft",{})
    stats=summary(sim.state)
    available=stats.attribute_points-sum(draft.values())
    compact=left.w<340 or left.h<505
    size=14 if compact else 18
    _label(term,f"{sim.state.player_name}  ·  Level {stats.level}",(left.centerx,left.y+11),
           size,FAINT,left.w,center=True,bold=True)
    _rule(term,left,left.y+33)
    _label(term,"Attributes",(right.centerx,right.y+10),size+5,TEAL,right.w-15,display=True,center=True)
    _rule(term,right,right.y+33)
    top=right.y+43
    pitch=(right.h-43)//len(KEYS)
    width=min(37,max(21,pitch-4))
    for i,key in enumerate(KEYS):
        row=pg.Rect(right.x,top+i*pitch,right.w,pitch-2)
        active=i==route.selected
        if active or row.collidepoint(term._last_mouse):
            pg.draw.rect(term.screen,(230,202,151),row,border_radius=3)
        sel=row.copy()
        sel.w-=width*2+44
        _label(term,ATTRIBUTES[key][0],(sel.x+5,sel.centery),size,TEAL if active else INK,
               sel.w-6,bold=active)
        term._ui_target(sel,f"ATTR:{i}")
        count=draft.get(key,0)
        if sel.w >= 226:
            value=score(sim,key)+count
            from .field_style import diamond
            for step in range(10):
                diamond(pg,term.screen,sel.right-102+10*step,sel.centery,4,
                        TEAL if step < value else (183,153,105))
        _label(term,str(score(sim,key)+count),(sel.right+width+22,sel.centery),
               size+1,RED if count else TEAL,42,bold=True,center=True)
        for x,sign,enabled in ((sel.right,"-",count>0),
                               (row.right-width,"+",available>0 and sim.state.player_attributes.get(key,5)+count<20)):
            button=pg.Rect(x,row.y,width,row.h)
            if enabled:
                _button(term,button,("ATTR_ADD:" if sign=="+" else "ATTR_SUB:")+str(i),sign,main=sign=="+")
            else:
                _label(term,sign,button.center,size,(164,134,101),center=True)
    _notes(term,sim,route,pg.Rect(left.x,left.y+45,left.w,left.h-142))
    _rule(term,left,left.bottom-88)
    _label(term,f"{available} available   ·   {sum(draft.values())} staged",
           (left.centerx,left.bottom-64),size,TEAL,left.w,bold=True,center=True)
    if draft:
        _button(term,pg.Rect(left.x,left.bottom-39,left.w//3,37),"ATTR_CLEAR","Reset")
        _button(term,pg.Rect(left.x+left.w//3+6,left.bottom-39,left.w-left.w//3-6,37),
                "ATTR_APPLY","Apply points",main=True)
    else:
        hint="Use + or Enter to stage a point" if available else "Level up to earn points"
        _label(term,hint,(left.centerx,left.bottom-22),size,FAINT,left.w,center=True)


    now = term.pg.time.get_ticks()
    stamp = route.selected,route.scroll
    old = route.payload.get('leaf')
    if not getattr(term,'_reduced_motion',False) and (not old or old[0]!=stamp):
        if old:
            route.payload['turn'] = skill_binding.Turn(old[1], 1 if stamp>old[0] else -1, now)
        route.payload['leaf'] = stamp,term.screen.subsurface(cover).copy()
    term._folio_next_frame = now+16 if skill_binding.turn_frame(term,cover,route.payload.get('turn'),now) else 0


def _text(term,sim,nav,route):
    from .widgets import select_menu, view_text
    while True:
        draft=route.payload.get("draft",{})
        balance=summary(sim.state).attribute_points-sum(draft.values())
        rows=[(k,f'{name}   {score(sim,k)+draft.get(k,0)}') for k,(name,_) in ATTRIBUTES.items()]
        if draft:
            rows.append(("apply","Apply points"))
        key=select_menu(term,route.title,rows,state=route,subtitle=f'{balance} points available')
        if not key:return
        if key=="apply":
            _apply(sim,route)
            continue
        child=nav.push(RouteState("attribute",ATTRIBUTES[key][0]))
        try:
            choices=[("notes","Details")]
            if balance and sim.state.player_attributes.get(key,5)+draft.get(key,0)<20:
                choices.append(("plus","+ Stage point"))
            if draft.get(key):
                choices.append(("minus","− Undo point"))
            pick=select_menu(term,child.title,choices,state=child) if len(choices)>1 else "notes"
            if pick=="notes":
                body,roll=details(sim,key)
                view_text(term,roll+"\n\n"+body,title=child.title,state=child)
            elif pick:
                _stage(sim,route,KEYS.index(key),1 if pick=="plus" else -1)
        finally:
            nav.back()


def show(term,sim,nav=None):
    nav=nav or NavigationStack(RouteState("player","Player"))
    if hasattr(term,"_floating_feature_shell"):
        from . import skill_journal
        return skill_journal.show(term,sim,nav,attributes=True)
    return read(term,sim,nav)


def read(term,sim,nav,motion=None,index=None):
    from . import skill_pages
    route=nav.push(RouteState("attributes","Attributes"))
    if motion:
        route.payload['turn'] = motion
        from .page_sound import turn
        turn(term,motion)
    try:
        if not hasattr(term,"_floating_feature_shell"):
            return _text(term,sim,nav,route)
        while True:
            draw(term,sim,route)
            term.pg.display.flip()
            token=term.read_key()
            if token=="ESC":return
            if token=="BOOK:close" or (token.startswith("BOOK:tab:") and token[9:] in skill_pages.TABS):
                if index and token!="BOOK:close":
                    from .skill_journal import _turn
                    _turn(term,route,-1,4 if token[9:]=="Combat" else 1)
                    index.payload.update(turn=route.payload.get("turn"),returning=True)
                return token
            if token in ("RESIZE","UI_REDRAW"):continue
            if token in ("PGUP","PGDN"):
                route.scroll=max(0,min(route.payload["last_page"],route.scroll+(1 if token=="PGDN" else -1)))
                continue
            if token in ("ENTER","\r","\n","+","-"):
                _stage(sim,route,route.selected,-1 if token=="-" else 1)
            elif token.startswith(("ATTR_ADD:","ATTR_SUB:")):
                _stage(sim,route,int(token.split(":")[1]),1 if token.startswith("ATTR_ADD:") else -1)
            elif token=="ATTR_CLEAR":
                route.payload.pop("draft",None)
            elif token in ("ATTR_APPLY"," "):
                _apply(sim,route)
            elif token.startswith("ATTR:"):
                route.selected=int(token[5:])
            elif token in ("HOME","END"):
                route.selected=0 if token=="HOME" else len(KEYS)-1
            elif token in ("LEFT","RIGHT","UP","DOWN"):
                delta={"LEFT":-6,"RIGHT":6,"UP":-1,"DOWN":1}[token]
                route.selected=(route.selected+delta)%len(KEYS)
            route.scroll=0
    finally:
        nav.back()
        if hasattr(term,"_current_presentation"):
            term._current_presentation=""
            term._folio_next_frame=0

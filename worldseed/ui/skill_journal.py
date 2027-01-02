"""Skill index, chapters and explicit talent purchases."""
from dataclasses import dataclass

from worldseed.systems import skills, language, talents
from worldseed.systems.skill_catalog import ATTRIBUTES, SKILLS, GROUPS
from . import skill_binding, skill_pages, talent_page
from .page_sound import turn
from .session import RouteState, NavigationStack

SECTIONS = (*GROUPS, 'Recent', 'Languages')


@dataclass(frozen=True)
class Entry:
    title: str
    mark: str
    subtitle: str
    body: str
    progress: float
    action: str = ''


def _discipline(sim, item):
    state = sim.state
    key = item.key
    rank = state.player_skills.get(key, 0)
    xp = skills.points(state, key)
    needed = skills.threshold(key, rank)
    attribute = ATTRIBUTES[item.attribute][0]
    score = skills.score(sim, item.attribute)
    progress = 'Mastered' if rank >= 10 else f'{xp} / {needed} XP'
    lines = []
    if rank>=skills.MAX_RANK:
        lines += ['MASTERY', 'You have reached the highest rank in this discipline.']
    elif key in skills.LEGACY:
        lines += ['FIELD EXPERIENCE', 'Improve this skill through field work. Its progress follows the activity.']
    else:
        mod=skills.check_modifier(sim,key)
        chance=max(0,min(20,21-(12+rank)+mod))*5
        lines += ['TRAINING CHECK',
                  f'd20 {mod:+d} against {12+rank}   ·   {chance}% chance of bonus XP',
                  'A success adds 1 XP. A natural 20 adds another.']
    if key not in skills.LEGACY:
        if item.patterns:
            lines += ['', 'WORKSHOP LESSONS']
            for level, rid in skills.lessons(key):
                recipe = sim.registry.recipes.get(rid)
                if not recipe:
                    continue
                known = sim.crafting.recipe_is_discovered(rid)
                label = recipe.name + '  ·  learned' if known else 'New recipe'
                lines.append(f'Rank {level}    {label}')
            lines += ['', 'Use these techniques at the bench to finish related work faster.']
        if key in ('linguistics','reading','writing','translation','scholarship'):
            lines += ['', f'Combined language study bonus   +{skills.language_bonus(sim)}%']
    recent=next((row for row in reversed(state.player_skill_log) if row['key']==key),None)
    if recent:
        lines += ['', 'LAST ACTION', f'Rolled {recent["die"]} {recent["mod"]:+d} against {recent["target"]}. Gained {recent["gain"]} XP.']
    spent=state.player_talent_tree.get(key,0)
    if spent:
        lines += [f'Talents unlocked   {(spent & ((1 << talents.STARS)-1)).bit_count()} / {talents.STARS}']
    return Entry(item.title, str(rank), f'{attribute} {score}   /   {progress}',
                 '\n'.join(lines), min(1,(rank+xp/needed)/10), item.action)


def entries(sim, tab):
    state = sim.state
    if tab == 'Recent':
        for row in reversed(state.player_skill_log):
            item = SKILLS[row['key']]
            total = row['die'] + row['mod']
            result = 'Success' if total >= row['target'] else 'Attempt'
            minute = row['minute']
            note = (f'{result.upper()}\nRolled {row["die"]} {row["mod"]:+d} = {total} '
                    f'against {row["target"]}.\nGained {row["gain"]} XP. Rank after action   {row["rank"]}.'
                    f'\n\n{item.group.upper()}\n{item.action}')
            yield Entry(item.title, f'+{row["gain"]}', f'Day {minute//1440+1}   {minute//60%24:02d}:{minute%60:02d}',
                        note, min(1,total/row['target']))
    elif tab == 'Languages':
        for code in sorted(set(state.player_languages)|set(state.player_vocabulary)|{language.TRADE}):
            level = language.level(state,code)
            words = language.vocabulary(state,code)
            body = ['MY VOCABULARY']
            body.extend(f'{language.word(state,code,w)}   /   {language.gloss(w)}' for w in words)
            if not words:
                body.append('No individual words recorded.')
            yield Entry(language.name(state,code), f'{level}%', f'Study bonus   +{skills.language_bonus(sim)}%',
                        '\n'.join(body), level/100)
    else:
        for item in SKILLS.values():
            if item.group == tab:
                yield _discipline(sim,item)


def rows_for(sim,tab):
    return list(entries(sim,tab)) or [
        Entry('No checks yet','','Training record','Work in the field to record your last 18 training checks.',0)]


def _mastery(sim,route):
    """Salvaging skill points are distinct from level-up talent points."""
    from worldseed.sim.commands import (
        SalvagePerkCommand, ResetSalvagePerksCommand, ResearchSalvageDossierCommand)
    view=sim.salvaging.perk_view()
    status=route.payload.get("status","")
    commands=[]
    rows=[]
    for path in view["paths"]:
        for node in path["perks"]:
            label="Known" if node["owned"] else "Open" if node["available"] else "Locked"
            heading=f"{path['label']} {node['tier']}   /   Rank {node['level']}   /   {label}"
            note=f"{view['points']} salvage points. Unlock each path in order.\n\n"
            mark="Yes" if node["owned"] else "+" if node["available"] else f"R{node['level']}"
            rows.append(Entry(node["name"],mark,heading,note+node["description"]+"\n\n"+status,0,"Learn perk"))
            commands.append(SalvagePerkCommand(sim.player_id,node["id"]))
    rows.append(Entry("Refund perks",str(view["respecs"]),"Mastery",
                      "Use one reset token to refund all salvage points.\n\n"+status,0,"Refund all"))
    commands.append(ResetSalvagePerksCommand(sim.player_id))
    for sid,sources in sorted(sim.state.player_salvage_dossiers.items()):
        if not sources or sid not in sim.registry.structures:
            continue
        rows.append(Entry(sim.registry.structures[sid].name,f"{len(sources)}/3","Lost Arts",
                          "Research three sources at this workshop.\n\n"+status,0,"Research"))
        commands.append(ResearchSalvageDossierCommand(sim.player_id,sid))
    route.payload["commands"]=commands
    return rows


def _buy(sim,route):
    sim.execute(route.payload["commands"][route.selected])
    route.payload["status"]=sim.log[-1].message if sim.log else ""
    route.scroll=0


def _text(term,sim,nav,route):
    from .widgets import select_menu, view_text
    while True:
        tab = select_menu(term,route.title,[(s,s) for s in SECTIONS],state=route)
        if not tab:
            return
        child = nav.push(RouteState('skills-section',tab))
        try:
            while True:
                rows = rows_for(sim,tab)
                choices = [(str(i),f'{r.title}   {r.mark}') for i,r in enumerate(rows)]
                choices += [("talent:"+item.key, "Talents · "+item.title) for item in SKILLS.values() if item.group == tab]
                if SKILLS["salvaging"].group == tab:
                    choices.append(("mastery","Salvage mastery"))
                pick = select_menu(term,tab,choices,state=child)
                if pick is None:
                    break
                if pick=="mastery":
                    mastery=nav.push(RouteState("salvage-mastery","Salvage mastery"))
                    try:
                        while True:
                            entries=_mastery(sim,mastery)
                            actions=[(str(i),f"{e.subtitle} / {e.title} / {e.mark}") for i,e in enumerate(entries)]
                            idx=select_menu(term,mastery.title,actions,state=mastery)
                            if idx is None:
                                break
                            mastery.selected=int(idx)
                            row=entries[mastery.selected]
                            page=nav.push(RouteState("mastery-detail",row.title))
                            try:
                                if select_menu(term,row.title,[("buy",row.action)],subtitle=row.body,state=page):
                                    _buy(sim,mastery)
                            finally:
                                nav.back()
                    finally:
                        nav.back()
                    continue
                if pick.startswith("talent:"):
                    talent_page.text_tree(term,sim,nav,pick[7:])
                    continue
                row = rows[int(pick)]
                page = nav.push(RouteState('skill-detail',row.title))
                try:
                    view_text(term,'\n\n'.join(v for v in (row.subtitle,row.action,row.body) if v),
                              title=row.title,state=page)
                finally:
                    nav.back()
        finally:
            nav.back()


def draw(term,sim,route):
    """Draw the selected index, chapter or appendix. The caller handles input."""
    data=route.payload
    tab=data['tab']
    if route.route_id=='talent-tree':
        x,y,w,h,*_=term._floating_feature_shell('skill_folio','Player','',show_heading=False)
        term._current_presentation='skill_folio'
        term._static_atlas_view=False
        term._folio_next_frame=0
        data['cover']=term.pg.Rect(x,y,w,h)
        return talent_page.draw(term,sim,route,data['cover'])
    cover,left,right=skill_binding.spread(term,tab,skill_pages.FOLIO_TABS)
    data['cover']=cover
    if route.route_id=='skill-chapter':
        entry=_discipline(sim,SKILLS[skill_pages.CHAPTERS[tab][route.selected]])
        rows=skill_pages.chapter(term,sim,route,(left,right),entry)
    elif route.route_id=="salvage-mastery":
        rows=skill_pages.annex(term,route,(left,right),_mastery(sim,route))
    elif route.route_id=='skill-appendix':
        rows=skill_pages.annex(term,route,(left,right),rows_for(sim,data['section']))
    else:
        rows=skill_pages.index(term,sim,route,(left,right))
    now=term.pg.time.get_ticks()
    if skill_binding.turn_frame(term,cover,data.get('turn'),now):
        term._folio_next_frame=now+16
    else:
        data.pop('turn',None)
        term._folio_next_frame=0
    return rows


def _turn(term,route,direction,leaves=1):
    """Capture the outgoing spread before painting the destination."""
    if not getattr(term,'_reduced_motion',False):
        cover=route.payload['cover']
        route.payload['turn']=skill_binding.Turn(
            term.screen.subsurface(cover).copy(),direction,None,leaves)


def _switch(index,tab):
    data=index.payload
    data['saved'][data['tab']]=index.selected
    index.selected=data['saved'].get(tab,0)
    data['tab']=tab


def _index_input(term,nav,index,key,rows):
    data=index.payload
    tab=data['tab']
    if key in ('BOOK:log','BOOK:words'):
        words=key=='BOOK:words'
        nav.push(RouteState('skill-appendix','Languages' if words else 'Training log',
                            payload={'tab':tab,'section':'Languages' if words else 'Recent'}))
    elif key in ('\r','\n','ENTER') or key.startswith('BOOK:row:'):
        if key.startswith('BOOK:row:'):
            index.selected=int(key.split(':')[-1])
        nav.push(RouteState('skill-chapter','Chapter',selected=index.selected,payload={'tab':tab}))
    elif key in ('LEFT','RIGHT','\t','[',']'):
        step=-1 if key in ('LEFT','[') else 1
        tabs=skill_pages.TABS
        _turn(term,index,step)
        _switch(index,tabs[(tabs.index(tab)+step)%len(tabs)])
    elif key in ('BOOK:prev','BOOK:next','PGUP','PGDN'):
        step=-1 if key in ('BOOK:prev','PGUP') else 1
        target=data['page']+step
        _turn(term,index,step)
        if 0<=target<data['count']:
            offset=target*data['capacity']
            start=data['split']
            if offset<start and (index.selected<start or offset>=len(rows)-start):
                index.selected=offset
            else:
                index.selected=start+offset
        else:
            tabs=skill_pages.TABS
            _switch(index,tabs[(tabs.index(tab)+step)%len(tabs)])
    elif key in ('UP','DOWN','HOME','END'):
        step={'UP':-1,'DOWN':1,'HOME':-len(rows),'END':len(rows)}[key]
        index.selected=max(0,min(len(rows)-1,index.selected+step))
        row = index.selected if index.selected < data['split'] else index.selected-data['split']
        page = row // data['capacity']
        if page != data['page']:
            _turn(term,index,1 if page>data['page'] else -1)


def _read_input(term,sim,nav,route,key,rows):
    data=route.payload
    old = route.selected, route.scroll
    if route.route_id=="skill-chapter" and rows[route.selected]=="salvaging" and key in ("BOOK:mastery","m","M"):
        nav.push(RouteState("salvage-mastery","Salvage mastery",payload={"tab":data["tab"]}))
    elif route.route_id=="salvage-mastery" and key in ("BOOK:buy","ENTER","\r","\n"):
        _buy(sim,route)
    elif route.route_id=='skill-chapter' and key in ('BOOK:talents','ENTER','\n','\r'):
        nav.push(RouteState('talent-tree','Talents',payload={'tab':data['tab'],'skill':rows[route.selected]}))
    elif route.route_id=="salvage-mastery" and key in ("UP","DOWN"):
        route.selected=max(0,min(len(rows)-1,route.selected+(-1 if key=="UP" else 1)))
        route.scroll=0
    elif key in ('ESC','BOOK:index'):
        nav.back()
    elif key in ('BOOK:earlier','BOOK:later','[',']','UP','DOWN'):
        step=-1 if key in ('BOOK:earlier','[','UP') else 1
        route.scroll=max(0,min(data['last_page'],route.scroll+step))
    elif key.startswith('BOOK:row:') and route.route_id in ('skill-appendix','salvage-mastery'):
        route.selected=int(key.split(':')[-1])
        route.scroll=0
    elif key in ('LEFT','RIGHT','PGUP','PGDN','BOOK:next','BOOK:previous','HOME','END'):
        step=-1 if key in ('LEFT','PGUP','BOOK:previous','HOME') else 1
        dest=route.selected+(len(rows) if key in ('HOME','END') else 1)*step
        target=max(0,min(len(rows)-1,dest))
        if target!=route.selected:
            route.selected=target
            route.scroll=0
    current = route.selected, route.scroll
    if old != current:
        _turn(term, route, 1 if current > old else -1)


def show(term,sim,nav=None,*,attributes=False):
    from . import attribute_sheet
    nav=nav or NavigationStack(RouteState('player','Player'))
    depth=nav.depth
    index=nav.push(RouteState('skills','Skills',payload={'tab':'Combat','saved':{}}))
    try:
        if not hasattr(term,'_floating_feature_shell'):
            return _text(term,sim,nav,index)
        def attributes_page(source=None):
            if source:
                _turn(term,source,1,4 if source.payload.get("tab")=="Combat" else 1)
            return attribute_sheet.read(term,sim,nav,source.payload.pop("turn",None) if source else None,index)

        previous=None
        if attributes:
            key=attributes_page()
            if not key or key=='BOOK:close':return
            _switch(index,key[9:])
        while True:
            route=nav.current
            rows=draw(term,sim,route)
            if route is index:
                page=route.payload['page']
            elif route.route_id=='talent-tree':
                page=0
            else:
                page=route.selected
            stamp=(route.route_id,route.payload['tab'],page,route.scroll)
            if stamp!=previous:
                turn(term,route.payload.get("turn"))
                previous=stamp
            term.pg.display.flip()
            key=term.read_key()
            if key in ('RESIZE','UI_REDRAW'):
                continue
            route.payload.pop('turn',None)
            if key=='BOOK:close' or (key=='ESC' and route is index):
                return
            if key=='BOOK:tab:Attributes':
                key=attributes_page(route)
                if key=='BOOK:close':return
                if not key:continue
                previous=None  # The same index tab is a new turn after leaving Attributes.
            if key.startswith('BOOK:tab:') and key[9:] in skill_pages.TABS:
                while nav.current is not index:
                    nav.back()
                if not index.payload.pop('returning',False) and (key[9:] != route.payload['tab'] or route is not index):
                    tabs = skill_pages.FOLIO_TABS
                    _turn(term,route,1 if tabs.index(key[9:])>tabs.index(route.payload['tab']) else -1)
                    index.payload['turn']=route.payload.get('turn')
                _switch(index,key[9:])
            elif route.route_id=='talent-tree':
                talent_page.handle(sim,nav,route,key,rows)
            elif route is index:
                _index_input(term,nav,index,key,rows)
            else:
                _read_input(term,sim,nav,route,key,rows)
                if route.route_id=='skill-chapter':
                    index.selected=route.selected
            if (route is not nav.current and not key.startswith('BOOK:tab:')
                    and 'talent-tree' not in (route.route_id, nav.current.route_id)):
                _turn(term, route, -1 if key in ('ESC','BOOK:index') else 1)
                nav.current.payload['turn'] = route.payload.pop('turn', None)
    finally:
        while nav.depth>depth:
            nav.back()
        if hasattr(term,'_current_presentation'):
            term._current_presentation=''
            term._folio_next_frame=0

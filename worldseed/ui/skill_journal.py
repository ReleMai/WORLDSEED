"""Bound player folio. Only a confirmed drill dispatches a simulation command."""
from dataclasses import dataclass

from worldseed.sim.commands import PracticeSkillCommand
from worldseed.systems import skills, language
from worldseed.systems.skill_catalog import ATTRIBUTES, SKILLS, GROUPS
from . import skill_binding, skill_pages
from .session import RouteState, NavigationStack

SECTIONS = (*GROUPS, 'Recent', 'Languages')


@dataclass(frozen=True)
class Entry:
    title: str
    mark: str
    subtitle: str
    body: str
    progress: float
    drill: str = ''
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
        lines += ['FIELD EXPERIENCE', 'Improve this skill through field work. It has its own practice requirements.']
    else:
        chance=max(0,min(20,21-(12+rank)+(score-5+rank)))*5
        lines += ['TRAINING CHECK',
                  f'd20 {score-5+rank:+d} against {12+rank}   ·   {chance}% chance of bonus XP',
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
            lines += ['', 'Practice these techniques at the bench to finish related work faster.']
        if key in ('linguistics','reading','writing','translation','scholarship'):
            lines += ['', f'Combined language study bonus   +{skills.language_bonus(sim)}%']
    drill = key if key not in skills.LEGACY and rank < skills.DRILL_LIMIT else ''
    if drill:
        lines += ['', 'BEGINNER DRILLS', 'Earn 5 XP plus bonuses. Train in the field after rank 2.']
    recent=next((row for row in reversed(state.player_skill_log) if row['key']==key),None)
    if recent:
        lines += ['', 'LAST PRACTICE', f'Rolled {recent["die"]} {recent["mod"]:+d} against {recent["target"]}. Gained {recent["gain"]} XP.']
    return Entry(item.title, str(rank), f'{attribute} {score}   /   {progress}',
                 '\n'.join(lines), min(1,(rank+xp/needed)/10), drill, item.action)


def entries(sim, tab):
    state = sim.state
    if tab == 'Recent':
        for row in reversed(state.player_skill_log):
            item = SKILLS[row['key']]
            total = row['die'] + row['mod']
            result = 'Success' if total >= row['target'] else 'Practice'
            minute = row['minute']
            note = (f'{result.upper()}\nRolled {row["die"]} {row["mod"]:+d} = {total} '
                    f'against {row["target"]}.\nGained {row["gain"]} XP. Rank after practice   {row["rank"]}.'
                    f'\n\n{item.group.upper()}\n{item.action}')
            yield Entry(item.title, f'+{row["gain"]}', f'Day {minute//1440+1}   {minute//60%24:02d}:{minute%60:02d}',
                        note, min(1,total/row['target']))
    elif tab == 'Languages':
        for code in sorted(set(state.player_languages)|set(state.player_vocabulary)|{language.TRADE}):
            level = language.level(state,code)
            words = state.player_vocabulary.get(code,[])
            body = ['MY VOCABULARY']
            body.extend(f'{language.word(state,code,w)}   /   {w}' for w in words)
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
        Entry('No checks yet','','Practice record','Complete a drill or work in the field to record your last 18 training checks.',0)]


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
                pick = select_menu(term,tab,[(str(i),f'{r.title}   {r.mark}') for i,r in enumerate(rows)],state=child)
                if pick is None:
                    break
                row = rows[int(pick)]
                page = nav.push(RouteState('skill-detail',row.title))
                try:
                    if row.drill:
                        choice = select_menu(term,row.title,
                            [('view','Study notes'),('practice','Practice for 30 minutes and 6 stamina')],
                            subtitle=row.subtitle,state=page)
                        if choice=='practice':
                            sim.execute(PracticeSkillCommand(sim.player_id,row.drill))
                            continue
                        if not choice:
                            continue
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
    cover,left,right=skill_binding.spread(term,tab,skill_pages.TABS)
    data['cover']=cover
    if route.route_id=='skill-chapter':
        entry=_discipline(sim,SKILLS[skill_pages.CHAPTERS[tab][route.selected]])
        data['drill']=entry.drill
        rows=skill_pages.chapter(term,sim,route,(left,right),entry)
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


def _turn(term,route,direction):
    """Capture one old spread on explicit page turns, never on direct jumps."""
    if not getattr(term,'_reduced_motion',False):
        cover=route.payload['cover']
        route.payload['turn']=skill_binding.Turn(
            term.screen.subsurface(cover).copy(),direction,term.pg.time.get_ticks())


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
        nav.push(RouteState('skill-appendix','Languages' if words else 'Practice log',
                            payload={'tab':tab,'section':'Languages' if words else 'Recent'}))
    elif key in ('\r','\n','ENTER') or key.startswith('BOOK:row:'):
        if key.startswith('BOOK:row:'):
            index.selected=int(key.split(':')[-1])
        nav.push(RouteState('skill-chapter','Chapter',selected=index.selected,payload={'tab':tab}))
    elif key in ('LEFT','RIGHT','\t','[',']'):
        step=-1 if key in ('LEFT','[') else 1
        tabs=skill_pages.TABS
        _switch(index,tabs[(tabs.index(tab)+step)%len(tabs)])
    elif key in ('BOOK:prev','BOOK:next','PGUP','PGDN'):
        step=-1 if key in ('BOOK:prev','PGUP') else 1
        target=data['page']+step
        if 0<=target<data['count']:
            _turn(term,index,step)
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


def _read_input(term,sim,nav,route,key,rows):
    data=route.payload
    drill=data.get('drill')
    if key in ('BOOK:drill','\r','\n','ENTER') and drill:
        if data.get('pending')!=drill:
            data['pending']=drill
        else:
            data.pop('pending')
            sim.execute(PracticeSkillCommand(sim.player_id,drill))
            data['notice']=sim.log[-1].message if sim.log else ''
        return
    if key=='ESC' and data.pop('pending',None):
        return
    data.pop('pending',None)
    data.pop('notice',None)
    if key in ('ESC','BOOK:index'):
        nav.back()
    elif key in ('BOOK:earlier','BOOK:later','[',']','UP','DOWN'):
        step=-1 if key in ('BOOK:earlier','[','UP') else 1
        route.scroll=max(0,min(data['last_page'],route.scroll+step))
    elif key.startswith('BOOK:row:') and route.route_id=='skill-appendix':
        route.selected=int(key.split(':')[-1])
        route.scroll=0
    elif key in ('LEFT','RIGHT','PGUP','PGDN','BOOK:next','BOOK:previous','HOME','END'):
        step=-1 if key in ('LEFT','PGUP','BOOK:previous','HOME') else 1
        dest=route.selected+(len(rows) if key in ('HOME','END') else 1)*step
        target=max(0,min(len(rows)-1,dest))
        if target!=route.selected:
            _turn(term,route,step)
            route.selected=target
            route.scroll=0


def show(term,sim,nav=None):
    nav=nav or NavigationStack(RouteState('player','Player'))
    depth=nav.depth
    index=nav.push(RouteState('skills','Skills',payload={'tab':'Combat','saved':{}}))
    try:
        if not hasattr(term,'_floating_feature_shell'):
            return _text(term,sim,nav,index)
        while True:
            route=nav.current
            rows=draw(term,sim,route)
            term.pg.display.flip()
            key=term.read_key()
            if key in ('RESIZE','UI_REDRAW'):
                continue
            route.payload.pop('turn',None)
            if key=='BOOK:close' or (key=='ESC' and route is index):
                return
            if key.startswith('BOOK:tab:') and key[9:] in skill_pages.TABS:
                if route is not index:
                    nav.back()
                _switch(index,key[9:])
            elif route is index:
                _index_input(term,nav,index,key,rows)
            else:
                _read_input(term,sim,nav,route,key,rows)
                if route.route_id=='skill-chapter':
                    index.selected=route.selected
    finally:
        while nav.depth>depth:
            nav.back()
        if hasattr(term,'_current_presentation'):
            term._current_presentation=''
            term._folio_next_frame=0

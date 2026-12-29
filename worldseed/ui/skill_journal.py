"""Bound player folio. Only a confirmed drill dispatches a simulation command."""
from dataclasses import dataclass
from functools import lru_cache

from worldseed.sim.commands import PracticeSkillCommand
from worldseed.systems import skills, language
from worldseed.systems.skill_catalog import ATTRIBUTES, SKILLS, GROUPS
from .book_spread import INK, FAINT, RULE, RED, TEAL, open_spread, _button, _label, _rule, paragraphs, typeset
from .gpu_control_art import load_icon
from .journal_pages import turn_index
from .lore_journal import _choose_tab
from .lore_book import _tabs
from .session import RouteState, NavigationStack

SECTIONS = ('Attributes', 'Recent', *GROUPS, 'Languages')


@dataclass(frozen=True)
class Entry:
    title: str
    mark: str
    subtitle: str
    body: str
    progress: float
    drill: str = ''


def _discipline(sim, item):
    state = sim.state
    key = item.key
    rank = state.player_skills.get(key, 0)
    xp = skills.points(state, key)
    needed = skills.threshold(key, rank)
    attribute = ATTRIBUTES[item.attribute][0]
    score = skills.score(sim, item.attribute)
    progress = 'Mastered' if rank >= 10 else f'{xp} / {needed} XP'
    lines = ['FIELD PRACTICE', item.action]
    if key not in skills.LEGACY:
        lines += ['', 'TRAINING CHECK',
                  f'd20 {score-5+rank:+d} against {12+rank}. A success adds 1 XP. A natural 20 adds another.']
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
        lines += ['', 'Beginner drills cost 30 minutes and 6 stamina. Continue in the field after rank 2.']
    return Entry(item.title, str(rank), f'{attribute} {score}   /   {progress}',
                 '\n'.join(lines), min(1,(rank+xp/needed)/10), drill)


def entries(sim, tab):
    state = sim.state
    if tab == 'Attributes':
        for key, (name, use) in ATTRIBUTES.items():
            level = skills.score(sim,key)
            progress = state.player_attribute_xp.get(key,0)
            related = ', '.join(s.title for s in SKILLS.values() if s.attribute == key)
            note = (f'{progress} / {level} linked rank gains. Raise a linked skill through practice '
                    'to develop this attribute.') if level < 10 else 'This attribute is fully developed.'
            body = (f'IN THE FIELD\n{use}\n\nGROWTH\n{note}\n\nLINKED DISCIPLINES\n{related}'
                    '\n\nEach point above or below five modifies your training roll by one.')
            yield Entry(name, str(level), f'{level-5:+d} on linked rolls', body, min(level/10,1))
    elif tab == 'Recent':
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


def _pager(term, page, current, count, prev, after, title=''):
    y = page.bottom-14
    for x, key, mark in ((page.left,prev,'<'),(page.right-32,after,'>')):
        _button(term,term.pg.Rect(x,y-14,32,28),'BOOK:'+key,mark)
    _label(term,f'{title}{current+1} / {count}',(page.centerx,y),14,FAINT,page.w-70,center=True,bold=True)


@lru_cache(maxsize=2)
def _seal(pg, size):
    return load_icon(pg,'skills',size)


def draw(term, sim, route):
    data = route.payload
    tab = data['tab']
    rows = rows_for(sim,tab)
    route.selected = max(0,min(route.selected,len(rows)-1))
    selected = rows[route.selected]
    width = 109 if term.screen.get_width()<885 else 122
    spread, left, right = open_spread(term,tab_width=width)
    _tabs(term,spread,tab,width,SECTIONS)
    pg = term.pg
    small = left.w<315 or left.h<435
    size = 14 if small else 17
    seal_size = 33 if small else 48
    seal = _seal(pg,seal_size)
    term.screen.blit(seal,(left.x,left.y))
    title = f'{tab}   /   {len(rows)}'
    _label(term,'PLAYER JOURNAL',(left.x+seal_size+6,left.y+8),11,RED,left.w-seal_size-6,bold=True)
    _label(term,title,(left.x+seal_size+6,left.y+29),17 if small else 22,TEAL,left.w-seal_size-6,display=True)
    _rule(term,left,left.y+52)
    height = min(53,max(29,(left.h-103)//min(12,len(rows))))
    count = data['capacity'] = max(1,(left.h-103)//height)
    start = route.selected//count*count
    for i,row in enumerate(rows[start:start+count]):
        rect = pg.Rect(left.x,left.y+60+i*height,left.w,height-2)
        active = start+i==route.selected
        if active or rect.collidepoint(term._last_mouse):
            pg.draw.rect(term.screen,(223,195,147) if active else (236,212,173),rect,border_radius=4)
        if active:
            pg.draw.rect(term.screen,RED,(rect.x,rect.y,3,rect.h))
        width = max(0,min(104,rect.w//4)) if rect.w>=305 else 0
        _label(term,row.title,(rect.x+9,rect.centery),size,RED if active else INK,
               rect.w-width-64,bold=active)
        _label(term,row.mark,(rect.right-23,rect.centery),size,TEAL,42,bold=True,center=True)
        if width:
            bar = pg.Rect(rect.right-45-width,rect.centery-2,width,5)
            pg.draw.rect(term.screen,RULE,bar,border_radius=2)
            bar.w = int(width*row.progress)
            pg.draw.rect(term.screen,TEAL,bar,border_radius=2)
        term._ui_target(rect,'BOOK:row:'+str(start+i))
    _pager(term,left,start//count,(len(rows)+count-1)//count,'prev','next','Page ')
    _label(term,selected.title,(right.centerx,right.top+17),19 if small else 26,TEAL,right.w-24,display=True,center=True)
    _label(term,selected.subtitle,(right.centerx,right.top+43),size,RED,right.w,bold=True,center=True)
    _rule(term,right,right.top+62)
    leaves = typeset(term, selected.body, right.w, max(30,right.h-175), size)
    data['last_page'] = len(leaves)-1
    data['reading_box'] = right
    route.scroll = min(route.scroll,len(leaves)-1)
    paragraphs(term,leaves[route.scroll],right.x,right.y+77,size)
    if len(leaves)>1:
        _pager(term,right.move(0,-61),route.scroll,len(leaves),'earlier','later')
    if selected.drill:
        label = 'Confirm   /   30 min, 6 stamina' if data.get('pending') else 'Practice   /   30 min, 6 stamina'
        if right.w<210:
            label = ('Confirm' if data.get('pending') else 'Drill')+'   /   30m, 6 stamina'
        _button(term,pg.Rect(right.x,right.bottom-56,right.w,31),'BOOK:drill',label,main=True)
    hint = data.get('notice') or (
        'Enter to confirm   /   Esc to cancel' if data.get('pending') else
        '[  ]   ·   Read on' if len(leaves)>1 and small else
        'Left / Right   ·   Tabs' if small else
        'Left / Right   ·   Tabs      Up / Down   ·   Entries      [  ]   ·   Pages')
    _label(term,hint,(right.centerx,right.bottom-10),13,FAINT,right.w,center=True)
    return rows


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
                    view_text(term,row.subtitle+'\n\n'+row.body,title=row.title,state=page)
                finally:
                    nav.back()
        finally:
            nav.back()


def show(term,sim,nav=None):
    nav = nav or NavigationStack(RouteState('player','Player'))
    data = {'tab':'Attributes','saved':{}}
    route = nav.push(RouteState('skills','Skills & Attributes',payload=data))
    try:
        if not hasattr(term,'_floating_feature_shell'):
            return _text(term,sim,nav,route)
        while True:
            rows = draw(term,sim,route)
            term.pg.display.flip()
            key = term.read_key()
            if key in ('UI_REDRAW','RESIZE'):
                continue
            entry = rows[route.selected]
            if key in ('BOOK:drill','\r','\n','ENTER') and entry.drill:
                if data.get('pending') != entry.drill:
                    data['pending'] = entry.drill
                else:
                    data.pop('pending')
                    sim.execute(PracticeSkillCommand(sim.player_id,entry.drill))
                    data['notice'] = sim.log[-1].message if sim.log else ''
                continue
            if key == 'ESC' and not data.pop('pending',None):
                return
            data.pop('pending',None)
            data.pop('notice',None)
            if key in ('LEFT','RIGHT'):
                i = SECTIONS.index(data['tab'])+(1 if key=='RIGHT' else -1)
                _choose_tab(route, SECTIONS[i%len(SECTIONS)])
            elif key.startswith('BOOK:tab:') and key[9:] in SECTIONS:
                _choose_tab(route,key[9:])
            elif key in ('[',']'):
                turn_index(term,route,rows,'BOOK:earlier' if key=='[' else 'BOOK:later')
            else:
                turn_index(term,route,rows,key)
    finally:
        nav.back()
        if hasattr(term,'_current_presentation'):
            term._current_presentation=''

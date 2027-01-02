"""A detached reading list. Build on journal entry, never on background redraws."""
from dataclasses import dataclass
from hashlib import blake2b

from worldseed.systems.commissions import jobs
from worldseed.systems import conversation, npc_progression, progression, talents
from worldseed.systems.place_knowledge import describe
from worldseed.systems.skill_catalog import SKILLS
from .quest_board import _instructions, _summary
from . import journal_personal
from .screens import _known_books, _known_artifacts, _known_events


@dataclass(frozen=True)
class Entry:
    key: str
    title: str
    kind: str
    text: str
    point: tuple | None = None
    speaker: str = ""
    children: tuple["Entry", ...] = ()


SECTIONS = ('Journey','Quests','Conversations','Notoriety','Places','People','Factions','Lore','Knowledge','Faith','Magic','Chronicle','Records','Ledger','Wildlife','Notes','Bookmarks')
CHAPTERS = {
    'Personal': ('Journey','Quests','Conversations','Notoriety','Notes','Bookmarks'),
    'World': ('Places','People','Factions','Lore','Knowledge','Faith','Chronicle','Records','Ledger'),
    'Magic': ('Magic',),
    'Wildlife': ('Wildlife',),
}


def chapter(section):
    return next(label for label, tabs in CHAPTERS.items() if section in tabs)


def _id(value):
    # Notes from conversations and old rumors have no stored record ID.
    return blake2b(str(value).encode(), digest_size=12).hexdigest()


def _date(minute):
    return f'Year {minute//172800+1}   ·   Day {minute//1440%120+1}   ·   {minute//60%24:02}:{minute%60:02}'


def _plain(value):
    return str(value).split(':')[-1].replace('_',' ').strip().capitalize()


def _known(table, keys):
    return [table[k] for k in sorted(set(keys)) if k in table]


def reading_list(sim):
    state = sim.state
    journal = state.field_journal
    pages = {name:[] for name in SECTIONS}

    def add(tab, key, title, kind, *lines, point=None, speaker="", children=()):
        text = '\n'.join(str(line) for line in lines if line)
        pages[tab].append(Entry(key if len(key)<=256 else _id(key), title, kind, text, point,
                                speaker, children))

    towns = set(state.discovered_settlements)
    visited = set(state.visited_settlements) & towns
    people = _known(state.npcs, state.discovered_npcs)
    factions = _known(state.factions, state.discovered_factions)
    settlements = _known(state.settlements, visited)
    add('Journey', 'overview', state.player_name, f'Field journal · Level {progression.summary(state).level}',
        _date(state.clock_minute),
        f'Settlements visited   ·   {len(visited)}      People known   ·   {len(people)}',
        f'Species recognized   ·   {len(state.discovered_species)}      Stories learned   ·   {len(state.discovered_events)}',
        'Speak to travelers, follow directions and read books to fill these pages.',
        'Bookmark a passage to find it again. Attach a copy to explored ground or write your own field note.')
    introduced = set(state.introduced_npcs)
    histories = {}
    for row in reversed(state.conversation_notes):
        key = _id((row['speaker'],row['minute'],row['reply'],row['topic']))
        add('Journey','talk:'+key,row['name'],row['label'],_date(row['minute']),row['reply'])
        histories.setdefault(row['speaker'],[]).append(row)
    conversations = {}
    for uid,history in histories.items():
        notes = tuple(Entry("exchange:"+str(i),row["label"],_date(row["minute"]),row["reply"])
                      for i,row in enumerate(history))
        conversations[uid] = notes
        first = history[0]
        add("Conversations","speaker:"+uid,first["name"],
            "1 exchange" if len(notes)==1 else f"{len(notes)} exchanges",
            *(f'{note.kind}\n{note.title}\n“{note.text}”\n' for note in notes),
            speaker=uid if uid in introduced else "",children=notes)
    journal_personal.warrants(sim,add)
    for rumor in reversed(state.player_rumors):
        add('Journey','rumor:'+_id(rumor),rumor,'Heard in passing',rumor)
    from worldseed.systems.frontier_contracts import journal as frontier_journal
    frontier_journal(sim,add)
    for job in jobs(sim):
        detail = (_instructions(sim, job, True) if job.status=='active' else
                  [job.issuer,job.reason,f'Paid {job.copper}c' if job.status=='delivered' else 'Funds returned'])
        add('Quests','job:'+job.uid,_summary(sim,job),job.status.title(),*detail)
    for uid in sorted(towns | set(state.place_reports)):
        town, report = state.settlements.get(uid), state.place_reports.get(uid)
        if not town:
            continue
        # Use the recorded report, never a rumored town's exact center.
        point = (town.x,town.y) if uid in visited else None
        add('Places','town:'+uid,town.name,'Visited' if point else 'By report',
            f'Center at {point[0]}, {point[1]}' if point else 'Not yet visited.',
            describe(report,state.clock_minute) if report else '',point=point)
        if point and getattr(town, "founding_population", 0):
            from .town_accounts import town_accounts
            version = getattr(getattr(sim, "world", None), "settlement_plan_version", 0)
            add('Places','accounts:'+uid,town.name+'  ·  Affairs',
                'Capital' if town.is_capital else 'Town register', *town_accounts(state, town, version), point=point)
    for site in _known(state.dungeon_sites, state.discovered_sites):
        add('Places','site:'+site.uid,site.name,'Historical site',f'Known level {site.z}')
    for site in _known(state.claim_monuments,state.discovered_sites):
        if site.placement_pending:continue
        add('Places','monument:'+site.uid,_plain(site.monument_type),'Claim monument',
            f'Region {site.region_x}, {site.region_y}',point=(site.x,site.y))
    for token, report in sorted(state.learned_regions.items()):
        controller = state.factions.get(report.get('faction_id'))
        owner = controller.name if controller and controller.uid in state.discovered_factions else ''
        goods = ', '.join(_plain(v) for v in report.get('resources',()))
        add('Places','region:'+token,'Region '+token,'Local testimony',
            owner,goods or 'No regional goods recorded.')
    for route in _known(state.trade_routes, state.discovered_routes):
        if {route.origin,route.destination} <= towns:
            a,b = state.settlements.get(route.origin),state.settlements.get(route.destination)
            if a and b:
                add('Places','trade:'+route.uid,f'{a.name} to {b.name}','Trade route',
                    f'A known trading road between {a.name} and {b.name}.',
                    'Walk the route to survey the road on your map.')
    # A crowded ledger often alternates more professions than the talent
    # tree cache holds. Resolve each distinct title just once per opening.
    titles = {}
    for npc in sorted(people,key=lambda n:(n.uid not in introduced,n.name,n.uid)):
        town = state.settlements.get(npc.settlement_id) if npc.settlement_id in towns else None
        abilities = []
        for node_id in npc_progression.talents(npc):
            if node_id not in titles:
                titles[node_id] = talents.lookup(node_id).title
            abilities.append(titles[node_id])
        profession = f'{_plain(npc.occupation)} · Level {npc_progression.level(npc)}'
        if npc.uid in introduced:
            profession += ' · '+conversation.attitude(npc)
        add('People','person:'+npc.uid,npc.name,profession,
            'Introduced in person' if npc.uid in introduced else 'Known by name',
            *journal_personal.standing(state,npc,histories.get(npc.uid,()),_date),
            f'From {town.name}' if town else '',
            'Specialty   ·   '+SKILLS[npc_progression.discipline(npc)].title,
            'Talents   ·   ' + ', '.join(abilities),
            speaker=npc.uid if npc.uid in introduced else "",children=conversations.get(npc.uid,()))
    for faction in factions:
        wars = [f.name for f in factions if f.uid in faction.at_war]
        add('Factions','faction:'+faction.uid,faction.name,f'Standing {state.player_faction_reputation.get(faction.uid,0):+d}',
            _plain(faction.archetype), _plain(faction.doctrine),
            'At war with '+', '.join(wars) if wars else '',
            f'Reputation {state.player_faction_reputation.get(faction.uid,0):+d}')
    cultures = {o.culture_id for o in people+settlements+factions}
    religions = {o.religion_id for o in people+settlements}
    for c in _known(state.cultures,cultures):
        add('Lore','culture:'+c.uid,c.name,'Culture',
            'Values   ·   '+', '.join(c.values), 'Taboos   ·   '+', '.join(c.taboos),
            'Craft   ·   '+_plain(c.craft_bias), 'Architecture   ·   '+_plain(c.architecture_style))
    for r in _known(state.religions,religions):
        add('Faith','faith:'+r.uid,r.name,'Faith',f'{r.deity}   ·   '+', '.join(r.domains),
            'Ritual   ·   '+r.ritual,'Taboo   ·   '+r.taboo,'Sacred animal   ·   '+_plain(r.sacred_animal))
    events = set(state.discovered_events)
    for myth in state.myths.values():
        if myth.origin_event_uid in events and myth.culture_id in cultures:
            add('Lore','myth:'+myth.uid,myth.title,'Myth',myth.belief)
    for table, category in ((state.libraries,'Library'),(state.knowledge_schools,'School'),
                            (state.religious_institutions,'Religious institution')):
        for place in table.values():
            town = state.settlements.get(place.settlement_id)
            if town and town.uid in visited:
                add('Lore','study:'+place.uid,place.name,category,town.name,
                    _plain(getattr(place,'focus','')),_plain(getattr(place,'doctrine','')),
                    f'{len(place.book_uids)} books' if category=='Library' else '')
    from worldseed.systems.reading import anthology, read_stories, title as book_title
    from worldseed.systems.language_books import locked
    for key,title,author,body in reversed(read_stories(state)):
        add('Lore','read:'+key,title,'By '+author,body)
    for book in _known_books(sim):
        subject = 'Untranslated' if locked(state,book,anthology().get(book.knowledge)) else _plain(book.knowledge)
        add('Knowledge','book:'+book.uid,book_title(state,book),'Manuscript','By '+book.author,subject)
    for item in _known_artifacts(sim):
        add('Records','artifact:'+item.uid,item.name,'Artifact · '+_plain(item.material),
            _plain(item.base_item),f'Quality   ·   {item.quality}',
            'Made in '+_date(item.created_minute))
    for key in sorted(state.player_knowledge):
        law = state.magic_laws.get(key.removeprefix('knowledge:'))
        if law and key.startswith('knowledge:'):
            add('Magic','spell:'+law.uid,f'{law.source} · {law.form}','Arcane law',
                f'Catalyst   ·   {law.catalyst}',f'Cost   ·   {law.stamina_cost} stamina',
                f'Time   ·   {law.time_constraint}',f'Terrain   ·   {law.terrain_constraint or "any"}',
                f'Instability   ·   {law.instability}')
        else:
            add('Knowledge','learned:'+key,_plain(key),'Learned knowledge',_plain(key))
    from worldseed.systems import language
    languages = tuple(journal_personal.languages(state,Entry))
    add('Knowledge','languages','Languages','Learning',f'Literacy   ·   {state.player_literacy}%',
        f'Small talk needs 25%, trade and local basics 40%, and detailed answers {language.FLUENT}%. Study numerals separately.',
        'Finish a book to learn its words. Gestures, signs and patient speakers can also help.',
        *(f"{row.title}   ·   {row.kind}" for row in languages),children=languages)
    # Lead with the language index even when the library spans many leaves.
    pages['Knowledge'].insert(0,pages['Knowledge'].pop())
    for event in sorted(_known_events(sim), key=lambda e:(e.minute,e.uid), reverse=True):
        add('Chronicle','event:'+event.uid,_plain(event.event_type),
            'Legend' if event.salience>=80 else 'Chronicle', _date(event.minute),event.summary)
    for row in reversed(state.legacy):
        add('Records','legacy:'+_id((row.name,row.died_minute)),row.name,'In memoriam',
            _date(row.died_minute),row.cause)
    latest = {}
    for sid,x,y,minute in sorted(journal.sightings.values(),key=lambda row:row[3]):
        latest[sid] = x,y,minute
    for animal in _known(sim.world.registry.species, state.discovered_species):
        x,y,minute = latest.get(animal.id, (None,None,None))
        add('Wildlife','animal:'+animal.id,animal.name,'Field guide',animal.description,animal.flavor,
            f'Diet   ·   {_plain(animal.diet)}',
            'No surface sighting recorded.' if minute is None else
            f'Last seen at {x}, {y}\n{_date(minute)}', point=(x,y) if minute is not None else None)
    add('Ledger','report:ledger','World ledger','Archive',
        'Look up people, factions, roads, books, artifacts, historical sites and events you have discovered.')
    for section, key, title in (('Knowledge','knowledge','Books and languages'),
                                ('Magic','magic','Rituals and contamination'),
                                ('Chronicle','history','Chronicle and legends'),
                                ('Records','people','People and institutions')):
        add(section,'report:'+key,title,'Reference','Open the full record to read more.')
    refresh_notes(pages,journal)
    return pages


def refresh_notes(pages, journal):
    pages['Notes'] = [Entry(n['uid'],n['title'],'Map note' if n['point'] else 'Personal note',
                            n['text'],tuple(n['point']) if n['point'] else None)
                      for n in reversed(journal.notes)]
    pages['Bookmarks'] = []
    lookup = {entry.key:entry for entries in pages.values() for entry in entries}
    for key in reversed(journal.bookmarks):
        pages['Bookmarks'].append(lookup.get(key) or Entry(
            key, 'Archived entry', 'Older record', 'This page has left your active records. You can remove this bookmark.'))

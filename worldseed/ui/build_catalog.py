"""Inventory-backed outdoor construction plans and retained catalogue navigation."""
from dataclasses import dataclass

from worldseed.entities.components import Inventory
from worldseed.sim.commands import BuildCommand, TillCommand
from worldseed.systems import ports
from worldseed.systems.home_design import materials
from worldseed.systems.homestead_blueprints import catalog, carried_material
from .session import NavigationStack, RouteState

TABS=('All','Structures','Camp','Workshop','Food','Farm','Homes','Port')
PREFIX='UI_ACTION:build:'
DIRECTIONS={'North':(0,-1),'East':(1,0),'South':(0,1),'West':(-1,0)}


@dataclass(frozen=True)
class Plan:
    key: str
    title: str
    group: str
    cost: dict
    description: str
    index: int = 0


def group(spec):
    if 'port' in spec.tags:
        return 'Port'
    if {'cooking','butchery','baking','fermentation','milling','fish_processing','drying'} & set(spec.uses):
        return 'Food'
    if 'station' in spec.tags:
        return 'Workshop'
    if {'furniture','bed','container'} & set(spec.tags) or 'rest' in spec.uses:
        return 'Camp'
    return 'Structures'


def catalogue(registry):
    """Each structure comes from the registry. Natural caches are never buildable."""
    rows=[]
    for spec in registry.structures.values():
        if 'natural_only' in spec.tags:
            continue
        rows.append(Plan(spec.id,spec.name,group(spec),spec.cost,spec.description))
    rows.append(Plan('till','Farm plot','Farm',{},
                     'Till open soil underfoot with a digging stick, hoe or other tilling tool.'))
    styles=sorted((s for s in catalog()[1].values() if s['home_id']=='log_cabin'),key=lambda s:s['id'])
    for index,style in enumerate(styles):
        description=f"Log cabin   ·   {style['door_position'].title()} door. Add rooms before placing a blueprint."
        rows.append(Plan(style['id'],style['name'],'Homes',materials({'home_id':'log_cabin'}),description,index))
    rows.sort(key=lambda row:(TABS.index(row.group),row.index,row.title,row.key))
    return {'All':rows, **{tab:[row for row in rows if row.group==tab]
                           for tab in TABS[1:] if any(row.group==tab for row in rows)}}


def quote(ctx,plan):
    """Current inventory counts for a single piece or the cabin's initial hall."""
    inv=ctx.entities.get(ctx.player_id,Inventory)
    rows=[]
    for key,need in plan.cost.items():
        have=carried_material(inv,key) if plan.group=='Homes' else inv.count(key)
        rows.append((key,ctx.registry.items[key].name,have,need))
    return rows


def ready(ctx,plan):
    if plan.group in ('Homes','Port'):
        return True
    if plan.key=='till':
        inv=ctx.entities.get(ctx.player_id,Inventory)
        return ctx.sim.resources.tool_power(inv,'till')>=1
    return all(have>=need for _,_,have,need in quote(ctx,plan))


def _tab(tab):
    return RouteState('build:'+tab,tab)


def open_catalogue(ctx,t):
    from .build_draw import draw_catalogue
    from .home_designer import house_designer
    sections=catalogue(ctx.registry)
    homes=sections['Homes']
    style=0
    nav=NavigationStack(_tab('All'))
    saved={}
    while True:
        route=nav.current
        placing=route.route_id=='build-site'
        tab=route.title
        rows=sections[tab]
        plan=rows[route.selected]
        if plan.group=='Homes':
            style=plan.index
        draw_catalogue(ctx,t,route,sections,homes[style],placing)
        key=t.read_key()
        if key in ('UI_REDRAW','RESIZE'):
            continue
        if key=='ESC':
            if not nav.back():
                return None
            continue
        if placing:
            compass=('UP','RIGHT','DOWN','LEFT')
            if key in compass:
                route.payload['direction']=compass.index(key)
                continue
            if key in ('\r','\n'):
                direction=tuple(DIRECTIONS)[route.payload.get('direction',0)]
            else:
                direction=key.removeprefix(PREFIX+'site:')
            if direction in DIRECTIONS and ready(ctx,plan):
                ctx.sim.execute(BuildCommand(ctx.player_id,plan.key,*DIRECTIONS[direction]))
                return ctx.sim.log[-1].message if ctx.sim.log else ''
            continue
        dest=''
        jump=None
        if key=='UI_ACTION:cabin_other':
            dest='Structures'
        elif key in ('UI_ACTION:cabin_prev','UI_ACTION:cabin_next'):
            dest='Homes'
            jump=(style+(1 if key.endswith('next') else -1))%len(homes)
        elif key.startswith(PREFIX+'tab:'):
            dest=key.split(':')[-1]
        elif key=='\t':
            tabs=list(sections)
            dest=tabs[(tabs.index(tab)+1)%len(tabs)]
        if dest in sections:
            saved[tab]=route
            if tab!='All':
                nav.back()
            target=nav.current if dest=='All' else nav.push(saved.get(dest,_tab(dest)))
            if jump is not None:
                target.selected=jump
                target.scroll=0
            continue
        cols,count=route.payload['columns'],route.payload['capacity']
        steps={'UP':-cols,'DOWN':cols,'LEFT':-1,'RIGHT':1,'HOME':-len(rows),'END':len(rows),
               'PGUP':-count,'PGDN':count,PREFIX+'prev':-count,PREFIX+'next':count}
        if key in steps or key.startswith(PREFIX+'pick:'):
            selected=route.selected+steps[key] if key in steps else int(key.split(':')[-1])
            route.selected=max(0,min(len(rows)-1,selected))
            route.scroll=0
            continue
        if key in (PREFIX+'detail_prev',PREFIX+'detail_next'):
            route.scroll=max(0,min(route.payload['detail_max'],route.scroll+(1 if key.endswith('next') else -1)))
            continue
        if key=='UI_ACTION:cabin_design':
            plan=homes[style]
        elif key=='UI_ACTION:port_design':
            if plan.group!='Port':
                plan=next(p for p in sections['Port'] if p.key=='core:port_deck')
        elif key not in ('\r','\n',PREFIX+'place'):
            continue
        if plan.group in ('Homes','Port'):
            port=plan.group=='Port'
            module=next((kind for kind,(_,piece,_) in ports.MODULES.items() if piece==plan.key),'deck')
            nav.push(RouteState('home_design',plan.title))
            try:
                result=house_designer(ctx,t,ports.STYLE if port else plan.key,initial_module=module)
            finally:
                nav.back()
            if result:
                return result
        elif ready(ctx,plan):
            if plan.key=='till':
                ctx.sim.execute(TillCommand(ctx.player_id))
                return ctx.sim.log[-1].message if ctx.sim.log else ''
            nav.push(RouteState('build-site',tab,route.selected,route.scroll))

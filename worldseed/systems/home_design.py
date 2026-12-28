"""A cabin's paid segments project to one continuous interior and one door."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

from .interior_state import InteriorFurniture, InteriorPlan, InteriorRect, InteriorRoom
from .homestead_blueprints import catalog, door_uid, doorway

LAYOUT = 'core:modular_home'
ROOM = 6000
SIDES = ((0,-1),(1,0),(0,1),(-1,0))
# The hall is implicit. Extras include the material cost of the supplied fixture.
MODULES = {
    'living': ('Living room', '', {}),
    'storage': ('Storeroom', 'core:house_chest_piece', {'core:wood':4,'core:plant_cordage':1}),
    'workshop': ('Workshop', 'core:joiners_workbench_piece', {'core:wood':3}),
    'bedroom': ('Bedroom', 'core:single_bed_piece', {'core:wood':4,'core:reed_bundle':2,'core:plant_cordage':2}),
}


def rotated(x,y,turns):
    for _ in range(turns % 4):
        x,y = -y,x
    return x,y


def room_sites(site):
    """Yield the entrance cabin first, then each attached 3x3 footprint."""
    base = {k:v for k,v in site.items() if k not in ('rooms','extension')}
    yield 'hall', base
    for x,y,kind in site.get('rooms', ()):
        dx,dy = rotated(x,y,site['orientation'])
        yield kind, dict(base,x=site['x']+3*dx,y=site['y']+3*dy)


def outline(rooms):
    cells = {(x,y) for x,y,_ in rooms} | {(0,0)}
    return {(x+dx,y+dy) for x,y in cells for dx,dy in SIDES} - cells - {(0,1)}


def check_rooms(rooms, modules=MODULES):
    if not isinstance(rooms,(tuple,list)):
        return 'Invalid house plan.'
    cells = {(0,0)}
    for row in rooms:
        if not isinstance(row,(tuple,list)) or len(row)!=3:
            return 'Invalid room.'
        x,y,kind = row
        if type(x) is not int or type(y) is not int or not isinstance(kind,str) or kind not in modules:
            return 'Unknown room type or location.'
        if (x,y) in cells:
            return 'Two rooms cannot share the same foundation.'
        if (x,y)==(0,1):
            return 'Keep the entrance clear.'
        cells.add((x,y))
    pending = [(0,0)]
    cells.remove((0,0))
    while pending:
        x,y = pending.pop()
        for dx,dy in SIDES:
            p = x+dx,y+dy
            if p in cells:
                cells.remove(p)
                pending.append(p)
    return 'Every room needs a shared wall leading back to the hall.' if cells else ''


def materials(site):
    base = catalog()[0][site['home_id']]['materials']
    cost = Counter() if site.get('annex') else Counter(base)
    for x,y,kind in site.get('rooms', ()):
        cost.update(base)
        cost.update(MODULES[kind][2])
    return dict(cost)


def project(site):
    """An annex uses a separate refundable depot until the final stage."""
    return site.get('extension') or site


def module_plan(site, old=None, previous=()):
    # Local coordinates follow the exterior, including rotation. Missing
    # modules have sealed edges and are never valid floor positions.
    from .interiors import furniture_size
    parts = list(room_sites(site))
    left = min(r['x'] for _,r in parts)
    top = min(r['y'] for _,r in parts)
    positions = {(r['x']-left)//3 for _,r in parts}
    width = (max(positions)+1)*ROOM
    height = ((max(r['y'] for _,r in parts)-top)//3+1)*ROOM
    cells = {((r['x']-left)//3,(r['y']-top)//3) for _,r in parts}
    inside, outside = doorway(site)
    plan = InteriorPlan('interior:'+site['uid'],site['uid'],door_uid(site),*inside,
                        width,height,'Homestead','residence','player',
                        version=4,layout_id=LAYOUT,furnishing_version=2)
    plan.entry_x = (inside[0]-left)*2000 + 1000 + (outside[0]-inside[0])*400
    plan.entry_y = (inside[1]-top)*2000 + 1000 + (outside[1]-inside[1])*400
    if old:
        # Expansion changes the origin if a wing is added north or west.
        # Keep identities, ownership, contents and all existing placements.
        dx,dy = plan.entry_x-old.entry_x,plan.entry_y-old.entry_y
        plan.furniture = [replace(f,x=f.x+dx,y=f.y+dy) for f in old.furniture]
        plan.piles = [replace(f,x=f.x+dx,y=f.y+dy) for f in old.piles]
        old_cols,new_cols = old.width//500,plan.width//500
        def shifted(index):
            j,i = divmod(index,old_cols)
            return (j+dy//500)*new_cols+i+dx//500
        plan.explored_cells = [shifted(k) for k in old.explored_cells]
        plan.explored_detail = {str(shifted(int(k))):v for k,v in old.explored_detail.items()}
        plan.observed_objects = [replace(o,x=o.x+dx,y=o.y+dy) for o in old.observed_objects]
        plan.observed_walls = []  # previous partitions may now be passages
    for number,(kind,part) in enumerate(parts):
        cx,cy = (part['x']-left)//3,(part['y']-top)//3
        x,y = cx*ROOM,cy*ROOM
        uid = f"{site['uid']}:room:{part['x']}:{part['y']}"
        name,piece,_ = MODULES.get(kind,('Great hall','',{}))
        plan.rooms.append(InteriorRoom(uid,name,InteriorRect(x,y,ROOM,ROOM)))
        if piece and (not old or number>len(previous)):
            w,h = furniture_size(piece)
            plan.furniture.append(InteriorFurniture(uid+':fit',piece,x+1500-w//2,y+1500-h//2,w,h,'player'))
        for dx,dy in SIDES:
            shared = (cx+dx,cy+dy) in cells
            if shared and (dx<0 or dy<0):
                continue
            # One partition per seam, with a 1.5 m passage at its centre.
            strips = ((0,2250),(3750,2250)) if shared else ((0,ROOM),)
            for offset,length in strips:
                border = ROOM-(90 if shared else 180) if dx+dy>0 else 0
                wall = (InteriorRect(x+border,y+offset,180,length) if dx else
                        InteriorRect(x+offset,y+border,length,180))
                plan.walls.append(wall)
    return plan


def prepare_plan(sim,site):
    from .furniture_storage import materialize_storage
    plan = module_plan(site)
    sim.state.interiors[plan.uid] = plan
    materialize_storage(sim.state,plan,sim.registry)
    return plan


def validate_homes(sites):
    if not isinstance(sites,dict):
        return ['invalid homestead table']
    issues = []
    for uid,site in sites.items():
        if not isinstance(site,dict):
            issues.append(f'invalid homestead record: {uid}')
            continue
        if 'rooms' not in site and 'extension' not in site:
            continue
        extension = site.get('extension',{})
        if (site.get('uid')!=uid or site.get('home_id')!='log_cabin'
                or not isinstance(site.get('style_id'),str) or site.get('annex')
                or site.get('style_id') not in catalog()[1]
                or site.get('owner_uid')!='player' or site.get('z')!=0
                or any(type(site.get(k)) is not int for k in ('x','y','orientation','stage'))
                or site['orientation'] not in range(4) or site['stage'] not in range(5)
                or check_rooms(site.get('rooms')) or not isinstance(extension,dict)
                or ('extension' in site and (site['stage']!=4 or extension.get('annex') is not True
                    or any(site.get(k)!=extension.get(k) for k in ('x','y','z','style_id','uid','home_id','orientation'))
                    or type(extension.get('stage')) is not int or extension.get('stage') not in range(4) or not extension.get('rooms')
                    or not isinstance(extension['rooms'],list)
                    or check_rooms([*site['rooms'],*extension['rooms']])))):
            issues.append(f'invalid modular home: {uid}')
            continue
        for depot in (site,extension):
            if not depot:
                continue
            stored = depot.get('stored')
            from .homestead_blueprints import THATCH_MATERIALS
            needed=materials(depot)
            if (not isinstance(stored,dict) or any(type(n) is not int or n<0 for n in stored.values())
                    or any(key not in needed and key not in THATCH_MATERIALS for key in stored)
                    or any(stored.get(key,0)>n for key,n in needed.items())
                    or sum(stored.get(key,0) for key in THATCH_MATERIALS)>needed.get('core:reed_bundle',0)):
                issues.append(f'invalid home depot: {uid}')
    return issues

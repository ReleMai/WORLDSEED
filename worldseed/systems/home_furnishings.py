"""Paid furnishings on the existing interior plan and real storage bindings."""
from __future__ import annotations

from worldseed.entities.components import Inventory
from .artifacts import available_inventory_quantity
from .crafting_quality import retire_consumed_artifacts
from .furniture_storage import materialize_storage
from .home_design import ROOM
from .interior_state import ACTOR_RADIUS, InteriorFurniture, InteriorRect
from .interiors import exit_reachable, furniture_size, placement_clear, room_at
from .smith_shop import COSTS as SMITH_FITTINGS
from .workshops import STATION_PIECE_ALIASES

# Name the existing settlement pieces. All workshops take their actual
# structure costs so building indoors cannot bypass the outdoor recipe.
DOMESTIC = {
    'single_bed': (4,2,2), 'double_bed': (6,3,3), 'chair': (2,0,0),
    'stool': (1,0,0), 'small_table': (3,0,0), 'house_chest': (4,0,1),
    'wardrobe': (6,0,2), 'wall_shelf': (2,0,1), 'writing_desk': (4,0,1),
    'woven_rug': (0,4,2), 'lamp_stand': (1,0,1), 'brazier': (1,0,1),
}
WORKSHOPS = ('joiners_workbench','hooded_forge','house_hearth','vertical_loom',
             'brick_cookstove','millstone','butcher_table','masonry_bench',
             'herbalist_table','brewery_vat','smoke_rack','pottery_wheel','tanning_rack')


def catalog(registry):
    costs = {}
    for name,counts in DOMESTIC.items():
        key='core:'+name+'_piece'
        if key in registry.settlement_pieces:
            cost = {k:n for k,n in zip(('core:wood','core:reed_bundle','core:plant_cordage'),counts) if n}
            if name in ('lamp_stand','brazier'):
                cost['core:coal']=1
                cost['core:stone']=2
            costs[key]=cost
    for name in WORKSHOPS:
        key='core:'+name+'_piece'
        station=registry.structures.get(STATION_PIECE_ALIASES.get(key))
        if station and station.cost and key in registry.settlement_pieces:
            costs[key]=dict(station.cost)
    for key, materials in SMITH_FITTINGS.items():
        if key in registry.settlement_pieces:
            costs[key] = dict(materials)
    return costs


def fits_room(plan,rect):
    """Allow future wings. Reserve a walkable cross through each room."""
    room=room_at(plan,rect.x,rect.y)
    if not room:
        return False
    x,y=rect.x-room.rect.x,rect.y-room.rect.y
    for start,length in ((x,rect.w),(y,rect.h)):
        if start<300 or start+length>ROOM-300:
            return False
        if start<ROOM//2+300 and start+length>ROOM//2-300:
            return False
    return True


def candidate(piece_id,cx,cy,turns=0):
    w,h=furniture_size(piece_id)
    if turns%2:
        w,h=h,w
    return InteriorFurniture('',piece_id,cx-w//2,cy-h//2,w,h,'player',
                             solid=piece_id!='core:woven_rug_piece')


def lane_access(plan,x,y):
    """Test this room only. The protected middle lanes connect all modules."""
    from dataclasses import replace
    from .interiors import interior_path,position_clear
    if not position_clear(plan,x,y):
        return False
    r=room_at(plan,x,y).rect
    px,py=x-r.x,y-r.y
    if min(abs(px-ROOM//2),abs(py-ROOM//2))<=100:
        return True
    # An actor straddling a shared opening can step inward before routing.
    px=max(200,min(ROOM-200,px))
    py=max(200,min(ROOM-200,py))
    local=replace(plan,layout_id='',width=ROOM,height=ROOM,rooms=[],
        furniture=[replace(f,x=f.x-r.x,y=f.y-r.y) for f in plan.furniture if r.overlaps(f.rect)],
        walls=[replace(w,x=w.x-r.x,y=w.y-r.y) for w in plan.walls if r.overlaps(w)])
    return interior_path(local,(px,py),(ROOM//2,ROOM//2)) is not None


def check_layout(sim, plan, fixture, *, ignore=''):
    if not placement_clear(plan,fixture.rect,ignore):
        return 'Keep the passage, walls, entrance and other furnishings clear.'
    if any(fixture.rect.overlaps(InteriorRect(p.x-180,p.y-180,360,360)) for p in plan.piles):
        return 'Pick up the items under this placement first.'
    actors=[a for _,a in sim.interiors.actors_in_space(plan.uid)]
    if any(fixture.rect.overlaps(InteriorRect(a.x-ACTOR_RADIUS,a.y-ACTOR_RADIUS,
                                              ACTOR_RADIUS*2,ACTOR_RADIUS*2)) for a in actors):
        return 'An occupant is standing there.'
    return ''


def install(sim,cmd):
    from dataclasses import replace
    plan=sim.interiors.current_plan()
    if (not plan or plan.uid!=cmd.space_id or plan.owner_uid!='player'
            or not sim.homestead.completed(plan.building_id)):
        return False,'Enter your own completed house first.'
    cost=catalog(sim.registry).get(cmd.piece_id)
    if not cost or type(cmd.x) is not int or type(cmd.y) is not int or type(cmd.turns) is not int or cmd.turns not in (0,1):
        return False,'Choose a valid furnishing and position.'
    fixture=candidate(cmd.piece_id,cmd.x,cmd.y,cmd.turns)
    problem=check_layout(sim,plan,fixture)
    if problem:
        return False,problem
    inv=sim.entities.get(sim.player_id,Inventory)
    if any(available_inventory_quantity(sim.state,inv,i)<n for i,n in cost.items()):
        return False,'Bring the listed materials in your pack.'
    # Test a temporary view, leaving the authoritative floor intact on failure.
    trial=replace(plan,furniture=plan.furniture+[fixture])
    if plan.layout_id=='core:modular_home' and not lane_access(trial,plan.entry_x,plan.entry_y):
        return False,'Leave a route between the entrance and the middle of the hall.'
    for _,actor in sim.interiors.actors_in_space(plan.uid):
        if not exit_reachable(trial,actor.x,actor.y):
            return False,'That position would trap someone inside.'
    if plan.layout_id!='core:modular_home':
        for room in plan.rooms:
            rect=room.rect
            if not exit_reachable(trial,rect.x+rect.w//2,rect.y+rect.h-400):
                return False,'Keep each room connected to the exit.'
    inv.consume(cost)
    retire_consumed_artifacts(sim.state,sim.registry,cost,minute=sim.clock.minute,reason='Installed furniture')
    fixture.uid=sim.state.uid('home-furniture')
    plan.furniture.append(fixture)
    materialize_storage(sim.state,plan,sim.registry)
    sim.interiors._bind_storage(plan)
    sim.interiors.remember_player_sight(force=True)
    return True,'Installed '+sim.registry.settlement_pieces[cmd.piece_id].name+'. Right-click it nearby to use it.'

"""Purpose-built workplaces, from the physical shell and its existing fixtures."""
from functools import lru_cache
import json

from worldseed.config import DATA_DIR
from .interior_state import InteriorFurniture
from .interior_access import approaches_clear
from .room_groups import grouped_target, seat_group


def placement_scores(rows):
    """Lower costs favor the intended work area, wall and clear door aprons."""
    return [abs(x-u) + abs(y-v) + wall + 2*max(0, 1800-door)
            for x, y, u, v, wall, door in rows]


@lru_cache(maxsize=1)
def programs():
    return json.loads((DATA_DIR/"trade_interiors.json").read_text(encoding="utf8"))


def ground_profile(profile, function):
    row = programs().get(function)
    if not row or "geometry" not in row:
        return profile
    return dict(profile, geometry=row["geometry"], hall=row["hall"],
                rooms=row["rooms"], split=row.get("split", 0))


def upper_profile(profile, function):
    if function == "inn":
        return dict(profile, geometry="central_hall", hall="Guest landing",
                    rooms=["Guest bedroom", "Guest bedroom", "Guest bedroom", "Guest bedroom"])
    if function == "barracks":
        return dict(profile, geometry="central_hall", hall="Dormitory landing",
                    rooms=["Guard dormitory", "Guard dormitory", "Guard dormitory", "Officer room"])
    return profile


def doorway(plan, room):
    """Find a real, two-sided gap between opposed jambs. Never span a wall."""
    r = room.rect
    fallback = None
    for vertical, axis, lo, hi in (
            (True, r.x, r.y, r.y+r.h), (True, r.x+r.w, r.y, r.y+r.h),
            (False, r.y, r.x, r.x+r.w), (False, r.y+r.h, r.x, r.x+r.w)):
        spans = []
        for wall in plan.walls:
            x,y,w,h = (wall.x,wall.y,wall.w,wall.h) if vertical else (wall.y,wall.x,wall.h,wall.w)
            if x <= axis < x+w and y < hi and y+h > lo:
                spans.append((max(lo,y), min(y+h,hi)))
        end = None
        for a, b in sorted(spans):
            if end is not None and 1150 <= a-end <= 1900:
                aperture = ((axis-235,end,axis+235,a) if vertical else
                            (end,axis-235,a,axis+235))
                # A side alcove can share a bedroom wall. The lock belongs
                # on the hall entrance, never on the private alcove.
                mid = (end+a)//2
                if any(other.uid.endswith((":hall",":gallery")) and other is not room and
                       any(other.rect.contains(axis+d,mid) if vertical else other.rect.contains(mid,axis+d)
                           for d in (-300,300)) for other in plan.rooms):
                    return aperture
                fallback = aperture
            end = max(b,end or b)
    return fallback


def _points(r, w, h):
    """Half-metre grid with a minimum half-metre wall setback."""
    left, right = r.x+500, r.x+r.w-w-500
    top, bottom = r.y+500, r.y+r.h-h-500
    if left > right or top > bottom:
        return
    # Keep a few interior rows for table settings with chairs on both sides.
    for x in range(left,right+1,500):
        for y in range(top,bottom+1,500):
            if min(x-left,y-top,right-x,bottom-y) <= 2500:
                yield (x,y)


def _best(plan, room, fixture, target, protected, occupied):
    from .interior_furnishing import _fits
    r = room.rect
    w,h = fixture.w,fixture.h
    aperture = doorway(plan, room)
    a,b = ((aperture[0]+aperture[2])//2,(aperture[1]+aperture[3])//2) if aperture else (plan.entry_x, plan.entry_y)
    candidates = []
    lamp = fixture.piece_id=="core:lamp_stand_piece"
    desk = fixture.piece_id in ("core:market_stall_piece","core:tavern_counter_piece","core:frontier_mayoral_manor")
    lamps = [(f.x,f.y) for f in plan.furniture if f.piece_id==fixture.piece_id] if lamp else []
    for x,y in (target,*_points(r,w,h)):
        if not (r.x+400<=x<=r.x+r.w-w-400 and r.y+400<=y<=r.y+r.h-h-400):
            continue
        if any((x-u)**2+(y-v)**2<3200**2 for u,v in lamps):
            continue
        if lamp and min(x-r.x,y-r.y,r.x+r.w-x-w,r.y+r.h-y-h)>950:
            continue
        if desk and y<r.y+1400:
            continue  # Leave a clear bay for the merchant behind the counter.
        wall = 0 if lamp or desk or "table" in fixture.piece_id else min(x-r.x, y-r.y, r.x+r.w-x-w, r.y+r.h-y-h)
        candidates.append((x,y,*target,wall,abs(x+w//2-a)+abs(y+h//2-b)))
    if not candidates:
        return False
    cost = placement_scores(candidates)
    for i in sorted(range(len(candidates)), key=cost.__getitem__):
        fixture.x,fixture.y = candidates[i][:2]
        if not _fits(plan,fixture,protected,occupied):
            continue
        plan.furniture.append(fixture)
        if approaches_clear(plan):
            return True
        plan.furniture.pop()
    return False


def _room(plan, label):
    if label == "hall":
        return plan.rooms[0]
    return next((r for r in plan.rooms if r.name==label),None)


def _target(room, number, w, h):
    r = room.rect
    anchors = ((0,0),(1,0),(0,1),(1,1),(.5,0),(.5,1),(0,.5),(1,.5))
    u,v = anchors[number%len(anchors)]
    return r.x+500+round(u*(r.w-w-1000)), r.y+500+round(v*(r.h-h-1000))


def place_source(plan, piece_id, uid, owner, source, w, h, solid, protected):
    """Give the production line and customer service priority over infill."""
    row = programs().get(plan.function)
    if not row or plan.floor_index:
        return None
    key = piece_id.removeprefix("core:").removesuffix("_piece")
    room = _room(plan,row.get("sources",{}).get(key))
    if not room:
        return None
    if key in ("market_stall","tavern_counter"):
        w,h = 3200,1300
    elif key == "frontier_mayoral_manor":
        w,h = 2900,1250
    fixture = InteriorFurniture(uid,piece_id,0,0,w,h,owner,source,solid)
    count = sum(f.piece_id == piece_id for f in plan.furniture)
    target = grouped_target(plan,room,key,count,w,h) or _target(room,count,w,h)
    if _best(plan, room, fixture, target, protected, ()):
        return plan.furniture.pop()
    return None


def fit_guard_bunks(structure,floors):
    """Use existing barracks capacity. Never grant housing for spare furniture."""
    from .settlement_planner import lodging_capacity
    from .interior_furnishing import furniture_dimensions, is_bed_piece, _protected_routes
    def places(piece):
        return 2 if piece in {"core:bunk_bed_piece","core:double_bed_piece"} else int(is_bed_piece(piece))
    free = lodging_capacity(structure,())-sum(places(f.piece_id) for p in floors for f in p.furniture)
    w,h = furniture_dimensions("core:bunk_bed_piece")
    for plan in reversed(floors):
        if free<2 or plan.furnishing_version:
            continue
        protected = _protected_routes(plan)
        dorms = [r for r in plan.rooms if r.name in {"Guard dormitory","Officer room"}]
        for i in range(2):
            for room in dorms:
                if free<2:
                    return
                if i and room.name=="Officer room":
                    continue
                uid = "barracks-bunk:"+room.uid+":"+str(i)
                bunk = InteriorFurniture(uid,"core:bunk_bed_piece",0,0,w,h,plan.owner_uid,structure.uid,True)
                if _best(plan,room,bunk,_target(room,i,w,h),protected,()):
                    free -= 2


def fit_workplace(plan, registry, occupants, protected, budget):
    """Round-robin the trade-specific schedule over the prepared rooms."""
    from .interior_furnishing import furniture_dimensions, furniture_base_piece
    row = programs()[plan.function]
    existing = {item.uid for item in plan.furniture}
    prefix = plan.uid+":furnishing:"
    added = 0
    rooms = []
    for room in plan.rooms:
        if room.uid.endswith(":gallery"):
            continue
        key = "hall" if room.uid.endswith(":hall") else room.name
        # Preserve saved walls, room identities, furniture and inventories.
        # Give unedited legacy workshops their missing specialist fixtures in
        # the corresponding space without treating a revisit as a new build.
        if plan.furnishing_version==2 and not plan.floor_index:
            key = row.get("legacy_rooms",{}).get(key,key)
        if plan.function=="prison" and key=="Supply store":
            key="Evidence room"
        if plan.floor_index and plan.function=="inn":
            slots = (["lamp_stand","lamp_stand"] if key=="hall" else
                     ["bedside_runner"] if ":wing:" in room.uid else
                     ["lamp_stand","washbasin","house_chest","small_table","chair","bedside_runner"])
        elif plan.floor_index:
            slots = (["lamp_stand","bench"] if key=="hall" else
                     ["lamp_stand","washbasin","house_chest","chair","bedside_runner"])
        elif ":wing:" in room.uid:
            slots = row.get("wing", ["pantry_crate","lamp_stand"])
        else:
            slots = row["fixtures"].get(key,["lamp_stand"])
        if getattr(plan,"furnishing_version",0) == 2 and plan.function in ("market","prison"):
            slots = [s for s in slots if s.endswith((":market_stock",":cashbox",":evidence"))]
        if plan.furnishing_version == 2 and not plan.floor_index and row.get("once_per_floor"):
            slots = [s for s in slots if s in row["once_per_floor"]]
        rooms.append((room, slots))
    for i in range(max((len(s) for _,s in rooms),default=0)):
        for room, slots in rooms:
            if i>=len(slots) or added>=budget:
                continue
            name,_,tag = slots[i].partition(":")
            piece = "core:"+name+"_piece"
            uid = prefix+(tag or room.uid+":"+str(i)+":"+name)
            if uid in existing or (registry and piece not in registry.settlement_pieces):
                continue
            # Retain existing source beds and fixtures. Extras are furniture,
            # never additional aggregate worker or housing capacity.
            r = room.rect
            # An existing forge may occupy a side workshop outside the hall.
            shared = name in row.get("once_per_floor", ())
            already = [f for f in plan.furniture if furniture_base_piece(f.piece_id)==piece
                       and (shared or r.contains(f.x+f.w//2, f.y+f.h//2))]
            if not tag and len(already)>=slots[:i+1].count(name):
                continue
            w,h = furniture_dimensions(piece)
            if name in {"small_table","feast_table"} and len(already)%2:
                w,h=h,w
            flat = name in {"bedside_runner","hall_carpet","hearth_rug"}
            if name == "lamp_stand":
                from .illumination import lamp_style
                flat = lamp_style(plan.function,plan.floor_index) in ("sconce","torch_post","chandelier")
            fixture = InteriorFurniture(uid,piece,0,0,w,h,plan.owner_uid,"",not flat)
            target = _target(room,i,w,h)
            if name in {"market_stall","tavern_counter"}:
                fixture.w,fixture.h = 3200,1300
            if name=="chair" or (name=="bench" and plan.function in {"inn","shrine"}):
                if seat_group(plan,room,fixture,protected,occupants):
                    added += 1
                continue
            target = grouped_target(plan,room,name,len(already),fixture.w,fixture.h) or target
            if _best(plan,room,fixture,target,protected,occupants):
                added += 1
    return added


def orientation(plan, f):
    """Facing order is south, west, north, east. Seats face a real table."""
    from .interior_furnishing import furniture_base_piece
    name = furniture_base_piece(f.piece_id)
    x,y = f.x+f.w//2,f.y+f.h//2
    def contains(r,x,y):
        return r.x<=x<r.x+r.w and r.y<=y<r.y+r.h
    room = next((r.rect for r in plan.rooms if contains(r.rect,x,y)),None)
    if not room:
        return 0
    dx, dy = room.x+room.w//2-x, room.y+room.h//2-y
    if name in {"core:chair_piece","core:bench_piece","core:stool_piece"}:
        if plan.function == "shrine" and room == plan.rooms[0].rect:
            return 2
        options = []
        for t in plan.furniture:
            u,v = t.x+t.w//2,t.y+t.h//2
            if ("table" in t.piece_id or "desk" in t.piece_id) and contains(room,u,v):
                options.append((abs(x-u)+abs(y-v),u-x,v-y))
        if options:
            _,dx,dy = min(options)
    elif name in {"core:votive_altar_piece","core:frontier_mayoral_manor","core:tavern_counter_piece"}:
        return 0
    elif "table" in name or "desk" in name or "stall" in name or "loom" in name:
        return (0 if dy>=0 else 2) if f.w>=f.h else (3 if dx>=0 else 1)
    elif "bunk_bed" in name:
        return 0
    elif abs(dy)*room.w >= abs(dx)*room.h:
        return 0 if dy>=0 else 2
    return (1 if dx<0 else 3) if abs(dx)>abs(dy) else (2 if dy<0 else 0)

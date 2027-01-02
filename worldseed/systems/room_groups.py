"""Functional groups projected into prepared rooms. Only additions move here."""
from .interior_access import approaches_clear
from .interior_state import InteriorRect


def exterior_aprons(plan, shell):
    """Reserve every outside sill, including side doors on cut corners."""
    if plan.version != 5 or plan.floor_index or not getattr(shell, "door_uids", ()):
        return ()
    from .ground_floor import outward
    left, top, right, bottom = shell.bounds
    aprons = []
    for cell in shell.entrances:
        dx, dy = outward(shell, cell)
        x, y = cell
        cx = (2*(x-left)+1+dx)*plan.width//(2*(right-left+1)) - 1000*dx
        cy = (2*(y-top)+1+dy)*plan.height//(2*(bottom-top+1)) - 1000*dy
        aprons.append(InteriorRect(cx-1200, cy-1200, 2400, 2400))
    return tuple(aprons)


def grouped_target(plan, room, name, count, w, h):
    r = room.rect
    cx, cy = r.x+r.w//2, r.y+r.h//2
    if name == "lamp_stand":
        if plan.function == "prison" and room.name in ("Guard bedroom","Evidence room"):
            return (r.x+r.w-1150 if room.name=="Guard bedroom" else r.x+500),r.y+r.h-1200
        # Light the long walls at opposite quarters, never the centre aisle.
        u,v = ((24,0),(76,100),(76,0),(24,100))[count%4]
        if r.h>r.w:
            u,v=v,u
        return (r.x+500+u*(r.w-w-1000)//100, r.y+500+v*(r.h-h-1000)//100)
    if name in ("pottery_wheel", "hospital_bed", "brewery_vat"):
        # Repeat a bank of work places along the long side of the room.
        offset = (20,80,50)[count%3]
        return (r.x+(r.w-w)*offset//100, r.y+650)
    if name == "frontier_mayoral_manor":
        return cx-w//2, r.y+2750
    if name == "votive_altar":
        return cx-w//2, r.y+700
    if name == "bakery_oven":
        return cx-w//2+(0,-1,1)[count%3]*(w+600), r.y+600
    if name in ("market_stall", "tavern_counter"):
        return cx-w//2, r.y+1600
    if name in ("feast_table","dice_table","large_table","small_table"):
        if plan.function == "inn" and room.uid.endswith(":hall"):
            u,v = {"feast_table": (24,30), "dice_table": (77,30),
                   "large_table": (65,73), "small_table": (26,73)}[name]
            return r.x+r.w*u//100-w//2, r.y+r.h*v//100-h//2
        return cx-w//2, r.y+1300
    return None


def _chairs(plan, room, seat):
    from .interior_furnishing import furniture_base_piece
    tables = [f for f in plan.furniture
              if ("table" in furniture_base_piece(f.piece_id) or "desk" in f.piece_id)
              and room.rect.contains(f.x+f.w//2, f.y+f.h//2)]
    if not tables:
        return
    # Fill the least served table first, keeping each pair on its long sides.
    def service(table):
        return sum("chair" in f.piece_id and
                   abs(f.x+f.w//2-table.x-table.w//2) <= table.w//2+1200 and
                   abs(f.y+f.h//2-table.y-table.h//2) <= table.h//2+1200
                   for f in plan.furniture)
    for t in sorted(tables, key=lambda f: (f.w<1450 and plan.function=="inn" and not plan.floor_index,service(f))):
        x, y = t.x+(t.w-seat.w)//2, t.y+(t.h-seat.h)//2
        # A real patron occupies a 600 mm wide seated approach in this gap.
        ends = ((t.x+t.w+670,y),(t.x-seat.w-670,y))
        sides = ((x,t.y+t.h+670),(x,t.y-seat.h-670))
        yield from (sides+ends if t.w >= t.h else ends+sides)


def seat_group(plan, room, seat, protected, occupants):
    """Try exact anchors only. A stray chair at a wall isn't a dining place."""
    from .interior_furnishing import _fits
    r = room.rect
    if plan.function == "shrine" and room.uid.endswith(":hall"):
        cx = r.x+r.w//2
        candidates = ((cx+offset,r.y+3100+row*1850)
                      for row in range(4) for offset in (-1150-seat.w,1150))
    else:
        candidates = _chairs(plan,room,seat)
    for x,y in candidates:
        if not (r.x+400 <= x <= r.x+r.w-seat.w-400 and r.y+400 <= y <= r.y+r.h-seat.h-400):
            continue
        seat.x,seat.y = x,y
        if _fits(plan,seat,protected,occupants):
            plan.furniture.append(seat)
            if approaches_clear(plan):
                return True
            plan.furniture.pop()
    return False

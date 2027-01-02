"""Offer indexes point back to a live quote. Only a confirmed command can spend money."""
from .town_windows import label
from .field_style import CREAM, GOLD, RULE


def lodging(sim, npc, route):
    from worldseed.systems import taverns
    ground = sim.interiors.current_plan()
    if not ground or ground.building_id != npc.workplace_id:
        return None
    beds = {o.room:o for o in taverns.offers(sim,npc) if o.subject == "inn_room"}
    occupied = {r["room"]:uid for uid,r in taverns.occupants(sim.state,npc.workplace_id,sim.clock.minute)}
    terms = route.payload["terms"]
    shapes = []
    for i in range(1,ground.floor_count):
        floor = sim.state.interiors.get(ground.uid+":floor:"+str(i))
        if not floor:
            continue
        for room in floor.rooms:
            r = room.rect
            bed = beds.get(room.uid)
            occupant = occupied.get(room.uid)
            choices = tuple(j for j,(_,cmd) in enumerate(terms) if bed and cmd.item_id == bed.key)
            status = ("Yours" if occupant == "player" else "Occupied" if occupant else
                      f"{bed.copper}c / night" if bed else "Closed")
            name = room.name.replace("Guest bedroom","Room")
            shapes.append(((r.x,r.y+(i-1)*(floor.height+1100),r.w,r.h), choices,
                           f"{i+1}F  {name}", status, occupant == "player"))
    return ("Rooms upstairs", shapes, "Choose a room, then 1, 3 or 7 nights. Checkout at 10 AM.")


def land(sim, npc, route):
    town = sim.state.settlements.get(npc.settlement_id)
    plan = sim.settlement_physicalization.skeleton_for(npc.settlement_id)
    if not town or not plan:
        return None
    quotes = route.payload["deeds"]
    shapes = []
    for site in plan.structures:
        if not site.footprint or site.destroyed or not getattr(site, "enclosed", site.function == "residence"):
            continue
        prop = sim.state.properties.get(site.uid)
        owned = bool(prop and prop.owner_uid == "player")
        idx = tuple(j for j,d in enumerate(quotes) if d.parcel == site.uid)
        if not (idx or owned or any(f"{x},{y},0" in sim.discovered_tiles_set for x,y in site.footprint)):
            continue
        xs,ys = zip(*site.footprint)
        rect = (min(xs),min(ys),max(xs)-min(xs)+1,max(ys)-min(ys)+1)
        title = ("Your home" if site.function == "residence" else "Yours") if owned else site.function.title()
        info = ""
        if prop and (owned or idx):
            info = (f"{prop.condition}% sound · {len(prop.occupants)}/{prop.capacity} residents"
                    f" · {prop.rent}c rent")
            if owned:
                info += f" · {prop.rent_balance}c owed · value {prop.value}c"
        shapes.append((rect,idx,title,info,owned))
    return (town.name,shapes,"Gold properties have offers. Green marks your property.")


def draw(term, area, data, selected):
    title, shapes, guide = data["plan_map"]
    pg, canvas = term.pg, term.screen
    label(term,title,pg.Rect(area.x,area.y,area.w,26),GOLD,size=18,display=True)
    if not shapes:
        term._panel_text(data["opening"], (area.x,area.y+40,area.w,area.h-40),color=CREAM)
        return
    pane = pg.Rect(area.x,area.y+31,area.w,max(48,area.h-117))
    pg.draw.rect(canvas,(15,35,32),pane)
    pg.draw.rect(canvas,RULE,pane,1)
    x0,y0 = (min(row[0][i] for row in shapes) for i in (0,1))
    w,h = (max(row[0][i]+row[0][i+2] for row in shapes)-start for i,start in enumerate((x0,y0)))
    indexes = data.get("plot_indexes",())
    active_index = indexes[selected] if selected < len(indexes) else selected
    focus = next((r for r,ids,_,_,_ in shapes if active_index in ids),None)
    if focus and data["topic"]=="deeds":
        # A remote farm should not shrink the entire settlement.
        mx, my = focus[0]+focus[2]/2, focus[1]+focus[3]/2
        w, h = min(w,91), min(h,60)
        x0, y0 = mx-w/2, my-h/2
    scale = min((pane.w-16)/max(1,w),(pane.h-16)/max(1,h))
    desc = guide
    def priority(row):
        return 3 if active_index in row[1] else 2 if row[-1] else int(bool(row[1]))

    for (x,y,dx,dy),indices,name,note,mine in sorted(shapes,key=priority):
        box = pg.Rect(pane.centerx+(x-x0-w/2)*scale,pane.centery+(y-y0-h/2)*scale,
                      max(5,dx*scale-2),max(5,dy*scale-2))
        if not pane.contains(box):
            continue
        active = active_index in indices
        color = (53,128,103) if mine else (151,101,38) if indices else (61,67,59)
        pg.draw.rect(canvas,color,box)
        pg.draw.rect(canvas,CREAM if active else GOLD if indices else RULE,box,3 if active else 1)
        if data["topic"]=="deeds" and box.w > 6 and box.h > 6:
            pg.draw.line(canvas,(112,75,48),box.midleft,box.midright,1)
            pg.draw.line(canvas,CREAM if active else GOLD,
                         (box.centerx,box.bottom-3),(box.centerx,box.bottom-1),3)
        if active and data["topic"]=="deeds" and box.w < 48:
            pg.draw.circle(canvas,CREAM,box.center,max(9,box.w+2),2)
            pg.draw.line(canvas,GOLD,box.midtop,(box.centerx,max(pane.top,box.y-16)),2)
        if box.w>47 and box.h>21:
            label(term,name,box.move(0,-8 if box.h>=40 else 0),CREAM,size=13,center=True)
            if box.h>=40 and note and data["topic"]=="tavern":
                label(term,note,box.move(0,9),GOLD,size=13,center=True)
        if indices:
            term._ui_target(box,"UI_ACTION:plot:"+str(indices[0]))
        if active or mine and not indices and desc == guide:
            desc = name+" · "+note
    if selected < len(data["offers"]):
        if data["topic"] == "tavern":
            desc += "  ·  Checkout at 10 AM. Select a room on the map and choose a stay."
        else:
            desc += "  ·  "+data["offers"][selected]
    term._panel_text(desc,(area.x, pane.bottom+5, area.w, 80),color=CREAM,max_lines=4)

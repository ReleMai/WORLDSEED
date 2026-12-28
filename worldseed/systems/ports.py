"""Shore-connected designs share the house grid and use ordinary built structures."""
from collections import Counter

from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from .home_design import check_rooms, rotated, SIDES
from .state import pos_key

STYLE = "core:port"
SHIP = "core:port_skiff"
MODULES = {
    "deck": ("Pier", "core:port_deck", {}),
    "crate": ("Cargo crate", "core:port_crate", {}),
    "net": ("Lift net", "core:port_net", {}),
    "rack": ("Drying rack", "core:port_rack", {}),
    "skiff": ("Sailing skiff", SHIP, {}),
}


def cost(registry, rooms):
    total = Counter(registry.structures["core:port_deck"].cost)
    for _, _, kind in rooms:
        total.update(registry.structures[MODULES[kind][1]].cost)
    return dict(total)


def layout_error(rooms):
    problem = check_rooms(rooms, MODULES)
    if problem:
        return problem.replace("room", "segment").replace("shared wall leading back to the hall", "connection to the pier")
    fixed = [row for row in rooms if row[2] != 'skiff']
    if check_rooms(fixed, MODULES):
        return "The pier must stay connected when a ship sails away."
    deck = {(0,0)} | {(x,y) for x,y,_ in fixed}
    for x,y,kind in rooms:
        if kind == "skiff" and not any((x+dx,y+dy) in deck for dx,dy in SIDES):
            return "Moor each ship beside a fixed pier."
    return ""


def preview(sim, x, y, turn, rooms):
    """Return parts even on collision for a truthful placement ghost."""
    problem = layout_error(rooms)
    if problem or turn not in range(4):
        return problem or "Invalid orientation.", {}
    origin = WorldPos(x,y,0)
    approach = origin.moved(*rotated(0,1,turn))
    parts = {origin:"core:port_deck"}
    for dx,dy,kind in rooms:
        parts[origin.moved(*rotated(dx,dy,turn))] = MODULES[kind][1]
    p = sim.player_pos
    if p.z or abs(p.x-x)+abs(p.y-y)>8:
        return "Stand within eight tiles of the pier entrance.", parts
    cells = {(q.x,q.y,0) for q in parts}
    for q in (*parts,approach):
        if not sim.is_discovered(q) or sim.world.prepared_tile_at(q) is None:
            return "Explore the water and landing first.", parts
    shore = sim.world.prepared_tile_at(approach).terrain
    landing = sim.building.structure_at(approach)
    if "water" in shore.tags:
        if not landing or not landing.structure_id.startswith("core:port_") or landing.structure_id == SHIP or landing.condition <= 0:
            return "Rotate the entry toward land or an existing pier.", parts
    elif not shore.passable or not sim.building.passable(approach,True) or not sim.homestead._prepared(approach) or sim.resources.blocks_movement(approach):
        return "Choose a clear approach from shore.", parts
    if sim.homestead._nearby_occupied(cells) & cells:
        return "Someone is in the way.", parts
    for q,sid in parts.items():
        if "water" not in sim.world.prepared_tile_at(q).terrain.tags:
            return "All pier and ship tiles must be on water.", parts
        key = pos_key(q.x,q.y,0)
        overlay = sim.settlement_physicalization
        projected = overlay.cell_at(q)
        if (sim.building.structure_at(q) or sim.building.container_at(q) or
                sim.homestead.at(q) or sim.homestead.project_at((q.x,q.y,0)) or
                key in sim.state.crops or key in sim.state.ground_piles or
                (projected and projected.occupied) or overlay.crossing_at(q) or overlay.board_at(q)):
            return "Keep crossings, structures and occupied water clear.", parts
    inv = sim.entities.get(sim.player_id, Inventory)
    for iid, amount in cost(sim.registry, rooms).items():
        if inv.count(iid)<amount:
            return f"Need {amount} {sim.registry.items[iid].name} ({inv.count(iid)} carried).", parts
    return "", parts


def construct(sim, cmd):
    rooms = cmd.rooms or ()
    error, parts = preview(sim, cmd.x, cmd.y, cmd.orientation, rooms)
    if error:
        return 0, error
    inv = sim.entities.get(sim.player_id, Inventory)
    built = []
    minutes = 0
    for q,sid in parts.items():
        ok, message = sim.building.place(sid,q,inv,port=True)
        if not ok:
            # No time advances between placements. Roll back this draft only.
            for key in built:
                existing = sim.state.structures.pop(key)
                sim.state.containers.pop(key,None)
                for iid,n in sim.registry.structures[existing.structure_id].cost.items():
                    inv.add(iid,n)
            return 0,message
        built.append(pos_key(q.x,q.y,0))
        minutes += sim.construction_minutes(sim.registry.structures[sid])
    return minutes, f"Built {len(parts)} port segments. Step aboard a skiff to sail, then step onto shore to moor."


def sail(sim, old, new):
    """Called only after movement is legal. A boat stays behind at dry land or a deck."""
    ship = sim.building.structure_at(old)
    if not ship or ship.structure_id != SHIP or ship.condition <= 0 or ship.owner != 'player':
        return False
    overlay = sim.settlement_physicalization
    if (sim.building.structure_at(new) or sim.building.container_at(new) or overlay.crossing_at(new)
            or overlay.shell_at(new) or sim.homestead.at(new)):
        return False
    del sim.state.structures[pos_key(old.x,old.y,old.z)]
    ship.x,ship.y = new.x,new.y
    sim.state.structures[pos_key(new.x,new.y,new.z)] = ship
    return True

"""Feathered path shoulders from admitted paving and actual thresholds only."""
from dataclasses import replace
from functools import lru_cache
from math import hypot

from .curtain_walls import NORTH, EAST, SOUTH, WEST, DIRECTIONS
from .surface_margins import FURROW, DIRT, GRAVEL, texture, approach

# Bits 4..7 fill the inside of a broad square or multi-lane street.
# Requiring both cardinal links keeps two diagonal trails disconnected.
# Bits 8..11 denote a change in paving, ordered like the cardinal links.
CORNERS = ((EAST|NORTH,1,-1,16), (EAST|SOUTH,1,1,32),
           (WEST|SOUTH,-1,1,64), (WEST|NORTH,-1,-1,128))
BRIDGE_DECK = 1 << 12


def soft_ground(piece):
    """The market apron is packed soil, while fitted floors keep their hard outline."""
    return piece.category == 'road' or (piece.category=='floor' and piece.material=='packed_earth')


def connectivity(cells, cell):
    x,y,z = cell
    mask = sum(bit for dx,dy,bit in DIRECTIONS if (x+dx,y+dy,z) in cells)
    if isinstance(cells,dict) and (paving:=cells.get(cell)):
        mask |= sum(bit<<8 for dx,dy,bit in DIRECTIONS
                    if (other:=cells.get((x+dx,y+dy,z))) and other!=paving)
    return mask | sum(bit for both,dx,dy,bit in CORNERS
                      if mask & both == both and (x+dx,y+dy,z) in cells)


def join_frontages(roads, shells):
    """Join admitted paving to a painted front even when the leaf is out of sight.

    A None neighbor affects only the edge mask. Never create a road sprite,
    inspect a door state or infer secondary exits from the building plan.
    """
    for shell in shells:
        if shell.entrance is None:
            continue
        # Keep the hint across the live / remembered boundary. Only after
        # these maps merge do we know which paving is next to the facade.
        roads.setdefault((*shell.entrance,0),None)


def roads_and_doors(objects, buildings, admitted):
    road = {row.foot.cell:row.content_id for row in objects if soft_ground(row) and row.foot.cell in admitted}
    # Use the same admitted neighborhood for cultivated beds as for paving.
    # A field can never become a road connection or a door approach.
    road.update((r.foot.cell,FURROW) for r in objects
                if r.content_id == FURROW and r.foot.cell in admitted)
    # GPU shells are already filtered to the current or remembered survey.
    join_frontages(road,(row.shell for row in buildings))
    road.update((d.cell,None) for row in buildings for d in row.doors)
    return road


def join_roads(objects, cells):
    if not cells:
        return objects
    fields = {p for p,piece in cells.items() if piece == FURROW}
    lanes = {p:v for p,v in cells.items() if p not in fields} if fields else cells
    return tuple(replace(row,variant=connectivity(fields,row.foot.cell) & 15)
                 if row.content_id == FURROW and row.foot.cell in fields else
                 replace(row,variant=connectivity(lanes,row.foot.cell) |
                         (BRIDGE_DECK if 'bridge_deck' in getattr(row,'tags',()) else 0))
                 if soft_ground(row) and lanes.get(row.foot.cell) else row
                 for row in objects)


@lru_cache(maxsize=16)
def _paving(pg, key, path):
    if key=='core:cobble_road_piece':
        return texture(pg,GRAVEL)
    if key in {'core:dirt_lane_piece','core:footpath_piece'}:
        return texture(pg,DIRT)
    if path:
        return pg.transform.smoothscale(pg.image.load(str(path)),(64,64))
    out=pg.Surface((64,64))
    out.fill((132,105,78))
    return out


@lru_cache(maxsize=256)
def _edge(pg, mask, radius):
    """Smooth rounded junctions without extending a physical road by a tile."""
    out=pg.Surface((32,32),pg.SRCALPHA)
    # Sweep a continuous quarter-circle between the two edge midpoints.
    # A diagonal paved neighbour means a wider street and needs full infill.
    bend = next(((15.5+16*dx, 15.5+16*dy) for pair,dx,dy,_ in CORNERS
                 if mask & 255 == pair), None)
    for v in range(32):
        b = abs(v-15.5)
        vert = NORTH if v<16 else SOUTH
        for u in range(32):
            a = abs(u-15.5)
            horiz = WEST if u<16 else EAST
            corner = (128 if u<16 else 16) if v<16 else (64 if u<16 else 32)
            if bend:
                dist = abs(hypot(u-bend[0], v-bend[1])-16)
            elif mask&corner:
                dist = 0.
            elif mask&horiz and mask&vert:
                # A concave turn between the two straight runs.
                dist = min(a,b) - max(0.,5-abs(a-b))**2/12
            elif mask&horiz:
                dist = b
            elif mask&vert:
                dist = a
            else:
                dist = hypot(a,b)
            # Periodic grit keeps adjacent edge samples aligned. The native
            # ground texture shows through scuffed margins and broken stones.
            i,j = u%31,v%31
            grit = ((i*37 ^ j*91 ^ i*j*7)%19-9)*.16
            worn = ((i//4*17 ^ j//4*31)%7-3)*.28
            t = max(0.,min(1.,.5+(radius-dist+grit+worn)/8))
            out.set_at((u,v),(255,255,255,round(255*t*t*(3-2*t))))
    return pg.transform.smoothscale(out,(64,64))


@lru_cache(maxsize=256)
def _tile(pg,key,path,radius,mask):
    out = pg.Surface((64,64),pg.SRCALPHA)
    out.blit(_paving(pg,key,path),(0,0))
    if mask >> 8:
        out.blit(approach(pg,(mask>>8)&15),(0,0))
    out.blit(_edge(pg,mask,radius),(0,0),special_flags=pg.BLEND_RGBA_MULT)
    return out


@lru_cache(maxsize=16)
def _dock(pg, path, links):
    """Full planks abut the next deck. Mooring pins stay on exposed corners."""
    out = _paving(pg, 'core:dock_walk_piece', path).copy()
    for bit, a, b in ((NORTH, (0, 2), (63, 2)), (SOUTH, (0, 61), (63, 61)),
                      (WEST, (2, 0), (2, 63)), (EAST, (61, 0), (61, 63))):
        if not links & bit:
            pg.draw.line(out, '#3c2a1e', a, b, 5)
            pg.draw.line(out, '#96714b', a, b, 3)
            pg.draw.line(out, '#d5a36b', a, b)
    for corner, dx, dy, _ in CORNERS:
        if not links & corner:
            x, y = 56 if dx > 0 else 7, 56 if dy > 0 else 7
            for radius, color in ((7, '#2b1a17'), (6, '#d4a359'), (5, '#694124'),
                                  (4, '#30231b'), (3, '#ad7d4a'), (1, '#684629')):
                pg.draw.circle(out, color, (x, y), radius)
            pg.draw.arc(out, '#ffd386', (x-6, y-6, 12, 12), 0.6, 2.8, 2)
    return out


@lru_cache(maxsize=16)
def _bridge(pg, links):
    """Continuous transverse boards. Rails leave space at each joined edge."""
    from .civic_art import shade
    out = pg.Surface((64,64),pg.SRCALPHA)
    out.fill('#392118')
    for y in range(0,64,8):
        tone = (y*13)%23-11
        pg.draw.rect(out,shade((145,85,45),tone),(0,y,64,7))
        pg.draw.line(out,'#c99459',(0,y),(63,y))
        pg.draw.line(out,'#764220',(y//3,y+4),(y//3+39,y+4))
        for x in (8,55):
            pg.draw.circle(out,'#432819',(x,y+3),2)
            out.set_at((x,y+2),'#caa969')
    if links & (EAST|WEST) and not links & (NORTH|SOUTH):
        out = pg.transform.rotate(out,90)
    for bit,a,b in ((NORTH,(0,3),(63,3)),(SOUTH,(0,60),(63,60)),
                    (WEST,(3,0),(3,63)),(EAST,(60,0),(60,63))):
        if links & bit:
            continue
        for width,color in ((7,'#392118'),(5,'#78462a'),(2,'#e8b36d')):
            pg.draw.line(out,color,a,b,width)
        center = ((a[0]+b[0])//2,(a[1]+b[1])//2)
        for radius,color in ((5,'#261711'),(4,'#be894c'),(2,'#684629')):
            pg.draw.circle(out,color,center,radius)
    return out


def surface(pg,visuals,piece_id,material,tags,mask,category='road'):
    if mask & BRIDGE_DECK:
        return _bridge(pg,mask & 15)
    path=visuals.settlement_material_path(category,material,tags,piece_id)
    if piece_id == "core:dock_walk_piece" and path:
        return _dock(pg, path, mask & 15)
    radius = 10 if 'footpath' in tags else 11 if 'alley' in piece_id else 12.5
    return _tile(pg,piece_id,path,radius,mask)

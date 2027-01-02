"""Detached live interiors, using the engine's physical walls and illumination.

One local metre is one world-space visual unit.  Visibility rectangles are
conservative: the complete triangle fan from the viewer to a floor rectangle
must avoid every authoritative wall.  Unlike point sampling, this cannot paint
through a thin wall or disclose a sliver of a private room.  This affects only
presentation; movement, interaction, doors and inventories stay in the engine.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import ceil, floor
from functools import lru_cache

from worldseed.systems.illumination import (indoor_actor_visible, indoor_light,
    indoor_sources, interior_ambient, segment_clear)
from worldseed.systems.interior_state import UNIT
from worldseed.systems.interior_visibility import (GRID, MAX_SIGHT_RECTS, _rect_visible,
    visible_floor_rects, remembered_floor_rects)
from .gl_worldspace import MAX_COMMANDS, SpriteCommand
from .interior_clip_index import InteriorClipIndex, union_rects as _union_rects
from .interior_art_lighting import (shadow_bounds, shadow_texture,
    warm_glow_texture, light_halo_bounds, nearest_light, MAX_VISIBLE_HALO_SOURCES)
from .worldspace import WorldFoot
from .character_models import CharacterLook, npc_look
from .interior_wall_styles import wall_kind, wall_texture
from .interior_wall_art import wall_art
from .interior_finishes import floor_plate, door_source, wall_return, fit_object

MAX_INTERIOR_WALLS = 256
MAX_INTERIOR_FIXTURES = 512
MAX_INTERIOR_ROOMS = 128
MAX_INTERIOR_TILES = MAX_SIGHT_RECTS
MAX_MEMORY_TILES = 1600
MAX_INTERIOR_ACTORS = 256
_CONTACT_RGBA = bytes(channel for y in range(12) for x in range(32)
    for channel in (20, 15, 10, max(0, int(65*(1-((x-15.5)/16)**2-((y-5.5)/6)**2)))))


@dataclass(frozen=True, slots=True)
class InteriorTile:
    bounds: tuple[int, int, int, int]
    light: int
    room_name: str = ''


@dataclass(frozen=True, slots=True)
class InteriorObject:
    uid: str
    kind: str
    content_id: str
    bounds: tuple[float, float, float, float]
    height_ratio: float = 1.
    flat: bool = False
    solid: bool = False
    facing: int = 0

    @property
    def piece_id(self):
        return self.content_id

    @property
    def direction(self):
        return self.content_id

    @property
    def x(self):
        return round(self.bounds[0]*UNIT)

    @property
    def y(self):
        return round(self.bounds[1]*UNIT)

    @property
    def w(self):
        return round((self.bounds[2]-self.bounds[0])*UNIT)

    @property
    def h(self):
        return round((self.bounds[3]-self.bounds[1])*UNIT)


@dataclass(frozen=True, slots=True)
class InteriorActorView:
    uid: str
    content_id: str
    foot: WorldFoot
    look: CharacterLook | None = None


@dataclass(frozen=True, slots=True)
class PreparedInterior:
    space_id: str
    name: str
    function: str
    floor_material: str
    wall_material: str
    floor_index: int
    floor_count: int
    tiles: tuple[InteriorTile, ...]
    walls: tuple[tuple[int, int, int, int], ...]
    objects: tuple[InteriorObject, ...]
    actors: tuple[InteriorActorView, ...]
    memory_tiles: tuple[InteriorTile, ...] = ()
    # Full source wall bounds, clipped to floor patches already explored.
    memory_walls: tuple[tuple[tuple[int,int,int,int],
                              tuple[tuple[int,int,int,int], ...]], ...] = ()
    memory_objects: tuple[InteriorObject, ...] = ()
    visible_lights: tuple = ()  # Only light sources within admitted current LOS
    wall_kinds: tuple[str, ...] = ()
    memory_wall_kinds: tuple[str, ...] = ()
    ambient: int = 0
    cell_gates: tuple = ()
    door_states: tuple = ()
    windows: tuple = ()
    passers: tuple = ()

    def hit_test(self, x: float, y: float):
        """Observational stable IDs; commands still revalidate physical reach."""
        if not any(a <= x*UNIT < c and b <= y*UNIT < d
                   for tile in self.tiles for a, b, c, d in (tile.bounds,)):
            return None
        return next((row for row in reversed(self.objects)
                     if row.bounds[0] <= x < row.bounds[2]
                     and row.bounds[1] <= y < row.bounds[3]), None)


def _overlap(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]



@lru_cache(maxsize=2)
def _floor_samples(width,height,walls,rooms,ambient,sources):
    """Rooms and lamps stay still as the camera moves. Cache geometry by value."""
    from types import SimpleNamespace
    plan=SimpleNamespace(width=width,height=height,
        walls=tuple(SimpleNamespace(x=a,y=b,w=c-a,h=d-b) for a,b,c,d in walls))

    @lru_cache(maxsize=8192)
    def sample(rect,live):
        x,y=(rect[0]+rect[2])//2,(rect[1]+rect[3])//2
        room=next((name for name,a,b,c,d in rooms if a<=x<c and b<=y<d), '')
        light=indoor_light(plan,x,y,0,ambient_light=ambient,sources=sources) if live else 0
        return InteriorTile(rect,light,room)
    return sample


def _shade(light):
    return round((65535-light)*(.59*24/65535))/24


def _merge_spans(rects):
    """Coalesce only touching spans with identical ends. Never bridge an LOS gap."""
    for _ in range(2):
        rows=[]
        for a,b,c,d in sorted(rects,key=lambda r:(r[1],r[3],r[0])):
            if rows and rows[-1][3]==a and rows[-1][0]==b and rows[-1][2]==d:
                rows[-1]=(b,rows[-1][1],d,c)
            else:
                rows.append((b,a,d,c))
        rects=rows
    return rects


@lru_cache(maxsize=384)
def _plate_spans(rects):
    # Most three-metre texture plates retain exactly the same admitted
    # fragments while the player walks. Never reuse across a changed clip.
    return tuple(_merge_spans(rects))


def _floor_runs(tiles):
    # The same 3 m UV anchor and quantized shade apply across each run.
    groups={}
    span=GRID*6
    for tile in tiles:
        a,b,_,_=tile.bounds
        key=a//span,b//span,tile.room_name,_shade(tile.light)
        groups.setdefault(key,[]).append(tile)
    return tuple(InteriorTile(r,parts[0].light,room)
                 for (_,_,room,alpha),parts in groups.items()
                 for r in _plate_spans(tuple(t.bounds for t in parts)))


def capture_interior(sim, camera, *, memory=True):
    """Capture the entered, already-prepared floor; never prepare/open a room."""
    player, plan = sim.interiors.player_presence(), sim.interiors.current_plan()
    if player is None or plan is None or player.space_id != plan.uid:
        return None
    from worldseed.systems.interior_visibility import modular_home
    modular=modular_home(plan)
    if not modular and (len(plan.walls) > MAX_INTERIOR_WALLS
            or len(plan.furniture) > MAX_INTERIOR_FIXTURES
            or len(plan.rooms) > MAX_INTERIOR_ROOMS
            or len(getattr(plan, 'stairs', ())) > 32
            or len(getattr(plan, 'piles', ())) > 128):
        return None  # oversized unsupported plans fail closed
    if modular:
        from worldseed.systems.interior_visibility import _local_walls
        walls=_local_walls(plan,player.x,player.y)
    else:
        walls = tuple((w.x, w.y, w.x+w.w, w.y+w.h) for w in plan.walls)
    corner = camera.to_world(0, 0, ground_z=camera.center.z)
    far = camera.to_world(camera.width_px, camera.height_px, ground_z=camera.center.z)
    left, top = max(0, floor(corner.x*UNIT)), max(0, floor(corner.y*UNIT))
    right, bottom = min(plan.width, ceil(far.x*UNIT)), min(plan.height, ceil(far.y*UNIT))
    minute = sim.clock.minute
    ambient = interior_ambient(getattr(sim, 'environment', None), minute, plan)
    sources = indoor_sources(plan,sim)
    rooms=tuple((r.name,r.rect.x,r.rect.y,r.rect.x+r.rect.w,r.rect.y+r.rect.h) for r in plan.rooms)
    if modular:
        rooms=tuple(r for r in rooms if _overlap(r[1:],(left,top,right,bottom)))
    from worldseed.systems import workroom_doors
    sight = workroom_doors.sight_plan(sim,plan)
    occlusion = walls + tuple((w.x,w.y,w.x+w.w,w.y+w.h) for w in sight.walls[len(plan.walls):])
    sample=_floor_samples(plan.width,plan.height,occlusion,rooms,ambient,tuple(sources))
    tiles = [sample(rect,True) for rect in visible_floor_rects(
        sight,player.x,player.y,minute,ambient,sources,viewport=(left,top,right,bottom))]
    if len(tiles) > MAX_INTERIOR_TILES:
        raise ValueError('interior viewport tile budget exceeded')
    live_index=InteriorClipIndex(_merge_spans(tile.bounds for tile in tiles),GRID*3)

    # Remembered floor is independent of current light and LOS. Project only
    # the saved local cells, excluding cells intersecting live sight. Never
    # enumerate other buildings or expose their current furniture/actors.
    memory_tiles = []
    if memory:
        live_by_cell={}
        live_rects=set()
        for tile in tiles:
            live_rects.add(tile.bounds)
            live_by_cell.setdefault((tile.bounds[0]//GRID,tile.bounds[1]//GRID),[]).append(tile)
        # Subtract live fragments exactly. A partially visible fine fragment must
        # not erase the rest of an already remembered coarse floor cell.
        for rect in remembered_floor_rects(plan):
            if rect in live_rects or not _overlap(rect,(left,top,right,bottom)):
                continue
            parts=[rect]
            for tile in live_by_cell.get((rect[0]//GRID,rect[1]//GRID),()):
                if not _overlap(rect,tile.bounds):
                    continue
                next_parts=[]
                for a,b,c,d in parts:
                    x,y,x1,y1=tile.bounds
                    ix,iy,ix1,iy1=max(a,x),max(b,y),min(c,x1),min(d,y1)
                    if ix >= ix1 or iy >= iy1:
                        next_parts.append((a,b,c,d))
                        continue
                    next_parts.extend(part for part in ((a,b,c,iy),(a,iy1,c,d),
                        (a,iy,ix,iy1),(ix1,iy,c,iy1)) if part[0]<part[2] and part[1]<part[3])
                parts=next_parts
            for part in parts:
                memory_tiles.append(sample(part,False))
        if len(memory_tiles) > MAX_MEMORY_TILES:
            # Keep the live LOS budget intact; memory is a presentation fallback.
            # Prioritize the closest remembered fragments when a huge viewport
            # exceeds the combined GPU command budget.
            memory_tiles.sort(key=lambda tile: (
                ((tile.bounds[0]+tile.bounds[2])//2-player.x)**2
                + ((tile.bounds[1]+tile.bounds[3])//2-player.y)**2,
                tile.bounds[1],tile.bounds[0]))
            memory_tiles = memory_tiles[:MAX_MEMORY_TILES]

    memory_index=InteriorClipIndex(_merge_spans(tile.bounds for tile in memory_tiles),GRID*3)
    memory_walls = []
    memory_wall_kinds = []
    old_walls=getattr(plan,'observed_walls',None)
    known_walls=walls if old_walls is None else tuple((w.x,w.y,w.x+w.w,w.y+w.h) for w in old_walls)
    for wall in known_walls:
        # Query only remembered patches adjacent to this wall, rather than
        # scanning every explored fragment for every wall.
        patches=memory_index.intersect(wall,padding=250)
        if patches:
            memory_walls.append((wall, _union_rects(patches)))
            memory_wall_kinds.append(wall_kind(wall,plan.width,plan.height))

    def admitted(rect):
        return bool(live_index.intersect(rect))

    # A light in a private, unentered room must not leak into the detached
    # renderer. The physical LOS test also closes a narrow wall-gap case
    # where the glow footprint could overlap an adjacent authorized tile.
    visible_lights=tuple(source for source in sources
        if admitted((source.x-100,source.y-100,source.x+100,source.y+100))
        and segment_clear(sight,player.x,player.y,source.x,source.y)
        )[:MAX_VISIBLE_HALO_SOURCES]

    visible_walls = []
    visible_wall_kinds = []
    # A large structural wall must be drawable one visible fragment at a
    # time. The old full-wall convex fan wrongly discarded an entire perimeter
    # when the far end crossed a room divider and was O(walls**2). Strict live
    # floor scissors in prepare_interior_frame still mask hidden portions.
    for wall in walls:
        if not _overlap(wall,(left-250,top-250,right+250,bottom+250)):
            continue
        if not live_index.intersect(wall,padding=250):
            continue
        visible_walls.append(wall)
        visible_wall_kinds.append(wall_kind(wall,plan.width,plan.height))

    from worldseed.systems.interior_furnishing import furniture_visual
    from .trade_art import orientation
    objects = []
    for fixture in plan.furniture:
        rect = (fixture.x, fixture.y, fixture.x+fixture.w, fixture.y+fixture.h)
        from worldseed.systems.illumination import lamp_mount
        mount=lamp_mount(plan,fixture) if fixture.piece_id=="core:lamp_stand_piece" else None
        if mount:
            mx,my,facing=mount
            rect=(mx-280,my-280,mx+280,my+280)
        if _overlap(rect,(left,top,right,bottom)) and admitted(rect):
            style = furniture_visual(fixture.piece_id)
            objects.append(InteriorObject(fixture.uid, 'furniture', fixture.piece_id,
                tuple(value/UNIT for value in rect), style['height_ratio'],
                style['flat'], bool(fixture.solid), facing if mount else orientation(plan,fixture)))
    for stair in getattr(plan, 'stairs', ()):
        rect = (stair.x, stair.y, stair.x+stair.w, stair.y+stair.h)
        if _overlap(rect,(left,top,right,bottom)) and admitted(rect):
            objects.append(InteriorObject(stair.uid, 'stairs', stair.direction,
                tuple(value/UNIT for value in rect), flat=True))
    if getattr(plan, 'floor_index', 0) == 0:
        exits = (sim.interiors.exits(plan) if getattr(camera, "space", None)
                 else ((plan.door_uid,(plan.entry_x,plan.entry_y)),))
        for uid,(ex,ey) in exits:
            rect = (ex-500, ey-700, ex+500, ey+200)
            if _overlap(rect,(left,top,right,bottom)) and admitted(rect):
                objects.append(InteriorObject(uid, 'exit', 'wood_open',
                    tuple(value/UNIT for value in rect)))
    for pile in getattr(plan, 'piles', ()):
        if pile.items and admitted((pile.x-150, pile.y-150, pile.x+150, pile.y+150)):
            item = next((iid for iid, amount in pile.items.items() if amount > 0), None)
            if item:
                objects.append(InteriorObject(pile.uid, 'pile', item,
                    ((pile.x-300)/UNIT, (pile.y-300)/UNIT,
                     (pile.x+300)/UNIT, (pile.y+300)/UNIT), flat=True))
    current_uids={row.uid for row in objects}
    memory_objects=[]
    for row in getattr(plan,'observed_objects',())[:672] if memory else ():
        rect=(row.x,row.y,row.x+row.w,row.y+row.h)
        # Keep the last-observed pixels in every remembered fragment, EVEN if
        # part of the same object is still live. Live and memory scissor masks
        # are already disjoint; excluding the whole UID caused furniture to
        # disappear/reappear abruptly while walking past a sight boundary.
        if memory_index.intersect(rect):
            memory_objects.append(InteriorObject(row.uid,row.kind,row.content_id,
                tuple(value/UNIT for value in rect),row.height_ratio,row.flat,row.solid,row.facing))
    actors = []
    from worldseed.systems.remains import floor_bodies
    for npc,grave in floor_bodies(sim,plan):
        x,y=grave.local_x,grave.local_y
        if (admitted((x,y,x+1,y+1)) and
                indoor_actor_visible(plan, player.x, player.y, x,y, minute, ambient_light=ambient,sources=sources)):
            actors.append(InteriorActorView('body:'+npc.uid, 'core:npc',
                WorldFoot(x/UNIT, y/UNIT, camera.center.z), npc_look(sim,npc,npc.uid)))
            if len(actors) >= MAX_INTERIOR_ACTORS:
                raise ValueError('interior actor budget exceeded')
    from worldseed.systems.ship_deck import occupants
    for uid, actor in occupants(sim, plan):
        if uid == 'player':
            continue
        npc = sim.state.npcs.get(uid)
        if npc is None or not npc.alive or npc.hp <= 0:
            continue
        # Occupancy is a point on the live floor. Remembered fragments and
        # a projected head peeking past a partition cannot admit an actor.
        if (admitted((actor.x, actor.y, actor.x+1, actor.y+1)) and
                indoor_actor_visible(plan, player.x, player.y, actor.x, actor.y,
                                     minute, ambient_light=ambient,sources=sources)):
            from dataclasses import replace as seated_copy
            from worldseed.systems.npc_visits import guest_feet, guest_seat
            from worldseed.systems.trade_interiors import orientation
            gx,gy=guest_feet(plan,actor)
            look = npc_look(sim, npc, uid, activity=actor.action)
            if seat := guest_seat(plan,actor):
                dx,dy = ((0,1),(-1,0),(0,-1),(1,0))[orientation(plan,seat)]
                action = look.pose.action
                if action not in ("dead","downed","sleep"):
                    if action not in ("drink","talk","cheer","eat_meal"):
                        action = "eat_meal" if "eating" in actor.action else "sit"
                    look = seated_copy(look,pose=seated_copy(look.pose,dx=dx,dy=dy,action=action,seated=True))
            elif look.pose.action=="sit" and actor.action.startswith("at the inn"):
                look = seated_copy(look,pose=seated_copy(look.pose,action="idle"))
            actors.append(InteriorActorView('npc:'+uid, 'core:npc:'+npc.sex
                if npc.sex in ('male', 'female') else 'core:npc',
                WorldFoot(gx/UNIT, gy/UNIT, camera.center.z),
                look))
        if len(actors) >= MAX_INTERIOR_ACTORS:
            raise ValueError('interior actor budget exceeded')
    from .cell_gates import visible
    gates = visible(sim,plan,lambda x,y: admitted((x-210,y-210,x+210,y+210)))
    states = []
    room_by_uid = {r.uid:r for r in plan.rooms}
    for uid,_,locked in gates:
        room = room_by_uid[uid]
        plaque = ""
        if workroom_doors.guest_room(plan,room):
            plaque = room.name.removeprefix("Guest bedroom ") + ("" if locked else " · Yours")
        states.append((uid,workroom_doors.opened(sim,room),plaque))
    from .room_lights import window_views, passers_by
    windows = window_views(sim, plan, player, admitted) if not modular else ()
    return PreparedInterior(plan.uid, plan.name, plan.function,
        getattr(plan, 'floor_material', ''), getattr(plan, 'wall_material', ''),
        getattr(plan, 'floor_index', 0), getattr(plan, 'floor_count', 1),
        tuple(tiles), tuple(visible_walls), tuple(objects), tuple(actors),
        tuple(memory_tiles), tuple(memory_walls), tuple(memory_objects),
        visible_lights,tuple(visible_wall_kinds),tuple(memory_wall_kinds),ambient,gates,tuple(states),windows,passers_by(sim,windows))


def _texture(materials, category, content_id):
    supplied = getattr(materials, 'interior', None)
    if supplied is not None:
        return supplied(category, content_id)
    if category=='building_doors' and content_id=='wood_open' and hasattr(materials,'pg'):
        return door_source(materials.pg)
    from .visuals import VisualRegistry
    if materials._visuals is None:
        materials._visuals = VisualRegistry.load_default()
    visuals = materials._visuals
    if category == 'interiors':
        from .fixture_art import fixture_source
        source = fixture_source(materials, visuals, content_id)
        if source is not None:
            return source
    path = visuals.resolve(visuals.ref(category, content_id))
    if path is None and category == 'interior_textures':
        path = visuals.resolve(visuals.ref('interiors', content_id))
    if path is None and category == 'interiors':
        path = visuals.resolve(visuals.ref('settlement_pieces', content_id))
    if path is None:
        path = visuals.special('unknown')
    if path is not None and category == 'building_doors':
        # This painting is also used full resolution outdoors.
        from .gpu_scene_bridge import GpuMaterialSource
        if isinstance(materials,GpuMaterialSource):
            return materials.asset(path,indoor_copy=True)
    return materials.asset(path) if path is not None else None


def prepare_interior_frame(scene, camera, viewer, materials, *,
                           show_explored_memory=True, viewer_look=None):
    """Static asset sprites and small light quads, never a software world frame."""
    from .gpu_scene_bridge import GPUPreparedFrame, actor_material
    from .sight_mask import mask_for_bounds, sight_mask
    from .visuals import VisualRegistry
    visuals = getattr(materials, '_visuals', None) or VisualRegistry.load_default()
    _floor_id, wall_id = visuals.interior_materials(scene.function,
        floor_material=scene.floor_material, wall_material=scene.wall_material)
    z = camera.center.z

    # A prepared floor lies in the camera's ground plane. Each half-metre
    # grid coordinate repeats across many rows or columns.
    grid_x,grid_y = {},{}
    def project_grid(x,y):
        if x not in grid_x or y not in grid_y:
            grid_x[x],grid_y[y]=camera.to_screen(WorldFoot(x/UNIT,y/UNIT,z))
        return grid_x[x],grid_y[y]

    def screen_rect(rect, factor=1.):
        if factor==UNIT:
            a,b,c,d=rect
            return (*project_grid(a,b), *project_grid(c,d))
        a, b, c, d = (value/factor for value in rect)
        return (*camera.to_screen(WorldFoot(a, b, z)),
                *camera.to_screen(WorldFoot(c, d, z)))

    from .gpu_scene_bridge import GpuMaterialSource
    tiled=isinstance(materials,GpuMaterialSource)
    span=GRID*6 if tiled else GRID
    tiles=_floor_runs(scene.tiles) if tiled else scene.tiles
    remembered = scene.memory_tiles if show_explored_memory else ()
    if tiled and remembered:
        remembered = _floor_runs(remembered)
    clips = tuple(screen_rect(tile.bounds, UNIT) for tile in tiles)
    memory_clips=tuple(screen_rect(tile.bounds,UNIT) for tile in remembered)
    live_clips=InteriorClipIndex(_merge_spans(clips) if tiled else clips,max(8.,camera.scale*1.5))
    saved_clips=InteriorClipIndex(memory_clips,max(8.,camera.scale*1.5))
    def admitted_clips(bounds, remembered=False):
        # Indexed candidates preserve exact LOS scissors, without a full
        # tile scan for every furniture sprite, actor and contact shadow.
        return (saved_clips if remembered else live_clips).intersect(bounds)
    # Keep full colour up to a known wall instead of feathering a second
    # black border inside it. Exact floor/prop scissors still gate admission.
    eye=camera.to_screen(viewer)
    walls=[]
    saved=[]
    for i,rect in enumerate(scene.walls):
        bounds=screen_rect(rect,UNIT)
        parts=live_clips.intersect(bounds,padding=camera.scale*.25)
        if parts:
            bounds,parts=wall_return(bounds,parts,eye,camera.scale)
            walls.append((i,bounds,_union_rects(parts)))
    if show_explored_memory:
        for i,(rect,parts) in enumerate(scene.memory_walls):
            bounds,parts=wall_return(screen_rect(rect,UNIT),
                tuple(screen_rect(part,UNIT) for part in parts),eye,camera.scale)
            saved.append((i,bounds,_union_rects(parts)))
    wall_clips=tuple(p for _,_,parts in walls for p in parts)
    saved_wall_clips=tuple(p for _,_,parts in saved for p in parts)
    # Never re-anchor cabinets as a partial wall scissor shrinks or expands.
    wall_index=InteriorClipIndex(tuple(screen_rect(r,UNIT) for r in scene.walls)+
        tuple(screen_rect(r,UNIT) for r,_ in scene.memory_walls),camera.scale)
    def feather_backing(parts):
        pad=camera.scale*.25
        return tuple((a-pad,b-pad,c+pad,d+pad) for a,b,c,d in parts)
    live_mask=sight_mask((*clips,*feather_backing(wall_clips)),camera.scale*.45,indoor=True)
    known_mask=(sight_mask((*clips,*memory_clips,*feather_backing((*wall_clips,*saved_wall_clips))),
                           camera.scale*.45,indoor=True) if memory_clips else live_mask)
    base, ground, scenery = [], [], []
    deck = scene.function == "ship_deck" and hasattr(materials,"pg")
    if deck:
        from .deck_art import texture as deck_texture
        extent = (0.,0.,float(camera.width_px),float(camera.height_px))
        base.append(SpriteCommand("deck-water",*deck_texture(materials.pg,"sea"),extent,(extent,)))
    actor_commands=[]
    # Wall and memory boundaries split a floor cell into up to 16 disjoint
    # fragments. Resolve each room's material once, then issue one sprite per
    # plate and room. Its exact clip list still controls every admitted pixel.
    room_sources = {}
    def floors(tiles, rectangles, remembered):
        cells = {}
        for tile, clip in zip(tiles, rectangles):
            x,y = tile.bounds[:2]
            key = x//span*span, y//span*span, tile.room_name
            cells.setdefault(key, []).append(clip)
        prefix = 'interior-memory-floor:' if remembered else 'interior-floor:'
        for index, ((x,y,room), parts) in enumerate(cells.items()):
            if room not in room_sources:
                material, _ = visuals.interior_materials(scene.function,room,
                    floor_material=scene.floor_material, wall_material=scene.wall_material)
                source = _texture(materials,'interior_textures',material)
                room_sources[room] = floor_plate(materials,source) or source
            source=room_sources[room]
            if not source:
                continue
            a,b,c,d=screen_rect((x,y,x+span,y+span),UNIT)
            # Tiny apron avoids half-pixel cracks. Keep the original UV anchor
            # and the exact per-fragment scissors, including remembered holes.
            bounds = a-.01,b-.01,c+.01,d+.01
            parts = tuple(_merge_spans(parts) if tiled else parts)
            name = prefix + str(index)
            mask = mask_for_bounds(known_mask if remembered else live_mask,(a,b,c,d))
            if mask is not None and not remembered and show_explored_memory:
                base.append(SpriteCommand('interior-memory-base:'+name,*source,
                    bounds,parts,opacity=.62,remembered=True,
                    sight_mask=mask if live_mask is known_mask else mask_for_bounds(known_mask,(a,b,c,d))))
            ground.append(SpriteCommand(name,*source,bounds,parts,
                opacity=.62 if remembered else 1.,remembered=remembered,sight_mask=mask))
    if show_explored_memory:
        floors(remembered,memory_clips,True)
    floors(tiles,clips,False)
    # Source-driven glow is never painted into unseen/private space.
    # Its circle uses the exact admitted live-floor mask, not room bounds.
    for source in scene.visible_lights[:MAX_VISIBLE_HALO_SOURCES]:
        sx,sy=camera.to_screen(WorldFoot(source.x/UNIT,source.y/UNIT,z))
        halo_bounds=light_halo_bounds(sx,sy,source.radius,camera.scale)
        # Collapse adjacent sight fragments before drawing light halos.
        glow_clips=_union_rects(admitted_clips(halo_bounds))
        if glow_clips:
            scenery.append(((-2.8,'glow:'+source.uid),SpriteCommand(
                'interior-glow:'+source.uid,*warm_glow_texture(),
                halo_bounds,glow_clips,opacity=.74)))
    for index,bounds,parts in saved:
        kind=scene.memory_wall_kinds[index] if index<len(scene.memory_wall_kinds) else 'partition'
        source=wall_art(kind,wall_texture(wall_id,kind),scene.memory_walls[index][0])
        if source:
            scenery.append(((-3., 'memory-wall:'+str(index)), SpriteCommand(
                'interior-memory-wall:'+str(index), *source, bounds, parts, opacity=.62, remembered=True)))
    for index,bounds,wall_parts in walls:
        kind=scene.wall_kinds[index] if index<len(scene.wall_kinds) else 'partition'
        source=wall_art(kind,wall_texture(wall_id,kind),scene.walls[index])
        if source:
            # Base of exposed horizontal walls casts a short indoor shadow.
            # Never draw on a private floor or across a doorway.
            if bounds[2]-bounds[0] > bounds[3]-bounds[1] and eye[1]>bounds[3]:
                from .interior_art_lighting import wall_ambient_occlusion_texture
                shadow=(bounds[0],bounds[3],bounds[2],bounds[3]+.44*camera.scale)
                strips=_union_rects((a,shadow[1],c,shadow[3]) for a,b,c,d in wall_parts)
                contact=tuple(p for strip in strips for p in admitted_clips(strip))
                if contact and len(contact)<=MAX_INTERIOR_TILES:
                    scenery.append(((-2.5,'edge:'+str(index)),SpriteCommand(
                        'interior-edge:'+str(index),*wall_ambient_occlusion_texture(),
                        shadow,contact,opacity=.78)))
            scenery.append(((-1., 'wall:'+str(index)), SpriteCommand('interior-wall:'+str(index),
                *source, bounds, wall_parts)))
    if scene.windows and hasattr(materials, "pg"):
        from .room_lights import panes
        for cmd in panes(scene, materials, screen_rect):
            scenery.append(((-.98,cmd.visual_id),cmd))
    if scene.cell_gates and hasattr(materials, "pg"):
        from .cell_gates import texture
        from .room_thresholds import gate_art
        states = {uid:(opened,plaque) for uid,opened,plaque in scene.door_states}
        for uid,rect,locked in scene.cell_gates:
            bounds=screen_rect(rect,UNIT)
            parts=admitted_clips(bounds)
            if parts:
                if scene.function in ("prison","stockade"):
                    leaf = texture(materials.pg,locked)
                else:
                    opened,plaque = states.get(uid,(False,""))
                    leaf,bounds = gate_art(materials.pg,bounds,camera.scale,eye,locked,opened,plaque)
                    # Once the sill is visible, keep its whole door anchored to it.
                    parts = (bounds,)
                scenery.append(((-1.,uid),SpriteCommand('interior-bars:'+uid,
                    *leaf,bounds,parts)))
    object_rows=tuple((row,False) for row in scene.objects)
    if show_explored_memory:
        object_rows+=tuple((row,True) for row in scene.memory_objects)
    for row,remembered in object_rows:
        category = {'furniture': 'interiors', 'stairs': 'interior_stairs',
                    'exit': 'building_doors', 'pile': 'items'}[row.kind]
        mounted=False
        if (row.content_id == "core:lamp_stand_piece" and hasattr(materials, "asset")
                and hasattr(materials, "pg")):
            from .room_lights import lamp_style
            from worldseed.config import PACKAGE_ROOT
            style = lamp_style(scene.function, scene.floor_index)
            source = materials.asset(PACKAGE_ROOT / "assets" / "lamps" / (style + ".png"), indoor_copy=True)
            mounted=style in ("torch_post","sconce")
            if mounted:
                from .room_lights import bracket
                source=bracket(materials.pg,style,row.facing,source)
        elif deck and row.kind == "furniture" and row.uid.endswith((":helm",":mast")):
            source = deck_texture(materials.pg,row.uid.rsplit(":",1)[1])
        elif row.kind == "furniture" and hasattr(materials,"pg") and not hasattr(materials,"interior"):
            from .trade_art import texture as fixture_frame, kind
            source = (fixture_frame(materials.pg, kind(row.content_id,row.uid), row.facing)
                      or _texture(materials, category, row.content_id))
        else:
            source = _texture(materials, category, row.content_id)
        if source is None:
            continue
        if row.kind == "furniture":
            from .workshop_smoke import HEATED, cold_source
            if row.content_id in HEATED and (remembered or all(s.uid != row.uid for s in scene.visible_lights)):
                source = cold_source(source)
            elif row.content_id=="core:hooded_forge_piece" and hasattr(materials,"pg"):
                from .workshop_smoke import lit_hood
                source = lit_hood(materials.pg,source)
        x0, y0, x1, y1 = screen_rect(row.bounds)
        if (row.kind=='exit' and hasattr(camera,'space') and row.uid in camera.space.shell.door_uids
                and hasattr(materials,'pg')):
            from .interior_finishes import door_bounds
            side,sill=door_bounds(camera,row)
            from .room_thresholds import gate_art
            source,bounds=gate_art(materials.pg,screen_rect(sill),camera.scale,eye,False,True,"Exit",side)
        else:
            bounds=fit_object((x0,y0,x1,y1),source,row,camera.scale,wall_index)
        if (scene.function=="inn" and not scene.floor_index and row.kind=="furniture"
                and row.content_id in ("core:chair_piece","core:bench_piece")):
            # Tuck the seat lip under the tabletop. Leave the walkable gap in
            # world units for the NPC's real approach, including on a reload.
            from worldseed.systems.npc_visits import SEAT_LIP
            dx,dy=SEAT_LIP[row.facing]
            dx,dy=dx*camera.scale/UNIT,dy*camera.scale/UNIT
            a,b,c,d=bounds
            bounds=(a+dx,b+dy,c+dx,d+dy)
        if mounted:
            w,h=camera.scale*.63,camera.scale*.83
            x,y=(x0+x1)/2,(y0+y1)/2
            bounds=(x-w/2,y-h*.70,x+w/2,y+h*.30)
        object_clips=admitted_clips(bounds,remembered)
        if mounted and object_clips:
            object_clips=(bounds,)
        if (row.kind == 'exit' and not remembered and hasattr(camera, 'space')
                and row.uid in camera.space.shell.door_uids and hasattr(materials, 'pg')):
            object_clips = (bounds,)
        if not object_clips:
            continue
        if (row.kind=="furniture" and not remembered and scene.function=="bakery"
                and row.content_id in ("core:flour_sacks_piece","core:bread_rack_piece","core:bakery_oven_piece")
                and hasattr(materials,"pg")):
            from .room_thresholds import sweepings
            from worldseed.core.rng import hash_u64
            seed=hash_u64(b"bakehouse", "sweepings",row.uid)
            cx=(x0+x1)*.5 + ((seed%101)/100-.5)*camera.scale
            crumbs=(cx-camera.scale*.7,y1,cx+camera.scale*.7,y1+camera.scale*.63)
            patches=admitted_clips(crumbs)
            if patches:
                scenery.append(((-2.3,row.uid),SpriteCommand('interior-crumbs:'+row.uid,
                    *sweepings(materials.pg,int(seed%4)),crumbs,patches,opacity=.78)))
        depth = -2. if row.flat else row.bounds[3]
        if row.kind=='exit' and not remembered and scene.ambient>0:
            # Sunlight spills over the threshold only where the door and the
            # receiving floor were both observed; no visibility is granted.
            cx=(x0+x1)*.5
            spill=(cx-camera.scale*2.2,y1-camera.scale*3.8,cx+camera.scale*2.2,y1+camera.scale*2.6)
            parts=admitted_clips(spill)
            if parts:
                scenery.append(((-2.7,'exit'),SpriteCommand('interior-daylight:'+row.uid,
                    *warm_glow_texture(),spill,parts,opacity=.52*scene.ambient/65535)))
        if row.solid and not remembered:
            light=nearest_light((row.bounds[0]+row.bounds[2])*.5,
                                row.bounds[3],scene.visible_lights)
            source_xy=(tuple(camera.to_screen(WorldFoot(*light,z))) if light is not None else None)
            shadow_rect=shadow_bounds((x0,y0,x1,y1),source_xy,camera.scale,
                                      height_ratio=row.height_ratio)
            shadow_clips=admitted_clips(shadow_rect)
            if shadow_clips:
                scenery.append(((depth-.001, row.uid), SpriteCommand(
                    'interior-shadow:'+row.uid, *shadow_texture(),
                    shadow_rect, shadow_clips,opacity=.68)))
        prefix='interior-memory-object:' if remembered else 'interior:'
        scenery.append(((depth, row.uid), SpriteCommand(prefix+row.uid,
            *source, bounds, object_clips,opacity=.62 if remembered else 1.,remembered=remembered)))
    for row in (InteriorActorView('player', 'core:player', viewer, viewer_look), *scene.actors):
        source = actor_material(materials, row.look, row.content_id)
        if source is not None:
            x, y = camera.to_screen(row.foot)
            size = min(camera.camera.scale, camera.scale*1.35) if hasattr(camera,"space") else camera.scale
            width, height = size*(1.5 if row.look else .75), size*1.5
            # Actor contact is anchored to FEET, not the shifted head/body art.
            # Drawing before the actor gives ground contact even in unlit rooms.
            foot_shadow=(x-camera.scale*.32,y-camera.scale*.13,
                         x+camera.scale*.32,y+camera.scale*.08)
            contact=admitted_clips(foot_shadow)
            if contact:
                scenery.append(((row.foot.y-.003, 'contact:'+row.uid),SpriteCommand(
                    'interior-actor-contact:'+row.uid,*shadow_texture(),
                    foot_shadow,contact,opacity=.82)))
            body=(x-width/2, y-height, x+width/2, y)
            # A diner on the far side sits in front of their chair back
            # but behind the tabletop. Keep hands visible above the rim.
            pose = getattr(row.look, "pose", None)
            if getattr(pose, "seated", False) and pose.dy > 0:
                scenery.append(((row.foot.y,row.uid),SpriteCommand(
                    'interior-actor:'+row.uid,*source,body,(body,))))
                continue
            if (scene.function=="mayoral_manor" and row.look and
                    row.look.pose.action in ("mayor_write","mayor_count")):
                # Seat behind the front of the desk, so the desktop hides
                # the lower legs and the book meets the worker's hands.
                seated=tuple(v+.46*camera.scale if i%2 else v for i,v in enumerate(body))
                scenery.append(((row.foot.y,row.uid),SpriteCommand(
                    'interior-actor:'+row.uid,*source,seated,(seated,))))
                continue
            # Heads and shoulders rise above the floor. Its sight scissors
            # apply to contact shadows, never to an admitted upright sprite.
            actor_commands.append(((row.uid=='player',row.foot.y,row.uid),
                SpriteCommand('interior-actor:'+row.uid,*source,body,(body,))))
    scenery.sort(key=lambda row: row[0])
    commands = [command for _, command in scenery]
    # Light is sampled by the shared wall-occluded engine authority. These
    # constant-source quads add darkness only within already-authorized floor.
    shade = ('interior-shade', 2, bytes((24, 32, 43, 255)), 1, 1)
    # Lighting is the primary indoor draw-call hotspot: each rectangle used
    # to demand its own scissor + draw. Slight alpha quantization and a
    # 1-pixel-exact clipped mesh permit batching into <=24 material passes.
    # These rectangles are pairwise disjoint, so reorder only the shade tail.
    shade_clips={}
    for index,tile in enumerate(tiles):
        alpha=_shade(tile.light)
        if alpha>0:shade_clips.setdefault(alpha,[]).append(clips[index])
    # One constant texture per opacity, with all exact disjoint clips. This
    # avoids constructing/revalidating a shade command for every floor tile.
    for index,(alpha,parts) in enumerate(sorted(shade_clips.items())):
        if tiled:
            parts=_merge_spans(parts)
        bounds=(min(r[0] for r in parts)-.01,min(r[1] for r in parts)-.01,
                max(r[2] for r in parts)+.01,max(r[3] for r in parts)+.01)
        commands.append(SpriteCommand('interior-light:'+str(index),*shade,
                                      bounds,tuple(parts),opacity=alpha))
    ground=base+ground
    commands=[replace(c,sight_mask=known_mask if c.remembered else live_mask)
              if not c.visual_id.startswith(('interior-wall:','interior-memory-wall:',
                   'interior:','interior-memory-object:','interior-actor:',
                   'interior-bars:','window:'))
              else c for c in commands]
    # Composite people in foot order above the ground-plane light and walls.
    # The player's own silhouette remains on top, as on the street.
    actor_commands.sort(key=lambda row: row[0])
    for _, command in actor_commands:
        commands.append(command)
    if len(ground)+len(commands) > MAX_COMMANDS:
        raise ValueError('interior draw budget exceeded')
    return GPUPreparedFrame(tuple(ground), tuple(commands), 0, len(ground))

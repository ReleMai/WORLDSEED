"""Continuous ground materials from detached, admitted terrain only.

The GPU evaluates appearance in world coordinates. Cell identities, collision,
water depth, discovery and resources remain authoritative simulation data.
One ground quad samples its admitted material neighborhood; no edge overlays or
per-frame baked terrain surfaces are created. Unknown neighbors use the center
material and cannot contribute a hidden terrain color.
"""
from __future__ import annotations

# Cardinal then diagonal, matching the shader's fixed fragment sampler slots.
GROUND_NEIGHBORS = ((-1,0),(1,0),(0,-1),(0,1),(-1,-1),(1,-1),(-1,1),(1,1))
HARD_FEATURE_TAGS = frozenset(('shaft','ore','loot','ruin'))
BLEND_WIDTH = .42

# PixelLab materials, blended with the registered palette. Content IDs still select
# the biome and collision. Other core and modded terrains keep their own art.
SURFACE_DETAIL = {
    'core:forest': 'forrest_ground_01', 'core:berry_thicket': 'forrest_ground_01',
    'core:grass': 'leafy_grass', 'core:floodplain': 'leafy_grass',
    'core:scrub': 'aerial_grass_rock', 'core:tundra': 'aerial_grass_rock',
    'core:sand': 'coast_sand_01', 'core:shore': 'coast_sand_01',
    'core:riverbank': 'gravelly_sand', 'core:coastal_gravel': 'gravelly_sand',
    'core:rock': 'rocky_terrain_02', 'core:rocky_shore': 'rocky_terrain_02',
    'core:coastal_cliff': 'rocky_terrain_02',
    'core:wetland': 'brown_mud_leaves_01', 'core:salt_marsh': 'brown_mud_leaves_01',
    'core:tidal_flat': 'brown_mud_dry', 'core:tilled_soil': 'brown_mud_dry',
}


def natural_ground(terrain_id, definitions):
    if not definitions:return False
    definition=definitions.get(terrain_id)
    if definition is None:return False
    tags=frozenset(getattr(definition,'tags',()) or ())
    return bool(tags & {'surface','underground'}) and not tags & HARD_FEATURE_TAGS


def _palette(source):
    raw=source[2]
    stride=max(1,len(raw)//4//256)
    samples=[raw[index:index+4] for index in range(0,len(raw),stride*4)
             if raw[index+3]>=128]
    if not samples:return(.3,.3,.3)
    return tuple(sum(pixel[channel] for pixel in samples)/(255.*len(samples))
                 for channel in range(3))


def _material(materials, terrain_id, definitions):
    from .gpu_scene_bridge import terrain_source
    from .gl_worldspace import GroundTexture
    # A material has one canonical authored source. Per-cell random art variants
    # create mismatched edge colors even for adjacent identical terrain IDs.
    source=materials.asset(terrain_source(terrain_id,0,0,
        visuals=getattr(materials,'_visuals',None),terrain_defs=definitions))
    detail = SURFACE_DETAIL.get(terrain_id)
    def derive():
        texture = materials.ground_detail(detail) if detail and hasattr(materials, 'ground_detail') else source
        if not detail and hasattr(materials,'pg'):
            from .field_art import material_key, tile
            name = material_key(terrain_id)
            if name:
                art = tile(materials.pg,name)
                texture = ('field:'+terrain_id, 1, materials.pg.image.tobytes(art,'RGBA'),48,48)
        # Only the dedicated ground-detail loader packs height in alpha.
        # Water classification comes from the definition, including mods.
        kind = 1 if texture[0].startswith('ground-detail:') else -1 if water else 0
        return GroundTexture(*texture, _palette(texture if kind==1 else source), kind)
    water = 'water' in definitions[terrain_id].tags
    cache=getattr(materials,'_read',None)
    return cache(('continuous-ground',source[0],source[1],detail,water),derive) if cache else derive()


def ground_material(materials, cell, terrain_id, terrain_by, admitted, definitions, *, palette=None):
    """Return (canonical source, immutable blend) for a natural ground cell.

    ``admitted`` contains only authorized terrain, including frozen last-seen IDs.
    An unexplored neighbor is never queried from a world/content generator.
    Hard features remain crisp, including newly modded ore/ruin definitions.
    """
    if palette is None:
        palette = {}
    if terrain_id not in palette:
        palette[terrain_id] = _material(materials,terrain_id,definitions) if natural_ground(terrain_id,definitions) else None
    center = palette[terrain_id]
    if center is None:return None
    from .gl_worldspace import GroundBlend
    x,y,z=cell
    passable = getattr(definitions[terrain_id], 'passable', True)
    neighbors=[]
    soft=[]
    for dx,dy in GROUND_NEIGHBORS:
        key=(x+dx,y+dy,z)
        neighbor_id=terrain_by.get(key) if key in admitted else None
        if neighbor_id is not None and neighbor_id not in palette:
            palette[neighbor_id] = _material(materials,neighbor_id,definitions) if natural_ground(neighbor_id,definitions) else None
        neighbor = palette.get(neighbor_id)
        # Keep solid cave walls / hard traversal barriers visually exact.
        allowed=neighbor is not None and (neighbor is center or
            passable == getattr(definitions[neighbor_id],'passable',True) or
            ('water' in definitions[terrain_id].tags and 'water' in definitions[neighbor_id].tags))
        soft.append(bool(allowed))
        neighbors.append(neighbor if allowed else center)
    blend=GroundBlend((x,y),tuple(neighbors),tuple(BLEND_WIDTH if value else 0. for value in soft[:4]),center.color,center.kind)
    source=(center.texture_id,center.revision,center.rgba,center.image_w,center.image_h)
    return source,blend


def roof_cells(buildings, objects):
    """Static public silhouettes for mist coverage only, never terrain sight."""
    shells = frozenset((x,y,0) for row in buildings for x,y in row.shell.footprint)
    return shells.union(row.foot.cell for row in objects if row.kind == 'roof')


def prepare_ground(camera, terrain_by, visible, memory, materials, definitions, bounds,
                   *, show_player, show_memory, viewport_offset=(0,0), roof_cells=frozenset()):
    """Reuse one detached viewport while the camera moves between tile boundaries."""
    from .gl_worldspace import SpriteCommand, translate_commands, _place_sprite
    from .gpu_scene_bridge import terrain_source
    from .sight_mask import sight_mask
    from .worldspace import WorldFoot
    left,top,right,bottom=bounds
    rows=tuple((cell,terrain_id,cell in visible) for cell,terrain_id in terrain_by.items()
               if cell[2]==camera.center.z and left<=cell[0]<right and top<=cell[1]<bottom
               and (cell in visible or (show_memory and cell in memory)))
    if not rows:return (),0
    scale=camera.scale
    ox,oy=viewport_offset
    viewport=(ox,oy,ox+camera.width_px,oy+camera.height_px)
    x,y=camera.to_screen(WorldFoot(0,0,camera.center.z))
    origin=(x+ox,y+oy)
    key=(rows,scale,viewport,show_player,roof_cells)
    # Never key by player position alone. Door/terrain changes, blindness and
    # new sight can all change the set of authorized pixels without a move.
    previous=getattr(materials,'ground_frame',None)
    if previous is not None and previous[0] is definitions and previous[1]==key:
        _,_,(x0,y0),commands,count=previous
        return translate_commands(commands,origin[0]-x0,origin[1]-y0,fixed_viewport=True),count

    def rectangle(cell):
        x=origin[0]+cell[0]*scale
        y=origin[1]+cell[1]*scale
        return (x,y,x+scale,y+scale)
    rects=tuple(rectangle(cell) for cell,_,_ in rows)
    # The viewport edge itself is never a visibility boundary. A completely
    # explored view needs neither a vignette nor a mask texture upload.
    full_view=len(rows)==(right-left)*(bottom-top)
    mask=None
    if show_player and not full_view:
        # A visible roof is an opaque neighbor, not an unknown frontier.
        # Include its admitted shape only in the feather calculation. No
        # floor command or material is created below a closed building.
        roof_rects=tuple(rectangle(cell) for cell in roof_cells
                         if left<=cell[0]<right and top<=cell[1]<bottom)
        mask=sight_mask(rects+roof_rects,scale,ground=camera.center.z==0)
    clips=(viewport,)
    groups={}
    overlays=[]
    palette={}
    # Only the detached terrain supplied for actual draws can contribute to
    # a transition. Remembered IDs are frozen, never queried from live terrain.
    admitted=frozenset(cell for cell,_,_ in rows)
    # Reuse only cells whose complete admitted neighborhood is identical.
    # Current versus remembered still owns the final clip and sight mask.
    old = getattr(materials, "ground_tiles", None)
    tiles = old[1] if old and old[0] is definitions and show_player else {}
    fresh = {}
    count=0
    for (cell,terrain_id,current),rect in zip(rows,rects):
        x,y,z=cell
        count+=current
        allowed=admitted if show_player else (visible if current else memory)
        overlay=None
        if terrain_id=='core:cave_mouth' and z==0:
            # The aperture is transparent art. Continue an admitted ground
            # material underneath it without changing the actual shaft.
            for dx,dy in GROUND_NEIGHBORS:
                key_cell=(x+dx,y+dy,z)
                if key_cell not in allowed:continue
                neighbor=terrain_by.get(key_cell)
                if natural_ground(neighbor,definitions) and 'water' not in definitions[neighbor].tags:
                    overlay=materials.asset(terrain_source(terrain_id,x,y,terrain_defs=definitions,
                                            visuals=getattr(materials,'_visuals',None)))
                    terrain_id=neighbor
                    break
        if show_player and hasattr(materials, "ground_tiles") and overlay is None:
            signature = (terrain_id, *(terrain_by.get(q) if (q:=(x+dx,y+dy,z)) in allowed else None
                                       for dx,dy in GROUND_NEIGHBORS))
            cached = tiles.get(cell)
            if cached and cached[0] == signature and cached[1].remembered == (not current):
                cmd = cached[1]
                groups.setdefault(cached[2], []).append(_place_sprite(cmd,rect,clips,cmd.fade_center,mask))
                fresh[cell] = cached
                continue
        else:
            signature = None
        prepared=ground_material(materials,cell,terrain_id,terrain_by,allowed,definitions,palette=palette)
        if prepared is None:
            texture=materials.asset(terrain_source(terrain_id,x,y,terrain_defs=definitions,
                                                   visuals=getattr(materials,'_visuals',None)))
            blend=None
        else:
            texture,blend=prepared
        # The live scene feathers only the unknown frontier. Lighting grades
        # explored ground alongside live ground without a player-centric disc.
        edges=(0.,0.,0.,0.)
        if not show_player and current:
            edges=tuple(0. if (x+dx,y+dy,z) in visible or not
                        (left<=x+dx<right and top<=y+dy<bottom) else
                        (.52 if (x+dx,y+dy,z) in memory else .88) for dx,dy in GROUND_NEIGHBORS[:4])
        command=SpriteCommand(f'ground:{z}:{x}:{y}',*texture,rect,clips,
            opacity=1. if current or show_player else .62,ground=blend,
            remembered=not current,sight_edges=edges,sight_mask=mask)
        # Non-overlapping terrain can be reordered by the actual texture set.
        # A source ID alone left different water/shore bindings interleaved.
        group=(texture[0],current,edges,None if blend is None else (
            blend.widths,blend.color,blend.kind,tuple((n.texture_id,n.color,n.kind) for n in blend.neighbors)))
        groups.setdefault(group,[]).append(command)
        if signature is not None:
            # Do not pin masks from every old camera position in the tile cache.
            template = _place_sprite(command, rect, clips, command.fade_center, None) if mask else command
            fresh[cell] = signature, template, group
        if overlay is not None:
            overlays.append(SpriteCommand(f'ground:mouth:{z}:{x}:{y}',*overlay,rect,clips,
                opacity=command.opacity,remembered=not current,sight_edges=edges,sight_mask=mask))
    commands=tuple(command for group in groups.values() for command in group)+tuple(overlays)
    if show_player and hasattr(materials,"ground_tiles"):
        materials.ground_tiles = definitions, fresh
    if hasattr(materials,'ground_frame'):
        materials.ground_frame=(definitions,key,origin,commands,count)
    return commands,count

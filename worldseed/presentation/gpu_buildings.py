"""Closed exterior silhouettes from detached, observed physical plans.

These sprites carry no residents, rooms, contents or collision authority. Roofs
remain opaque; an open painted door never admits an interior or grants access.
Seeing the facade identifies the whole public shell, never its room contents.
Only a seen physical entrance can supply an interactive, stateful door.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import blake2b
from math import ceil, floor

from worldseed.systems.building_shells import BuildingShell
from .gl_worldspace import SpriteCommand
from .worldspace import WorldFoot

MAX_PREPARED_BUILDINGS = 64
MAX_BUILDING_CELLS = 1024
MAX_BUILDING_EXTENT = 64
BUILDING_TEXTURE_EDGE = 512
BUILDING_FIT_REVISION = 4


@dataclass(frozen=True, slots=True)
class PreparedBuildingDoor:
    uid: str
    cell: tuple[int, int, int]
    opened: bool = False

    def __post_init__(self):
        if (not self.uid or not isinstance(self.cell, tuple) or len(self.cell) != 3
                or any(type(v) is not int for v in self.cell)
                or type(self.opened) is not bool):
            raise ValueError('explicit detached building door required')


@dataclass(frozen=True, slots=True)
class PreparedBuildingShell:
    shell: BuildingShell
    visible_cells: frozenset[tuple[int, int, int]]
    variant_id: str = ''
    door: PreparedBuildingDoor | None = None

    def __post_init__(self):
        shell = self.shell
        if not isinstance(shell, BuildingShell) or not shell.uid:
            raise ValueError('authoritative exterior shell required')
        left, top, right, bottom = shell.bounds
        if (not 0 < len(shell.footprint) <= MAX_BUILDING_CELLS
                or not 0 < right-left+1 <= MAX_BUILDING_EXTENT
                or not 0 < bottom-top+1 <= MAX_BUILDING_EXTENT):
            raise ValueError('building exceeds bounded exterior geometry')
        if (not isinstance(self.visible_cells, frozenset)
                or not self.visible_cells
                or not self.visible_cells <= frozenset((x, y, 0) for x, y in shell.footprint)):
            raise ValueError('building sight must use exact physical exterior cells')
        if self.door is not None and (self.door.cell not in self.visible_cells
                or self.door.uid != shell.door_uid
                or self.door.cell[:2] != shell.entrance):
            raise ValueError('building door requires its currently seen physical threshold')


@dataclass(frozen=True, slots=True)
class BuildingArt:
    """Small immutable source textures and normalized facade-door placement."""
    body: tuple
    door: tuple | None
    door_rect: tuple[float, float, float, float]


def _fit_building_geometry(shell, width, height, source, anchor):
    """Fit a facade to physical cells with a consistent human-sized doorway.

    Export padding and the source painter's door size are not world units.
    Nine source bands keep the recess and leaf together while fixing the
    facade opening to a human-sized threshold. Roof/body pixels still cover
    the immutable physical extent; no saved plan or collider is resized.
    """
    if source is None:
        sw = sh = 1000
        left, top, right, bottom = 0, 0, sw, sh
    else:
        sw, sh = source.get_size()
        box = source.get_bounding_rect(16)
        left, top, right, bottom = ((box.left, box.top, box.right, box.bottom)
            if box.width and box.height else (0, 0, sw, sh))
    ax, ay, aw, ah = anchor
    # A tiny source/fallback still has a valid full-body mapping.
    if min(right-left, bottom-top, width, height) < 4:
        return ((left, right), (top, bottom), (0, width), (0, height)), (0, 0, width, height)
    sx0 = max(left+1, min(right-2, round(ax*sw/1000)))
    sx1 = max(sx0+1, min(right-1, round((ax+aw)*sw/1000)))
    sy0 = max(top+1, min(bottom-2, round(ay*sh/1000)))
    sy1 = max(sy0+1, min(bottom-1, round((ay+ah)*sh/1000)))
    columns, rows = shell.bounds[2]-shell.bounds[0]+1, shell.bounds[3]-shell.bounds[1]+1
    cell_w, cell_h = width/columns, height/rows
    if shell.entrance is not None and shell.door_side == 'south':
        center = (shell.entrance[0]-shell.bounds[0]+.5)*cell_w
        baseline = (shell.entrance[1]-shell.bounds[1]+1-.08)*cell_h
    else:
        center, baseline = width/2, height-.08*cell_h
    # Visible player art is about 1.45 world cells tall. The opening must admit
    # that visual scale even though its authoritative entrance is one cell.
    target_h = max(2, min(round(1.55*cell_h), height-2))
    target_w = max(2, min(round(.75*cell_w), width-2))
    tx0 = max(1, min(width-target_w-1, round(center-target_w/2)))
    ty1 = max(target_h+1, min(height-1, round(baseline)))
    ty0 = ty1-target_h
    return ((left, sx0, sx1, right), (top, sy0, sy1, bottom),
            (0, tx0, tx0+target_w, width), (0, ty0, ty1, height)), (tx0, ty0, target_w, target_h)


@dataclass(frozen=True, slots=True)
class _PaintedBuildingMask:
    """Lazy pointer-only sample of the exact command, without a screen bitmap."""
    command: SpriteCommand
    origin: tuple[int, int]

    def get_at(self, point):
        command = self.command
        px, py = self.origin[0]+point[0], self.origin[1]+point[1]
        x, y = px+.5, py+.5
        x0, y0, x1, y1 = command.bounds
        if not x0 <= x < x1 or not y0 <= y < y1:
            return 0
        # Match pixel_clip's fragment-center admission exactly. Rounding both
        # edges inward would leave painted fractional boundary pixels unclickable.
        if not any(a <= x < c and b <= y < d
                   for a, b, c, d in command.clip_rects):
            return 0
        # GL uses clamped bilinear filtering. Sample that same source alpha,
        # so transparent roof corners never become rectangular click targets.
        u = (x-x0)*command.image_w/(x1-x0)-.5
        v = (y-y0)*command.image_h/(y1-y0)-.5
        ix, iy = floor(u), floor(v)
        fx, fy = u-ix, v-iy
        def alpha(tx, ty):
            tx = max(0, min(command.image_w-1, tx))
            ty = max(0, min(command.image_h-1, ty))
            return command.rgba[(ty*command.image_w+tx)*4+3]
        above = alpha(ix, iy)*(1-fx)+alpha(ix+1, iy)*fx
        below = alpha(ix, iy+1)*(1-fx)+alpha(ix+1, iy+1)*fx
        return int(((1-fy)*above+fy*below)*command.opacity >= 16)


def resource_at_pointer(snapshot, commands, pixel, ground_cell):
    """Resolve a painted plant to its current, already observed root cell.

    A crown can extend across multiple cells. Prioritize items and actors at
    the cursor so a tree cannot make a pile underneath it unreachable.
    """
    if not snapshot.resources:
        return ground_cell
    if (any(row.foot.cell == ground_cell for row in snapshot.objects)
            or any(row.foot.cell == ground_cell and not row.is_viewer for row in snapshot.actors)):
        return ground_cell
    roots = {f'feature:{z}:{x}:{y}:{feature.feature_id}:mature': (x,y,z)
             for (x,y,z), feature in snapshot.resources
             if feature.stage == 'mature' and (x,y,z) in snapshot.current_cells}
    for command in reversed(commands):
        if command.remembered or not command.visual_id.endswith((':base', ':crown')):
            continue
        root = roots.get(command.visual_id.rpartition(':')[0])
        if root is not None and _PaintedBuildingMask(command, (0,0)).get_at(pixel):
            return root
    return ground_cell


def building_hit_regions(buildings, commands, pg, viewport):
    """Use already drawn, sight-clipped pixels for exterior pointer admission.

    Shared shell_at_pointer gives door regions priority. Rectangles accelerate
    the query only; their source alpha and exact sight clips decide the hit.
    This reads no world state and does not create physical collision geometry.
    """
    if len(buildings) > MAX_PREPARED_BUILDINGS:
        raise ValueError('GPU building budget exceeded')
    shells = {'building:'+row.shell.uid: (row.shell, 'body') for row in buildings}
    shells.update({'building-door:'+row.door.uid: (row.shell, 'door')
                   for row in buildings if row.door is not None})
    regions = []
    for command in commands:
        entry = shells.get(command.visual_id)
        if entry is None:
            continue
        shell, kind = entry
        x0, y0, x1, y1 = command.bounds
        rect = pg.Rect(floor(x0), floor(y0), ceil(x1)-floor(x0), ceil(y1)-floor(y0)).clip(viewport)
        if not rect.width or not rect.height:
            continue
        regions.append({'kind': kind, 'rect': rect, 'shell': shell,
            'target': shell.entrance if kind == 'door' else None,
            'mask': _PaintedBuildingMask(command, rect.topleft)})
    return regions


def building_sort_keys(buildings):
    """Keys compatible with worldspace.visual_sort_key's grounded depth plane."""
    result = {}
    for row in buildings:
        left, _top, right, bottom = row.shell.bounds
        # Roofs are physically impassable shells, not foreground characters.
        # Draw them behind living actors regardless of their cell-depth. The
        # existing footprint/door collision authority remains untouched.
        key = (29, bottom+.25, 0., (left+right+1)/2., 29)
        result['building:'+row.shell.uid] = (*key, 'building:'+row.shell.uid)
        # Keep independent door art immediately above its closed shell.
        result['building-door:'+row.shell.door_uid] = (*key, 'building:'+row.shell.uid+'~door')
    return result


def _art(materials, row):
    supplied = getattr(materials, 'building', None)
    return supplied(row) if supplied is not None else load_building_art(materials, row)


def facade_backings(buildings, remembered, ground, camera, limit):
    """Continue the neighboring public material behind pitched roof edges.

    This is a cosmetic matte. No terrain, props, room information or
    weather visibility are requested from underneath a closed roof.
    """
    if not ground or not (buildings or remembered) or limit <= 0:
        return ()
    dry = {c.ground.cell:c for c in ground if c.ground and c.ground.kind != -1}
    if not dry:
        return ()
    result = []
    drawn = set()
    for rows, memory in ((buildings,False),(remembered,True)):
        for row in rows:
            if row.shell.uid in drawn:
                continue
            drawn.add(row.shell.uid)
            adjacent = [dry[cell] for x,y in row.shell.footprint
                        for cell in ((x,y-1),(x+1,y),(x-1,y),(x,y+1)) if cell in dry]
            if not adjacent:
                continue
            # Prefer the appropriate side of the live/memory boundary.
            sample = next((c for c in adjacent if c.remembered==memory),adjacent[0])
            for x,y in row.shell.footprint:
                a,b = camera.to_screen(WorldFoot(x,y))
                bounds = a,b,a+camera.scale,b+camera.scale
                if a>=camera.width_px or b>=camera.height_px or bounds[2]<=0 or bounds[3]<=0:
                    continue
                blend = replace(sample.ground, cell=(x,y), widths=(0.,)*4)
                result.append(replace(sample, visual_id=f'footing:{row.shell.uid}:{x}:{y}',
                    bounds=bounds, clip_rects=(bounds,), ground=blend, sight_mask=None,
                    remembered=memory))
                if len(result)>=limit:
                    return tuple(result)
    return tuple(result)


def building_commands(buildings, camera, materials, *, viewer=None):
    """Project only public exteriors; drawing cannot ask the simulation for data."""
    if len(buildings) > MAX_PREPARED_BUILDINGS:
        raise ValueError('GPU building budget exceeded')
    result = []
    for row in sorted(buildings, key=lambda r: (r.shell.bounds[3], r.shell.bounds[0], r.shell.uid)):
        if camera.center.z != 0:
            continue
        art = _art(materials, row)
        left, top, right, bottom = row.shell.bounds
        x0, y0 = camera.to_screen(WorldFoot(left, top, 0))
        x1, y1 = camera.to_screen(WorldFoot(right+1, bottom+1, 0))
        # A shell's stable silhouette is one object. Project just its occupied
        # spans. A courtyard is still a hole, a private room is still covered.
        clips = []
        for x, y in row.shell.footprint:
            px, py = camera.to_screen(WorldFoot(x, y, 0))
            if px+camera.scale > 0 and py+camera.scale > 0 and px < camera.width_px and py < camera.height_px:
                clips.append((px, py, px+camera.scale, py+camera.scale))
        if not clips:
            continue
        from .interior_clip_index import union_rects
        from .gpu_cover_fade import cover_fade
        local_fade=cover_fade(camera,viewer,(x0,y0,x1,y1),tuple(clips))
        result.append(SpriteCommand('building:'+row.shell.uid, *art.body,
                                    (x0, y0, x1, y1), union_rects(clips),
                                    precipitation_cover=True,**local_fade))
        if row.door is None or art.door is None:
            continue
        rx, ry, rw, rh = art.door_rect
        bounds = (x0+rx*(x1-x0), y0+ry*(y1-y0),
                  x0+(rx+rw)*(x1-x0), y0+(ry+rh)*(y1-y0))
        # A human-sized upright leaf can extend above its physical threshold.
        # Admit it only through occupied shell cells, never a bounding box
        # containing a courtyard or neighboring property. Door state
        # itself was copied only when the exact physical threshold was seen.
        door_clips = tuple(rect for rect in clips if rect[0] < bounds[2]
            and rect[2] > bounds[0] and rect[1] < bounds[3] and rect[3] > bounds[1])
        result.append(SpriteCommand('building-door:'+row.door.uid, *art.door,
            bounds, door_clips))
    return tuple(result)


def load_building_art(materials, row):
    """Fit authored source art once to the GPU's uniform physical-cell scale.

    Surfaces here contain one small static building/door, never a composed world
    frame. Their RGBA bytes share the material service's existing bounded LRU.
    """
    from .visuals import VisualRegistry
    from worldseed.systems.building_variants import building_variant
    from .facade_art import facade_surface, door_surface
    from .topdown_roofs import roof_name

    if materials._visuals is None:
        materials._visuals = VisualRegistry.load_default()
    visuals, pg, shell = materials._visuals, materials.pg, row.shell
    variant = building_variant(shell, variant_id=row.variant_id)
    names = ((variant['id'], variant['asset']) if variant else ()) + (shell.function, 'core:'+shell.function)
    path = None
    for name in names:
        ref = visuals.ref('building_shells', name)
        if ref.paths:
            path = visuals.resolve(ref)
            break
    left, top, right, bottom = shell.bounds
    columns, rows = right-left+1, bottom-top+1
    scale = min(48., BUILDING_TEXTURE_EDGE/max(columns, rows))
    width, height = max(2, round(columns*scale)), max(3, round(rows*scale))
    roof=roof_name(shell,row.variant_id)
    geometry = (BUILDING_FIT_REVISION, path.name if path else roof, shell.function,
                shell.bounds, shell.entrance, shell.footprint, row.door is not None)
    digest = blake2b(repr(geometry).encode('utf-8'), digest_size=12).hexdigest()

    def body_loader():
        surface, door = facade_surface(pg, shell, width, height, path, roof, _fit_building_geometry,
                                       has_leaf=row.door is not None)
        rect=tuple(value/size for value,size in zip(door,(width,height,width,height)))
        return (('gpu:building:'+digest,1,pg.image.tobytes(surface,'RGBA'),width,height),rect)

    body, door_rect = materials._read(('gpu-building', digest), body_loader)
    door_source = None
    if row.door is not None:
        material = 'iron' if shell.function in {'barracks', 'watchtower', 'watchhouse', 'guardhouse', 'fortress'} else 'wood'
        opened = row.door.opened
        def door_loader():
            surf = door_surface(pg, material, opened)
            return (f'gpu:building-door:{material}:{opened}', 2,
                    pg.image.tobytes(surf, 'RGBA'), *surf.get_size())
        door_source = materials._read(('gpu-building-door', material, opened), door_loader)
    return BuildingArt(body, door_source, door_rect)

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
from worldseed.systems.exterior_memory import shell_thresholds
from .gl_worldspace import SpriteCommand, _place_sprite
from .worldspace import WorldFoot

MAX_PREPARED_BUILDINGS = 64
MAX_BUILDING_CELLS = 1024
MAX_BUILDING_EXTENT = 64
BUILDING_TEXTURE_EDGE = 512
BUILDING_FIT_REVISION = 8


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
    other_doors: tuple[PreparedBuildingDoor,...] = ()
    windows_lit: bool = False
    outlets: tuple = ()

    @property
    def doors(self):
        return ((self.door,) if self.door else ()) + self.other_doors

    @classmethod
    def observed(cls,shell,cells,variant_id,doors,*,windows_lit=False):
        ordered = sorted(doors,key=lambda d:(d.uid != shell.door_uid,d.uid))
        # A visible side gate must never stand in for an unseen front door.
        primary = ordered.pop(0) if ordered and ordered[0].uid == shell.door_uid else None
        return cls(shell,frozenset(cells),variant_id,primary,tuple(ordered),windows_lit)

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
        thresholds = dict(shell_thresholds(shell))
        if (len({d.uid for d in self.doors}) != len(self.doors) or
                any(d.cell not in self.visible_cells or thresholds.get(d.cell[:2]) != d.uid
                    for d in self.doors)):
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
    # The building menu routes player shells to the homestead by stable UID.
    shells = {'building:'+row.shell.uid: (row.shell,None) for row in buildings}
    shells.update({'building-door:'+d.uid: (row.shell,d)
                   for row in buildings for d in row.doors})
    regions = []
    for command in commands:
        entry = shells.get(command.visual_id)
        if entry is None:
            continue
        shell, door = entry
        x0, y0, x1, y1 = command.bounds
        rect = pg.Rect(floor(x0), floor(y0), ceil(x1)-floor(x0), ceil(y1)-floor(y0)).clip(viewport)
        if not rect.width or not rect.height:
            continue
        regions.append({'kind': 'door' if door else 'body', 'rect': rect, 'shell': shell,
            'target': door.cell[:2] if door else None,
            'mask': _PaintedBuildingMask(command, rect.topleft)})
    return regions


def building_sort_keys(buildings):
    """Keys compatible with worldspace.visual_sort_key's grounded depth plane."""
    result = {}
    for row in buildings:
        left, _top, right, bottom = row.shell.bounds
        # Actors share this plane. A character brushing a side wall belongs
        # behind it until their feet clear the front of the physical base.
        key = (41, bottom+.94, 0., False, (left+right+1)/2., 29)
        result['building:'+row.shell.uid] = (*key, 'building:'+row.shell.uid)
        # Keep independent door art immediately above its closed shell.
        for door in row.doors:
            result['building-door:'+door.uid] = (*key, 'building:'+row.shell.uid+'~door:'+door.uid)
    return result


def _art(materials, row):
    supplied = getattr(materials, 'building', None)
    return supplied(row) if supplied is not None else load_building_art(materials, row)


def _visible_squares(shell, camera):
    """Project validated surface cells with the same arithmetic as WorldCamera.to_screen."""
    scale = camera.scale
    origin_x = camera.width_px * camera.anchor_x
    origin_y = camera.height_px * camera.anchor_y
    lift = (0-camera.center.z) * camera.elevation_px_per_cell * camera.zoom
    for x, y in shell.footprint:
        a = origin_x + (x-camera.center.x)*scale
        b = origin_y + (y-camera.center.y)*scale - lift
        if a < camera.width_px and b < camera.height_px and a+scale > 0 and b+scale > 0:
            yield x, y, (a, b, a+scale, b+scale)


def facade_backings(buildings, remembered, ground, camera, limit, *, materials=None, mask=None):
    """Continue the neighboring public material behind pitched roof edges.

    This is a cosmetic matte. No terrain, props, room information or
    weather visibility are requested from underneath a closed roof.
    """
    if not ground or not (buildings or remembered) or limit <= 0:
        return ()
    dry = {c.ground.cell:c for c in ground if c.ground and c.ground.kind != -1}
    if not dry:
        return ()
    # A translated ground frame retains the same immutable GroundBlend objects.
    # Recheck every public shell and material choice, keeping only this frame's
    # visible backing tiles. Never cache the admission, clip or sight mask.
    previous = getattr(materials, 'footings', None)
    current = {}
    if previous is not None:
        materials.footings = current
    result = []
    drawn = set()
    # The backing quad already occupies exactly one public cell. Clipping
    # each quad a second time at a half-pixel edge leaves a missing row
    # under transparent eaves on odd-height viewports.
    viewport = ((0.,0.,camera.width_px,camera.height_px),)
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
            for x, y, bounds in _visible_squares(row.shell, camera):
                key = row.shell.uid, x, y, memory
                cached = previous.get(key) if previous else None
                if cached and cached[0] is sample.ground:
                    command = cached[1]
                    if (command.bounds != bounds or command.clip_rects != viewport
                            or command.sight_mask is not mask or command.fade_center != sample.fade_center):
                        command = _place_sprite(command, bounds, viewport, sample.fade_center, mask)
                else:
                    blend = replace(sample.ground, cell=(x,y), widths=(0.,)*4)
                    command = replace(sample, visual_id=f'footing:{row.shell.uid}:{x}:{y}',
                        bounds=bounds, clip_rects=viewport, ground=blend, sight_mask=mask,
                        remembered=memory)
                if previous is not None:
                    current[key] = sample.ground, command
                result.append(command)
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
        clips = [bounds for _, _, bounds in _visible_squares(row.shell, camera)]
        if not clips:
            continue
        from .interior_clip_index import union_rects
        from .gpu_cover_fade import cover_fade
        local_fade=(cover_fade(camera,viewer,(x0,y0,x1,y1),tuple(clips))
                    if viewer and viewer.cell[:2] in row.shell.footprint else {})
        panes = None
        ports = ()
        if row.windows_lit:
            from .window_light import pane_material, window_ports
            panes = SpriteCommand('panes:'+row.shell.uid, *pane_material(materials,row,art.body),
                                  (x0,y0,x1,y1),tuple(clips))
            ports = window_ports(materials,row,panes,camera.scale)
        result.append(SpriteCommand('building:'+row.shell.uid, *art.body,
                                    (x0, y0, x1, y1), union_rects(clips),
                                    precipitation_cover=True,panes=panes,outlets=ports,**local_fade))
        for door in row.doors:
            part=art if door is row.door else _art(materials,replace(row,door=door,other_doors=()))
            if not part.door:
                continue
            rx, ry, rw, rh = part.door_rect
            bounds = (x0+rx*(x1-x0), y0+ry*(y1-y0),
                      x0+(rx+rw)*(x1-x0), y0+(ry+rh)*(y1-y0))
            # A human-sized upright leaf can extend above its physical threshold.
            # Admit it only through occupied shell cells, never a bounding box
            # containing a courtyard or neighboring property. Door state
            # itself was copied only when the exact physical threshold was seen.
            door_clips = tuple(rect for rect in clips if rect[0] < bounds[2]
                and rect[2] > bounds[0] and rect[1] < bounds[3] and rect[3] > bounds[1])
            from .portal_art import OUTWARD
            beams = []
            for cell,mask in row.outlets:
                if cell==door.cell:
                    dx,dy = OUTWARD[mask>>25]
                    beams.append(((bounds[2]-bounds[0])*(.5+.5*dx),
                                  (bounds[3]-bounds[1])*(.5+.5*dy),camera.scale,mask))
            result.append(SpriteCommand('building-door:'+door.uid, *part.door,
                bounds, door_clips, outlets=tuple(beams)))
    return tuple(result)


def load_building_art(materials, row):
    """Compose an exterior only when the physical silhouette or its style changes."""
    from .modular_facade import paint
    from .portal_art import door_layout, door_source, portal_material, FRAMES

    pg, shell = materials.pg, row.shell
    left, top, right, bottom = shell.bounds
    columns, rows = right-left+1, bottom-top+1
    scale = min(48., BUILDING_TEXTURE_EDGE/max(columns, rows))
    width, height = max(2, round(columns*scale)), max(3, round(rows*scale))
    geometry = (BUILDING_FIT_REVISION, shell.uid, shell.function, shell.bounds,
                shell.footprint, shell_thresholds(shell), shell.building_form, row.variant_id)
    digest = blake2b(repr(geometry).encode('utf-8'), digest_size=12).hexdigest()

    def body_loader():
        surface = paint(pg,shell,width,height,row.variant_id)
        return ('gpu:building:'+digest,BUILDING_FIT_REVISION,pg.image.tobytes(surface,'RGBA'),width,height)

    body = materials._read(('gpu-building', digest), body_loader)
    source = None
    if row.door:
        source = door_source(materials,portal_material(shell,row.door.cell[:2]),FRAMES if row.door.opened else 0)
    rect = door_layout(shell,row.door.cell[:2] if row.door else shell.entrance)
    return BuildingArt(body, source, rect)

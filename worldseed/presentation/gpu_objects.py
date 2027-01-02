"""Detached, bounded live-object art for the primary GPU scene.

Capture reads prepared local state only. The caller supplies the exact cells
admitted by sight, floor and privacy authority; discovery memory never admits
live objects. These records carry no inventory contents, owner names or locks,
and create neither gameplay targets nor collision.
"""
from __future__ import annotations

from functools import lru_cache

from dataclasses import dataclass, replace
from types import SimpleNamespace

from worldseed.core.coords import WorldPos
from worldseed.systems.workshop_fire import HEATED, outdoor
from worldseed.systems.state import pos_key
from .crop_art import art_variant, crop_source, CROPS, FIRST_STAGE, TILE_SCALE as CROP_SCALE
from .worldspace import VisualLayer, WorldFoot, WorldVisualInstance
from .ground_props import CACHE_NAMES, PROFILES, source as prop_source

MAX_OBJECT_VIEW_CELLS = 8192
# A planted cell contributes a tilled ground plate and an independently
# animated crop. Keep the admission limit independent of the small LRU.
MAX_PREPARED_OBJECTS = 2 * MAX_OBJECT_VIEW_CELLS


def gpu_resource_style(content_id, definition=None, visuals=None):
    """Human-relative GPU art sizes, independent of harvest/collision authority.

    The legacy catalog includes illustrative cache icons rather than measured
    object sizes. Preserve its atlas metadata while fitting loose materials
    below knee height and vegetation by its existing content tags. A mod may
    supply explicit ``gpu_width`` / ``gpu_height`` art dimensions.
    """
    if visuals is None:
        from .visuals import VisualRegistry
        visuals = VisualRegistry.load_default()
    style = dict(visuals.resource_style(content_id))
    tags = set(getattr(definition, 'tags', ()))
    if 'tree' in tags:
        width, height = (1.05, 2.8) if 'conifer' in tags else (1.15, 2.45)
    elif 'natural_container' in tags:
        width, height = (.90, .65) if 'rock_cache' not in tags else (.75, .48)
    elif 'branch' in tags:
        width, height = .72, .48
    elif 'rock' in tags or 'stone' in tags:
        width, height = ((.95, 1.05) if getattr(definition, 'blocks_movement', False)
                         else (.46, .38))
    elif 'bush' in tags:
        width, height = .85, 1.05
    elif 'mushroom' in tags or 'bait' in tags:
        width, height = .55, .38
    elif 'grain' in tags or 'wetland' in tags:
        width, height = .78, 1.0
    elif 'soil' in tags or 'clay' in tags:
        width, height = .85, .28
    else:
        width, height = .70, .66
    if content_id in PROFILES:
        width,height = PROFILES[content_id][:2]
    style['width'] = style.get('gpu_width', width)
    style['height'] = style.get('gpu_height', height)
    return style


def object_foot(kind,content_id,cell):
    """Keep the resource foot fixed when its vessel becomes persistent."""
    x,y,z=cell
    offset=.5 if kind=='carcass' else .999
    if kind in ('structure','container') and CACHE_NAMES.get(content_id,content_id) in PROFILES:
        offset=.95
    return WorldFoot(x+.5,y+offset,z)


def object_geometry(kind, *, ground=False, content_id='', tags=()):
    """Shared live/last-seen art geometry; never a physical collider."""
    if kind == 'roof': return 1., 1., VisualLayer.OVERHEAD
    if kind == 'structure' and content_id == 'core:port_skiff':
        return 2.05, 2., VisualLayer.LOW_DETAIL
    if ground: return 1., 1., VisualLayer.LOW_DETAIL
    if kind in ('structure','container') and CACHE_NAMES.get(content_id,content_id) in PROFILES:
        return *PROFILES[CACHE_NAMES.get(content_id,content_id)][:2],VisualLayer.GROUNDED
    if kind=='settlement_piece':
        from .civic_art import SIZES
        if content_id in SIZES:
            return *SIZES[content_id], VisualLayer.GROUNDED
        if 'well' in tags: return 1.3,1.55,VisualLayer.GROUNDED
        if 'trade_sign' in tags: return .95,1.45,VisualLayer.GROUNDED
        if 'barrel' in tags: return .85,.98,VisualLayer.GROUNDED
        if 'chopping_block' in tags: return 1.08,1.08,VisualLayer.GROUNDED
    if kind=='structure':
        base=content_id.removeprefix('core:')
        if base in ('loom','forge','bakery_oven','tanning_frame','drying_rack','smoke_rack'):
            return 1.35,1.5,VisualLayer.GROUNDED
        if base in ('workbench','herbalist_table','masonry_bench','butcher_table','bed'):
            return 1.45,1.08,VisualLayer.GROUNDED
        if base in ('wood_chest','wood_storage_box','storage_basket'):
            return .93,.65,VisualLayer.GROUNDED
    width, height = {
        'pile': (.45, .30), 'crop': (CROP_SCALE, CROP_SCALE),
        'container': (.80, .62), 'carcass': (1., .55),
        'noticeboard': (1.30, 1.20),
        'sign': (.65, .24), 'home': (.65, .24),
        'settlement_piece': (.95, 1.),
    }.get(kind, (1.1, 1.1))
    return width, height, VisualLayer.GROUNDED


@dataclass(frozen=True, slots=True)
class PreparedObject:
    uid: str
    kind: str
    content_id: str
    foot: WorldFoot
    width: float = 1.25
    height: float = 1.25
    layer: VisualLayer = VisualLayer.GROUNDED
    variant: int = 0
    category: str = ''
    material: str = ''
    tags: tuple[str, ...] = ()
    damped: bool = False
    fuel: int | None = None
    wet: bool = False

    def __post_init__(self):
        if (not self.uid or not self.kind or not self.content_id
                or not isinstance(self.foot, WorldFoot)
                or not isinstance(self.tags, tuple)
                or type(self.variant) is not int):
            raise ValueError('detached explicit object identity required')
        # Reuse the renderer's finite geometry validation; never physical cells.
        self.instance()

    def instance(self):
        return WorldVisualInstance('object:'+self.uid, self.content_id, self.foot,
            self.width, self.height, self.height, self.layer)


def _bounds(camera):
    from .gpu_scene_bridge import cell_bounds
    return cell_bounds(camera)


def capture_roofs(sim, camera, visible_cells):
    """Copy opaque public roof art without admitting any underlying cell.

    ``visible_cells`` is the bounded viewport's exact currently visible xyz
    tuples. The live producer keeps these separate from floor/prop admission.
    """
    if len(visible_cells) > MAX_OBJECT_VIEW_CELLS:
        raise ValueError('GPU roof sight exceeds bounded cell budget')
    left, top, right, bottom = _bounds(camera)
    rows = []
    for x, y, z in sorted(visible_cells, key=lambda c: (c[2], c[1], c[0])):
        if z != camera.center.z or not (left <= x < right and top <= y < bottom):
            continue
        roof = sim.state.roofs.get(pos_key(x, y, z))
        if roof is None or roof.condition <= 0:
            continue
        if len(rows) >= MAX_PREPARED_OBJECTS:
            raise ValueError('GPU prepared roof budget exceeded')
        rows.append(PreparedObject(f'roof:{z}:{x}:{y}', 'roof', str(roof.structure_id),
                    WorldFoot(x+.5, y+.999, z), 1., 1., VisualLayer.OVERHEAD))
    return tuple(rows)


def _civic_variant(physical, piece_id, cell):
    from worldseed.systems.settlement_regions import civic_variant
    return civic_variant(physical, piece_id, *cell[:2])


@lru_cache(maxsize=2048, typed=True)
def _settlement_piece(slot, token, cell, piece_id, width, height, layer, variant, category, material, tags):
    """Reuse detached art only after live admission and geometry lookup."""
    return PreparedObject(f'piece:{slot}:{token}', 'settlement_piece', piece_id,
                          object_foot('settlement_piece', piece_id, cell),
                          width, height, layer, variant, category, material, tags)


def capture_objects(sim, current_cells, camera):
    """Copy authorized resident props with exact cell and local bucket reads.

    No fallback scans are permitted when an optional collection lacks its
    simulation-maintained spatial index. Player roofs are included only when
    the caller separately admits their public exterior cells. Roofed contents
    are always suppressed by this producer as an additional privacy guard.
    """
    if len(current_cells) > MAX_OBJECT_VIEW_CELLS:
        raise ValueError('GPU object sight exceeds bounded cell budget')
    left, top, right, bottom = _bounds(camera)
    z = camera.center.z
    admitted = frozenset(cell for cell in current_cells
                        if cell[2] == z and left <= cell[0] < right and top <= cell[1] < bottom)
    rows = []
    public_cells = set(admitted)
    ships = getattr(getattr(sim, "economy", None), "passing_ships", {}) if z == 0 else {}

    def add(row):
        if len(rows) >= MAX_PREPARED_OBJECTS:
            raise ValueError('GPU prepared object budget exceeded')
        rows.append(row)

    def placed(kind, content, cell, *, uid=None, **kwargs):
        x, y, rz = cell
        width, height, layer = object_geometry(kind,content_id=str(content),tags=kwargs.get('tags',()),
            ground=kwargs.get('layer') is VisualLayer.LOW_DETAIL)
        if kind == 'carcass':
            from .animal_models import animal_size, carcass_look
            if look:=carcass_look(content):
                width, height = animal_size(look)
        kwargs.update(width=width, height=height, layer=layer)
        add(PreparedObject(uid or f'{kind}:{rz}:{x}:{y}', kind, str(content),
                           object_foot(kind,content,cell), **kwargs))

    for cell in sorted(admitted, key=lambda c: (c[2], c[1], c[0])):
        token = pos_key(*cell)
        roof = sim.state.roofs.get(token)
        if roof is not None and roof.condition > 0:
            placed('roof', roof.structure_id, cell, width=1., height=1., layer=VisualLayer.OVERHEAD)
            public_cells.discard(cell)
            continue
        if z == 0:
            physical = sim.settlement_physicalization.cell_at(WorldPos(*cell))
            if physical is not None:
                # An admitted public shell exterior never authorizes room props.
                closed = bool(physical.room_id or physical.roof_piece_id)
                for slot in ('ground_piece_id', 'structure_piece_id', 'fixture_piece_id'):
                    if closed and (slot != 'structure_piece_id'
                            or physical.structure_piece_role in {'partition', 'interior_door'}):
                        continue
                    piece_id = getattr(physical, slot)
                    piece = sim.registry.settlement_pieces.get(piece_id)
                    if piece is None:
                        continue
                    ground = piece.category in {'floor', 'road'} or piece.layer == 'ground'
                    tags = tuple(sorted(set(piece.tags) | set(piece.room_tags)))
                    if slot == "ground_piece_id" and getattr(physical,"crossing_kind","") == "bridge":
                        if physical.crossing_blocked or physical.crossing_condition <= 10:
                            continue
                        tags += ("bridge_deck",)
                    width, height, layer = object_geometry(
                        'settlement_piece', ground=ground, content_id=piece_id, tags=tags)
                    obj = _settlement_piece(slot, token, cell, piece_id, width, height, layer,
                                            _civic_variant(physical, piece_id, cell),
                                            piece.category, piece.material, tags)
                    if piece_id in HEATED and not outdoor(sim, physical, piece_id):
                        obj = replace(obj, damped=True)
                    add(obj)
                if closed:
                    public_cells.discard(cell)
                    continue
        structure = sim.state.structures.get(token)
        if structure is not None and structure.condition > 0:
            definition = sim.registry.structures.get(structure.structure_id)
            tags = tuple(getattr(definition, 'tags', ()))
            ground = bool(set(tags) & {'floor', 'bridge'})
            damped = 'fire' in tags and sim.building.damped_station(structure, sim.clock.minute)
            fuel = None
            wet = False
            if 'fire' in tags:
                from worldseed.systems.hearth import remaining, EMBERS
                fuel = max(-EMBERS,remaining(structure,sim.clock.minute))
                wet = damped and (fuel>0 or sim.building.wet_station(structure,sim.clock.minute))
            placed('structure', structure.structure_id, cell, damped=damped,fuel=fuel,wet=wet,
                    width=1. if ground else 1.25, height=1. if ground else 1.25,
                    layer=VisualLayer.LOW_DETAIL if ground else VisualLayer.GROUNDED)
        elif structure is None and cell in ships:
            placed('structure', 'core:port_skiff', cell, uid=ships[cell])
        container = sim.state.containers.get(token)
        if (container is not None and container.condition > 0
                and not container.interior_space_id and structure is None):
            # Only the vessel's external art identity is copied, never goods.
            placed('container', container.source_id or 'core:wood_chest', cell,
                uid='container:'+container.uid, category=str(container.profile_id),
                width=1.15, height=.95)
        pile = sim.state.ground_piles.get(token)
        if pile is not None and pile.items:
            # One visible item is enough to communicate a loose pile. Preserve
            # insertion order without sorting/copying a potentially huge stash.
            first = next((item for item, amount in pile.items.items() if amount > 0), None)
            if first is not None:
                placed('pile', first, cell, width=.7, height=.6)
        channel = getattr(sim.state, "channels", {}).get(token)
        if channel and not structure and not container:
            from worldseed.systems.irrigation import variant
            placed("channel", "core:channel", cell, layer=VisualLayer.LOW_DETAIL,
                   variant=variant(sim.state.channels, channel))
        crop = sim.state.crops.get(token)
        if crop is not None and crop.health > 0:
            placed('crop', crop.crop_id, cell, variant=art_variant(sim.registry, crop))

    for uid, point in getattr(sim.settlement_physicalization, 'board_points', {}).items():
        cell = (point.x,point.y,point.z)
        if cell in public_cells:
            town = sim.state.settlements.get(uid)
            if town and town.population > 0:
                placed('noticeboard', 'core:market_notices', cell, uid='noticeboard:'+uid)

    # UID-keyed records cannot be found with a tile .get. The prepared spatial
    # maps are the only supported source; plain test dictionaries fail closed.
    hunt_skill = max(sim.player_skill('hunting'), sim.player_skill('survival'))
    for collection, kind in (('carcasses', 'carcass'), ('animal_signs', 'sign'), ('animal_homes', 'home')):
        query = getattr(getattr(sim.state, collection), 'near_rect', None)
        if not callable(query):
            continue
        for value in query(left, top, right-1, bottom-1, z):
            cell = (value.x, value.y, value.z)
            if cell not in public_cells:
                continue
            roof = sim.state.roofs.get(pos_key(*cell))
            if roof is not None and roof.condition > 0:
                continue
            if kind == 'home' and not value.discovered:
                continue
            if kind == 'sign' and value.strength+hunt_skill*8 < 52:
                continue
            content = value.kind if kind in {'home', 'sign'} else value.species_id
            placed(kind, content, cell, uid=kind+':'+value.uid,
                width=.75 if kind != 'carcass' else 1.,
                height=.3 if kind != 'carcass' else .55)
    return tuple(rows)


def object_instances(objects):
    if len(objects) > MAX_PREPARED_OBJECTS:
        raise ValueError('GPU prepared object budget exceeded')
    if any(not isinstance(row, PreparedObject) for row in objects):
        raise ValueError('GPU object projection needs detached rows')
    return tuple(row.instance() for row in objects)


def _visuals(materials):
    from .visuals import VisualRegistry
    catalog = getattr(materials, '_visuals', None)
    if catalog is None:
        catalog = VisualRegistry.load_default()
        # Production caches the immutable catalog; lightweight test services
        # need only their asset method and may use slots.
        if hasattr(materials, '_visuals'):
            materials._visuals = catalog
    return catalog


def _piece(row):
    return SimpleNamespace(id=row.content_id, category=row.category, material=row.material,
                           tags=row.tags, room_tags=(), layer='ground' if row.layer is VisualLayer.LOW_DETAIL else 'structure')


def object_source(materials, row):
    """Resolve existing game artwork without any simulation reference."""
    if row.kind in ('structure','container'):
        prop=prop_source(materials,row.content_id,row.foot.cell)
        if prop is not None:
            return prop
    visuals = _visuals(materials)
    if row.kind == 'settlement_piece':
        if hasattr(materials,'pg') and hasattr(materials,'_read'):
            from .road_edges import soft_ground, surface as road_surface
            if soft_ground(row):
                def road():
                    image = road_surface(materials.pg,visuals,row.content_id,row.material,row.tags,row.variant,row.category)
                    return (f'gpu:road:{row.content_id}:{row.variant}',1,
                            materials.pg.image.tobytes(image,'RGBA'),64,64)
                return materials._read(('road',row.content_id,row.variant),road)
            if row.content_id == 'core:dev43_plowed_soil_piece':
                from .surface_margins import bed
                def soil():
                    image = bed(materials.pg,row.variant)
                    return (f'gpu:furrows:{row.variant}',1,materials.pg.image.tobytes(image,'RGBA'),64,64)
                return materials._read(('furrows',row.variant),soil)
            from .civic_art import SIZES, civic_surface
            if row.content_id in SIZES:
                def draw_civic():
                    surface=civic_surface(materials.pg,row.content_id,row.variant)
                    return (f'gpu:civic:{row.content_id}:{row.variant}',1,
                            materials.pg.image.tobytes(surface,'RGBA'),*surface.get_size())
                return materials._read(('civic',row.content_id,row.variant),draw_civic)
            from .yard_art import is_rail, fence, yard_surface
            if is_rail(row) or {'trade_sign','well','barrel','chopping_block'}.intersection(row.tags):
                def draw_yard():
                    pg=materials.pg
                    surface=(fence(pg,row.variant,'gate' in row.tags) if is_rail(row)
                             else yard_surface(pg,row.tags))
                    return (f'gpu:yard:{row.content_id}:{row.variant}',2,
                            pg.image.tobytes(surface,'RGBA'),*surface.get_size())
                return materials._read(('yard',row.content_id,row.variant),draw_yard)
            if row.layer is not VisualLayer.LOW_DETAIL:
                from .fixture_art import fixture_source
                fixture=fixture_source(materials,visuals,row.content_id)
                if fixture is not None:
                    return fixture
        # Share authored legacy fixture art and pure yard drawing. The tiny
        # source surface is one static prop, never a composed world frame.
        from worldseed.ui.pygame_terminal import PygameTerminal
        piece = _piece(row)
        yard_tags = {'clutter', 'yard', 'trade_sign', 'well', 'woodpile', 'ore_pile',
                     'coal_bin', 'haystack', 'grain_sacks', 'barrel', 'smoke_rack', 'chopping_block'}
        if (yard_tags.intersection(row.tags) and hasattr(materials, 'pg')
                and hasattr(materials, '_read')):
            def load():
                pg = materials.pg
                surface = pg.Surface((96, 96), pg.SRCALPHA)
                painter = SimpleNamespace(pg=pg, screen=surface)
                if PygameTerminal._draw_settlement_yard_piece(painter, piece, surface.get_rect()):
                    return ('gpu:yard:'+row.content_id, 1, pg.image.tobytes(surface, 'RGBA'), 96, 96)
                return None
            yard = materials._read(('gpu-yard', row.content_id), load)
            if yard is not None:
                return yard
        resolver = SimpleNamespace(_visuals=visuals)
        path = (visuals.settlement_material_path(row.category, row.material, row.tags, row.content_id)
                or PygameTerminal._settlement_piece_sprite_path(resolver, piece))
    elif (row.kind == 'structure' and row.damped and hasattr(materials,'pg')
          and row.content_id in ('core:campfire','core:bakery_oven')):
        from .weather_art import cold_station
        def load_cold():
            surface = cold_station(materials.pg, row.content_id)
            return ('gpu:cold:'+row.content_id, 1, materials.pg.image.tobytes(surface,'RGBA'), 48, 48)
        return materials._read(('cold',row.content_id), load_cold)
    elif row.kind == 'noticeboard':
        path = visuals.special('market_notices')
    elif row.kind in {'structure', 'roof'}:
        if row.kind=='structure' and row.layer is not VisualLayer.LOW_DETAIL:
            from .fixture_art import fixture_source
            fixture=fixture_source(materials,visuals,row.content_id)
            if fixture is not None:
                return fixture
        path = visuals.resolve(visuals.ref('structures', row.content_id))
    elif row.kind == 'container':
        path = (visuals.resolve(visuals.ref('containers', row.category))
                or visuals.resolve(visuals.ref('structures', row.content_id)))
    elif row.kind == 'channel':
        if hasattr(materials, '_read') and hasattr(materials, 'pg'):
            from .channel_art import source
            return source(materials, row.variant)
        return None
    elif row.kind == 'crop':
        if (FIRST_STAGE <= row.variant < FIRST_STAGE + 5 and row.content_id in CROPS
                and hasattr(materials, '_read') and hasattr(materials, 'pg')):
            return crop_source(materials, row)
        path = visuals.field_path(row.content_id, row.foot.cell, crop_stage=row.variant)
    elif row.kind in {'pile', 'carcass'}:
        if row.kind=='carcass' and hasattr(materials,'character'):
            from .animal_models import carcass_look
            if look:=carcass_look(row.content_id):
                return materials.character(look)
        table = {'pile': 'items', 'carcass': 'species'}[row.kind]
        path = visuals.resolve(visuals.ref(table, row.content_id), row.variant)
    elif row.kind in {'sign', 'home'}:
        return _marker_source(materials, row)
    else:
        return None
    path = path or visuals.special('unknown')
    return materials.asset(path) if path is not None else None


def _marker_source(materials, row):
    if not hasattr(materials, 'pg') or not hasattr(materials, '_read'):
        return None
    def load():
        pg = materials.pg
        surface = pg.Surface((64, 32), pg.SRCALPHA)
        if row.kind == 'home':
            pg.draw.ellipse(surface, (24, 20, 17), (7, 10, 50, 18))
            pg.draw.arc(surface, (103, 82, 58), (4, 2, 56, 28), 0., 3.14159, 4)
        else:
            color = (145, 55, 47) if row.content_id == 'blood' else (174, 145, 99)
            pg.draw.ellipse(surface, color, (5, 5, 20, 8))
            pg.draw.ellipse(surface, color, (32, 16, 20, 8))
        return ('gpu:'+row.kind+':'+row.content_id, 1, pg.image.tobytes(surface, 'RGBA'), 64, 32)
    return materials._read(('gpu-marker', row.kind, row.content_id), load)


def resource_source(materials, instance):
    """Non-layered resource art, including the existing natural-cache atlas."""
    visuals = _visuals(materials)
    path = visuals.field_path(instance.content_id, instance.foot.cell)
    if path is not None:
        return materials.asset(path)
    prop=prop_source(materials,instance.content_id,instance.foot.cell)
    if prop is not None:
        return prop
    x, y, _z = instance.foot.cell
    variant = ((x*73856093) ^ (y*19349663)) & 0x7fffffff
    style = visuals.resource_style(instance.content_id)
    atlas = visuals.resource_atlas_path(instance.content_id)
    if atlas is not None and hasattr(materials, 'pg') and hasattr(materials, '_read'):
        columns, size, row = (int(style.get('atlas_columns', 1)), int(style.get('atlas_frame', 128)), int(style.get('atlas_row', 0)))
        if not (1 <= columns <= 64 and 1 <= size <= 512 and 0 <= row < 64):
            raise ValueError('resource atlas exceeds bounded art metadata')
        variant %= min(columns, max(1, int(style.get('variants', columns))))
        def load():
            pg = materials.pg
            source = pg.image.load(str(atlas))
            rect = pg.Rect(variant*size, row*size, size, size)
            if not source.get_rect().contains(rect):
                raise ValueError('resource atlas frame outside source image')
            surface = source.subsurface(rect)
            return (f'gpu:resource:{instance.content_id}:{variant}', 1,
                    pg.image.tobytes(surface, 'RGBA'), size, size)
        return materials._read(('gpu-resource', instance.content_id, variant), load)
    path = visuals.resolve(visuals.ref('resources', instance.content_id), variant) or visuals.special('unknown')
    return materials.asset(path) if path is not None else None

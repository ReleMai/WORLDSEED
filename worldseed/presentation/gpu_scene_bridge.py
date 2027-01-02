"""GPU-first outdoor scene adapter: prepared terrain and explicit authorized actors.

Never generates chunks, mutates world state, creates hitboxes or uses a lifetime
exploration scan. The owning simulation supplies already-prepared tile/resource
views and LOS membership. The live-game producer remains responsible for every
visibility and gameplay decision; this module projects frozen visual rows.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import blake2b
from math import floor,ceil
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .gl_worldspace import MAX_COMMANDS, SpriteCommand
from .worldspace import WorldCamera, WorldFoot, VisualLayer, WorldVisualInstance, project_scene, visual_sort_key, SceneVisibility, LocalCoverFade
from .worldspace_adapter import (MAX_PREPARED_ACTORS, PREVIEW_CROWN_PROFILES, PreparedActor,
                                 prepare_worldspace_instances)
from .tree_art import layer_png
from .woodland import layer_surface, material_key

MAX_GROUND_CELLS=8192
# Several hundred small civilian poses, fittings and facade parts can share
# a street view. A separate byte ceiling also bounds modded large paintings.
MAX_MATERIALS=384
MAX_SOURCE_BYTES=128*1024*1024
ASSET_BASE=Path(__file__).resolve().parents[1]/'assets'/'sprites'


def cell_bounds(camera:WorldCamera):
    corner0=camera.to_world(0,0,ground_z=camera.center.z)
    corner1=camera.to_world(camera.width_px,camera.height_px,ground_z=camera.center.z)
    left,top=floor(corner0.x),floor(corner0.y)
    right,bottom=ceil(corner1.x),ceil(corner1.y)
    if not 0 < (right-left)*(bottom-top) <= MAX_GROUND_CELLS:
        raise ValueError('GPU visual viewport exceeds bounded world-cell budget')
    return left,top,right,bottom


@lru_cache(maxsize=1)
def _terrain_visuals():
    from .visuals import VisualRegistry
    return VisualRegistry.load_default()


@lru_cache(maxsize=128)
def _terrain_path(content_id: str, variant: int, visuals=None):
    """Resolve one exact namespaced material from the existing art catalog.

    The visual service is immutable during a render session. The bounded cache
    avoids filesystem checks per cell while retaining the catalog's current
    contextual water/cave assets rather than guessing their filenames.
    """
    catalog=visuals if visuals is not None else _terrain_visuals()
    path=catalog.resolve(catalog.ref('terrain',content_id),variant)
    if path is not None and path.is_file():return path
    # Compatibility for an unmapped core asset only. A mod namespace may never
    # accidentally select a similarly named core file.
    if content_id.startswith('core:'):
        kind=content_id[5:]
        if kind and kind.replace('_','').isalnum():
            candidate=ASSET_BASE/'terrain'/f'{kind}_hd_v{variant%10:02d}.png'
            if candidate.is_file():return candidate
            standard=ASSET_BASE/'terrain'/f'{kind}.png'
            if standard.is_file():return standard
    return None


def terrain_source(terrain_id:str,x:int,y:int,*,terrain_defs=None,visuals=None):
    """Resolve admitted ground art; missing art never invents forest terrain.

    New ground definitions inherit an existing material from their physical
    tags. Hard features need explicit artwork and retain an unknown marker if
    absent. This chooses presentation only and never changes the terrain ID.
    """
    # Stable coordinates, no Python randomized hash().
    variant=((x*73856093)^(y*19349663))%10
    exact=_terrain_path(terrain_id,variant,visuals)
    if exact is not None:return exact
    definition=terrain_defs.get(terrain_id) if terrain_defs is not None else None
    tags=set(getattr(definition,'tags',()))
    material=None
    if tags.intersection(('surface','underground')) and not tags.intersection(('shaft','ore','loot')):
        if 'water' in tags:
            depth='shallow' if 'shallow' in tags else 'deep'
            family='ocean' if 'saltwater' in tags else 'estuary' if 'brackish' in tags else 'lake'
            material=f'core:{family}_{depth}'
        elif 'underground' in tags:
            material='core:cave_wall' if 'rock' in tags and not getattr(definition,'passable',True) else 'core:cave_floor'
        elif 'wetland' in tags:material='core:wetland'
        elif 'rock' in tags:material='core:rock'
        elif 'sand' in tags:material='core:sand'
        else:material='core:grass'
    if material is not None:
        fallback=_terrain_path(material,variant,visuals)
        if fallback is not None:return fallback
    catalog=visuals if visuals is not None else _terrain_visuals()
    return catalog.special('unknown') or ASSET_BASE/'special'/'unknown.png'


class GpuMaterialSource:
    """Immutable source RGBA textures reused by all GPU tile instances."""
    def __init__(self,pg,max_entries=MAX_MATERIALS,*,visuals=None):
        if type(max_entries) is not int or not 12<=max_entries<=MAX_MATERIALS:
            raise ValueError('invalid asset source cache budget')
        self.pg=pg;self.limit=max_entries;self._cache=OrderedDict()
        self._source_bytes=0
        self._visuals=visuals
        self.ground_frame = None
        self.memory_frame = self.ground_tiles = None
        self.footings = {}
        self.object_layers = {}
        self.flame_pins = OrderedDict()
        self.eye_pins = OrderedDict()

    def ground_detail(self, name):
        def load():
            from .field_art import relief
            return (f'ground-detail:{name}', 3, relief(self.pg,name), 320, 320)
        return self._read(('ground-detail', name), load)

    @staticmethod
    def _byte_size(row):
        if row is None:
            return 0
        return len(row.rgba if hasattr(row, 'rgba') else row[2])

    def _read(self,key,load):
        old=self._cache.get(key)
        if old is not None:
            self._cache.move_to_end(key);return old
        row=load()
        size=self._byte_size(row)
        if size > MAX_SOURCE_BYTES:
            return row
        while len(self._cache)>=self.limit or self._source_bytes + size > MAX_SOURCE_BYTES:
            _, evicted = self._cache.popitem(last=False)
            if evicted:
                self._source_bytes -= self._byte_size(evicted)
        self._source_bytes += size
        self._cache[key]=row
        return row

    def asset(self,path:Path,*,indoor_copy=False):
        name=str(path)
        def loader():
            # Avoid decoding megapixel paintings on the first frame of entry.
            if indoor_copy or {'interiors','containers'} & set(Path(name).parts):
                from .interior_textures import packed_pixels, scaled_pixels
                pixels = packed_pixels(Path(name))
                if pixels is None:
                    pixels = scaled_pixels(self.pg, self.pg.image.load(name))
                return (f'indoor:{name}' if indoor_copy else f'asset:{name}',1,*pixels)
            surf=self.pg.image.load(name)
            return (f'asset:{name}',1,self.pg.image.tobytes(surf,'RGBA'),*surf.get_size())
        return self._read(('indoor' if indoor_copy else 'file',name),loader)

    def tree(self,species,layer,season):
        from io import BytesIO
        s=season if layer=='crown' else 'summer'
        def loader():
            if ':' in species:
                surf=layer_surface(self.pg, species, layer, s)
            elif species in ('birch', 'willow'):
                from .river_trees import tree_layer
                surf=tree_layer(self.pg, species, layer, s)
            else:
                surf=self.pg.image.load(BytesIO(layer_png(species,layer,s)),f'{species}_{layer}.png')
            return (f'worldspace:{species}:{layer}:{s}',1,self.pg.image.tobytes(surf,'RGBA'),*surf.get_size())
        return self._read(('tree',species,layer,s),loader)

    def player(self):
        if self.pg is not None:
            from .character_models import custom_look
            from worldseed.systems.appearance import default_appearance
            return self.character(custom_look("male",default_appearance()))
        return self.asset(ASSET_BASE/'characters'/'dev20_00.png')

    def character(self, look):
        from .character_models import model_with_flame
        from .animal_models import AnimalLook, animal_surface
        from .caravan_art import CaravanLook, caravan_surface
        def load():
            wick = None
            if isinstance(look,CaravanLook):
                surface=caravan_surface(self.pg,look)
            elif isinstance(look, AnimalLook):
                surface=animal_surface(self.pg, look)
            else:
                surface, wick = model_with_flame(self.pg, look)
            rgba = self.pg.image.tobytes(surface, 'RGBA')
            key = blake2b(rgba, digest_size=16).hexdigest()
            if isinstance(look,AnimalLook):
                from .animal_models import eye_marks
                if eyes := eye_marks(look):
                    self.eye_pins['character:'+key] = eyes
                    if len(self.eye_pins)>self.limit:
                        self.eye_pins.popitem(last=False)
            if wick:
                self.flame_pins['character:'+key] = wick
                if len(self.flame_pins) > self.limit:
                    self.flame_pins.popitem(last=False)
            return ('character:' + key, 1, rgba, *surface.get_size())
        return self._read(('character', look), load)

    def actor(self,content_id:str):
        """Resolve stable actor content IDs through the existing visual catalog.

        The catalog may be injected for mod content. Unknown species use its
        existing procedural-species fallback; no gameplay entity is invented.
        """
        if content_id=='core:player':return self.player()
        if self._visuals is None:
            from .visuals import VisualRegistry
            self._visuals=VisualRegistry.load_default()
        visuals=self._visuals
        variant=int.from_bytes(blake2b(content_id.encode('utf-8'),digest_size=4).digest(),'big')
        if content_id in ('core:npc','core:npc:male','core:npc:female'):
            sex=content_id.rsplit(':',1)[1] if content_id.count(':')==2 else None
            if self.pg is not None:
                from .character_models import custom_look
                from worldseed.systems.appearance import default_appearance
                return self.character(custom_look(sex or "male", default_appearance(variant)))
            # A catalog-only probe has no graphics backend to pose a model.
            paths=visuals.npc_paths(sex)
            path=paths[variant%len(paths)] if paths else visuals.special('unknown')
        else:
            ref=visuals.ref('species',content_id)
            path=visuals.resolve(ref,variant)
            if path is None:
                paths=visuals.procedural_species_paths()
                path=paths[variant%len(paths)] if paths else visuals.special('unknown')
        return self.asset(path) if path is not None else None


def actor_material(materials, look, content_id):
    """Live humans supply a model. Keep catalog providers for static previews."""
    if look is not None and hasattr(materials, 'character'):
        return materials.character(look)
    return materials.player() if content_id == 'core:player' else materials.actor(content_id)


@dataclass(frozen=True,slots=True)
class GPUPreparedFrame:
    ground: tuple[SpriteCommand,...]
    scenery: tuple[SpriteCommand,...]
    resources: int
    visible_ground_cells: int

    @property
    def commands(self):
        return (*self.ground,*self.scenery)


def _joined_layer(materials, objects, cells, rails, walls, roads, live):
    """Keep one detached neighborhood per pass. No actors, world or screen coordinates."""
    from .curtain_walls import join_walls
    from .gpu_objects import object_instances
    from .road_edges import join_roads
    from .yard_art import join_rails

    cache = getattr(materials, 'object_layers', None)
    if cache is not None:
        # The memory pass has a distinct set of authorized neighbors.
        key = (tuple(objects), cells, frozenset(rails), frozenset(walls), dict(roads))
        prior = cache.get(live)
        if prior is not None and prior[0] == key:
            return prior[1]
    joined = join_rails(objects, cells, rails)
    joined = join_walls(joined, cells, walls)
    joined = join_roads(joined, roads)
    props = tuple(row for row in joined if row.kind != 'roof')
    roofs = tuple(row for row in joined if row.kind == 'roof')
    result = tuple(joined), object_instances(props), roofs
    if cache is not None:
        cache[live] = key, result
    return result


def _memory_detail(objects, center, room):
    """Zoomed-out farmland can fill a frame with old furrows and crops.
    Keep complete stacks near the player first. This only affects the
    detached memory pass. The basemap and all current observations remain.
    """
    if len(objects) <= room:
        return objects
    counts = {}
    for row in objects:
        cell = row.foot.cell
        counts[cell] = counts.get(cell, 0) + 1
    x, y, _ = center
    admitted = set()
    for cell in sorted(counts, key=lambda p: ((p[0]-x)**2 + (p[1]-y)**2, p)):
        if counts[cell] > room:
            break
        admitted.add(cell)
        room -= counts[cell]
    return tuple(row for row in objects if row.foot.cell in admitted)


def _soften_surface(visual_id, elevations, prefix=""):
    if prefix+visual_id in elevations:
        return False
    uid = visual_id.removeprefix("memory:")
    return (uid.startswith(("footing:", "object:piece:", "sun-shadow:")) or
            uid.startswith("feature:") and not uid.endswith(("_tree:mature:crown", "_tree:mature:base")))


def prepare_gpu_frame(*,camera:WorldCamera, terrain_by:Mapping,
                      resource_by:Mapping,resource_defs:Mapping,
                      resource_style:Callable,visible_cells,discovered_cells,
                      viewer:WorldFoot,materials:GpuMaterialSource,
                      season='summer',show_player=True,fire_cells=(),
                      actors:Sequence[PreparedActor]=(), buildings=(), terrain_defs=None,
                      objects=(), show_explored_memory=True,
                      remembered_resources=(), remembered_buildings=(), remembered_objects=(),
                      sun_minute=None, viewport_offset=(0,0), cloud_cover=0., viewer_look=None,
                      rail_neighbors=frozenset(),wall_neighbors=frozenset(),road_neighbors=None):
    """Build FOW-safe world visuals from one prepared viewport only."""
    if season not in ('spring','summer','autumn','winter'):
        raise ValueError('unsupported render season')
    left,top,right,bottom=cell_bounds(camera)
    if len(terrain_by)>MAX_GROUND_CELLS or len(resource_by)>1024:
        raise ValueError('GPU prepared geometry exceeds frame budget')
    if len(actors)>=MAX_PREPARED_ACTORS:
        raise ValueError('GPU prepared actors exceed frame budget')
    if any(not isinstance(actor,PreparedActor) or actor.is_viewer or
           actor.uid=='gpu-viewer' for actor in actors):
        raise ValueError('additional GPU actors must not replace the viewer')
    if len(fire_cells)>32:
        raise ValueError('too many prepared visual fires')
    from .gpu_objects import MAX_PREPARED_OBJECTS
    from .gpu_ground import prepare_ground, roof_cells
    from .yard_art import is_rail
    from .road_edges import roads_and_doors
    roads = roads_and_doors(objects,buildings,visible_cells)
    memory_cells=frozenset(discovered_cells)-frozenset(visible_cells)
    roofs_in_view=roof_cells(buildings, objects)
    frozen_buildings=[]
    if show_explored_memory:
        if len(remembered_resources) > 1024 or len(remembered_objects) > MAX_PREPARED_OBJECTS or len(remembered_buildings) > 64:
            raise ValueError('GPU static memory exceeds bounded frame budget')
        live_shells={row.shell.uid for row in buildings}
        for row in remembered_buildings:
            if row.shell.uid in live_shells:
                continue  # a partially seen house already draws its whole facade
            admitted=row.visible_cells & memory_cells
            if not admitted or any((x,y,0) in visible_cells for x,y in row.shell.footprint):
                continue  # a newer view of open ground supersedes a stale facade
            frozen_buildings.append(row.observed(row.shell,admitted,row.variant_id,
                                    [d for d in row.doors if d.cell in admitted]))
        roofs_in_view |= roof_cells(frozen_buildings,())
        roofs_in_view |= roof_cells((),remembered_objects) & memory_cells
        road_neighbors = roads_and_doors(remembered_objects,frozen_buildings,memory_cells & terrain_by.keys())
        rail_neighbors=frozenset(r.foot.cell for r in remembered_objects
            if is_rail(r) and r.foot.cell in memory_cells and r.foot.cell in terrain_by)
        wall_neighbors=frozenset(r.foot.cell for r in remembered_objects
            if r.content_id.startswith('core:town_') and r.foot.cell in memory_cells and r.foot.cell in terrain_by)
    ground,visible_ground=prepare_ground(camera,terrain_by,visible_cells,memory_cells,
        materials,terrain_defs,(left,top,right,bottom),roof_cells=roofs_in_view,
        show_player=show_player,show_memory=show_explored_memory,viewport_offset=viewport_offset)
    viewer_actor=PreparedActor('gpu-viewer','core:player',viewer,True,is_viewer=True,look=viewer_look)
    looks={'actor:'+actor.uid:actor.look for actor in actors if actor.look}
    player_source=actor_material(materials, viewer_look, 'core:player') if show_player else None
    # Self is painted separately at the end. Never add a synthetic player
    # cell to actor/plant sight while standing over a closed threshold.
    projected_cells=frozenset(visible_cells)
    rows,visibility,viewer_id=prepare_worldspace_instances(camera=camera,resource_by=resource_by,
        resource_defs=resource_defs,resource_style=resource_style,
        current_cells=projected_cells,discovered_cells=discovered_cells,
        actors=(viewer_actor,*actors),z=int(camera.center.z))
    # Harvest stages retain their resource identity and authoritative foot.
    # Stumps must not retain the mature tree's full-height visual rectangle.
    stage_by={instance.resource_id:instance.instance_id.rsplit(':',2)[-2]
              for instance in rows if instance.resource_id is not None}
    instances=[]
    for instance in rows:
        if stage_by.get(instance.resource_id)=='stump':
            instance=replace(instance,width=min(.9,instance.width),height=.55,visual_height=.55)
        instances.append(instance)
    from .gpu_objects import object_instances, object_source, resource_source
    objects,props,roofs = _joined_layer(materials,objects,projected_cells,rail_neighbors,
        wall_neighbors,roads | road_neighbors if road_neighbors else roads,bool(show_player))
    object_by={'object:'+row.uid:row for row in objects}
    # Civic elevations use the sight of their base, even where their tops
    # extend over unseen ground. Remembered elevations retain their old art.
    def upright(row):
        return row.content_id.startswith(('core:town_','core:camp_wall_','core:camp_gate')) and row.layer is VisualLayer.GROUNDED
    elevations = {key for key, row in object_by.items() if upright(row)}
    instances.extend(props)
    # Project fires with the same per-cell FOW mask as actors and resources.
    # Anchor visibility alone cannot authorize the neighboring sprite pixels.
    for x,y,z in fire_cells:
        if any(type(value) is not int for value in (x,y,z)):
            raise ValueError('fire cells must be integer xyz world cells')
        if z!=camera.center.z or (x,y,z) not in visible_cells:continue
        instances.append(WorldVisualInstance(f'fire:{z}:{x}:{y}','core:campfire',
            WorldFoot(x+.5,y+.9,z),1.2,1.,1.,VisualLayer.GROUNDED))
    projection=project_scene(instances,camera,visibility,viewer_id=viewer_id)
    # Ground visibility decides which roots and actors exist in this pass.
    # Once authorized, tall art can stand against the sky or a closed wall.
    # The neighboring cells underneath it stay unknown and cannot contribute
    # any scenery. Ground shadows and fires keep their exact terrain clips.
    projection=replace(projection,visuals=tuple(
        replace(row,clip_rects=(row.screen_bounds,))
        if (row.instance.instance_id.startswith('actor:') or
            row.instance.instance_id in elevations or
            (row.instance.content_id in PREVIEW_CROWN_PROFILES
             and row.instance.layer is not VisualLayer.GROUND_SHADOW
             and stage_by.get(row.instance.resource_id)=='mature'))
        else row for row in projection.visuals))
    if show_player:
        projection = _readable_player_cover(projection, camera)
    # A viewer excluded from the current-sight mask must NEVER cause a
    # transparency cutout (same fail-closed rule already used for trees).
    cover_viewer=viewer if show_player and viewer.cell in projected_cells else None
    # A closed roof has no backdrop. Even when the head is over visible
    # ground, a shoulder can overlap the neighboring shell. The player is
    # painted last, so these roofs never need a hole around the body.
    roof_viewer=cover_viewer if roofs_in_view <= frozenset(visible_cells) else None
    from .gl_worldspace import commands_from_projected
    def source(projected):
        v=projected.instance
        if v.instance_id=='actor:gpu-viewer':
            if not show_player:return None
            return player_source
        if v.instance_id.startswith('actor:'):
            return actor_material(materials, looks.get(v.instance_id), v.content_id)
        if v.instance_id.startswith('fire:'):
            return materials.asset(ASSET_BASE/'structures'/'campfire.png')
        if v.instance_id in object_by:
            row = object_by[v.instance_id]
            source = object_source(materials,row)
            if source and row.kind == "settlement_piece" and row.damped:
                from .workshop_smoke import cold_source
                return cold_source(source)
            return source
        if v.content_id not in PREVIEW_CROWN_PROFILES:
            return resource_source(materials,v)
        stage=stage_by.get(v.resource_id)
        if stage=='stump':
            from .ground_props import source as prop_source
            return (prop_source(materials,'cut_stump',v.foot.cell)
                    or materials.asset(ASSET_BASE/'resources'/'rotten_stump_cache.png'))
        if stage=='sapling':
            return materials.asset(ASSET_BASE/'settlement'/'dev43'/'logging_sapling.png')
        if stage!='mature':return None
        layer={VisualLayer.GROUNDED:'trunk',VisualLayer.GROUND_SHADOW:'shadow',
               VisualLayer.OVERHEAD:'crown'}.get(v.layer)
        if layer is None:return None
        species=material_key(v.content_id, v.foot.cell, layer)
        return materials.tree(species,layer,season)
    scenery=list(commands_from_projected(projection,source))
    # Give each ground shadow a physically-grounded contact ellipse rather than
    # a floating full-tile sprite. The G1 solid trunk collision remains intact.
    visual_map={v.instance.instance_id:v for v in projection.visuals}
    # Use only this view's admitted residents. A hidden or remembered actor
    # must never give their location away by parting the leaves.
    people = [v.screen_foot for uid,v in visual_map.items()
              if uid.startswith('actor:') and not v.remembered_only
              and v.instance.content_id.startswith('core:npc')]
    for index,c in enumerate(scenery):
        v=visual_map[c.visual_id]
        if v.instance.layer is VisualLayer.GROUND_SHADOW:
            cx,cy=v.screen_foot
            w=v.instance.width*camera.scale
            h=max(4,camera.scale*.56)
            scenery[index]=replace(c,bounds=(cx-w*.5,cy-h*.8,cx+w*.5,cy+h*.2))
        elif (c.visual_id in object_by and object_by[c.visual_id].kind == 'crop'
              and object_by[c.visual_id].variant >= 4 and not v.remembered_only):
            # Use the existing wind shader. Seedbeds and remembered fields stay still.
            stage = object_by[c.visual_id].variant - 3
            scenery[index] = replace(c, sway_px=min(2., camera.scale * .014 * stage))
        elif c.visual_id in elevations and cover_viewer is not None:
            from .gpu_cover_fade import cover_fade
            if v.screen_foot[1] >= camera.to_screen(cover_viewer)[1]:
                fade=cover_fade(camera,cover_viewer,c.bounds,c.clip_rects)
                if fade:
                    scenery[index]=replace(c,**fade)
        elif v.instance.layer is VisualLayer.OVERHEAD:
            from .gpu_cover_fade import cover_fade
            fade={} if c.fade_radius else cover_fade(
                camera,cover_viewer,c.bounds,c.clip_rects)
            definition=resource_defs.get(v.instance.content_id)
            canopy=(v.instance.resource_id is not None and v.instance.cover is not None
                    and stage_by.get(v.instance.resource_id)=='mature'
                    and 'tree' in getattr(definition,'tags',()))
            if canopy and people and not fade and not c.fade_radius:
                fade = _resident_clearance(people, camera.scale, c.bounds)
            scenery[index]=replace(c,sway_px=min(4.,camera.scale*.085),
                                   precipitation_cover=canopy,**fade)
    keys={uid:visual_sort_key(v.instance) for uid,v in visual_map.items()}
    if roofs:
        roof_projection=project_scene(object_instances(roofs),camera,
            SceneVisibility(frozenset(row.foot.cell for row in roofs)))
        from .gpu_cover_fade import cover_fade
        for command in commands_from_projected(roof_projection,source):
            fade=cover_fade(camera,roof_viewer,command.bounds,command.clip_rects)
            scenery.append(replace(command,precipitation_cover=True,**fade))
        visual_map.update((v.instance.instance_id,v) for v in roof_projection.visuals)
        # Roof objects remain overhead cover, but render behind the player.
        # The cutout still helps distinguish the structure around them.
        keys.update({v.instance.instance_id:(29,*visual_sort_key(v.instance)[1:])
                     for v in roof_projection.visuals})
    if buildings:
        from .gpu_buildings import building_commands, building_sort_keys
        keys.update(building_sort_keys(buildings))
        scenery.extend(building_commands(buildings,camera,materials,
                                        viewer=roof_viewer))
    if actors:
        # Only actors already admitted by exterior sight reach this list.
        # Preserve foot order within the group, above roofs and canopies.
        for uid, key in keys.items():
            if uid.startswith('actor:'):
                # At equal depth a wide animal must not hide the defender
                # standing in the adjacent cell or the thrust of their pike.
                keys[uid]=(41,key[1],key[2],uid.startswith('actor:npc:'),*key[3:])
    if buildings or roofs or actors:
        scenery.sort(key=lambda command:keys[command.visual_id])
    if show_explored_memory and (remembered_resources or remembered_buildings or remembered_objects):
        # This second projection receives detached LAST-SEEN rows only. Making
        # the memory mask its admitted view cannot query current hidden state,
        # and never allows actors, weather sources or speculative cells.
        # Only a public recorded terrain cell can own a remembered plant.
        public_memory=memory_cells & frozenset(terrain_by)
        frozen_resources={cell:(feature,None) for cell,feature in remembered_resources
                          if cell in public_memory}
        frozen_objects=tuple(row for row in remembered_objects
            if row.foot.cell in memory_cells and
            (row.kind=='roof' or row.foot.cell in public_memory))
        # Reserve space for the viewer, cast shadows, facades and tree layers.
        room = MAX_COMMANDS - len(ground) - len(scenery) - 512 - 3*len(frozen_resources)
        frozen_objects = _memory_detail(frozen_objects, camera.center.cell,
                                        max(0, min(MAX_COMMANDS//2, room)))
        elevations.update('memory:object:'+row.uid for row in frozen_objects if upright(row))
        # A single detached projection, private to this material session. The
        # exact admitted cells, appearances and adjacent road/rail/wall inputs
        # invalidate it even when the camera and clock haven't moved.
        rails=frozenset(r.foot.cell for r in objects if is_rail(r) and r.foot.cell in visible_cells)
        walls=frozenset(r.foot.cell for r in objects if upright(r) and r.foot.cell in visible_cells)
        # The walking camera already admits an extra half-cell around the
        # frame. Only the detached observer cell affects this second pass.
        static_mask = (ground[0].sight_mask if ground and camera.center.z == 0
                       and viewport_offset == (0,0) else None)
        styles = {feature.feature_id:resource_style(feature.feature_id)
                  for feature, _ in frozen_resources.values()}
        key=(camera, viewer.cell, season, public_memory, frozen_resources, tuple(frozen_buildings),
             frozen_objects, roads, rails, walls, styles, static_mask)
        cached=getattr(materials,'memory_frame',None)
        if cached and cached[0] is resource_defs and cached[1] is terrain_defs and cached[2]==key:
            layer=cached[3]
        else:
            memory=prepare_gpu_frame(camera=camera,terrain_by={},resource_by=frozen_resources,
                resource_defs=resource_defs,resource_style=resource_style,
                visible_cells=public_memory,discovered_cells=public_memory,
                viewer=viewer,materials=materials,season=season,show_player=False,
                buildings=tuple(frozen_buildings),objects=frozen_objects,
                road_neighbors=roads,
                rail_neighbors=rails, wall_neighbors=walls,
                terrain_defs=terrain_defs,show_explored_memory=False)
            from .gl_worldspace import remembered_sprite
            layer = tuple(remembered_sprite(command, static_mask if
                        _soften_surface(command.visual_id, elevations, "memory:") else None)
                        for command in memory.scenery)
            if hasattr(materials,'memory_frame'):
                materials.memory_frame=(resource_defs,terrain_defs,key,layer)
        scenery[:0]=layer
    if sun_minute is not None and show_player and visible_cells:
        from .gpu_sun_shadows import sunlight_commands, projected_shadows, actor_contacts
        # Shadows draw above admitted ground, below people, roofs and props.
        # Their clips are exact live exterior ground; unknown and roofed
        # interiors remain unread and unaffected by this sunlight effect.
        ground_cells=frozenset(visible_cells)&frozenset(terrain_by)
        casts=projected_shadows(camera,ground_cells,scenery,visual_map,sun_minute,cloud_cover)
        sunlight=sunlight_commands(camera,viewer,buildings,ground_cells,materials,sun_minute,cloud_cover)
        # Contacts sit above roads and paving. Long cast shadows remain below props.
        contacts=[c for c in sunlight if c.visual_id=='sun-shadow:player']
        contacts.extend(actor_contacts(camera,scenery,ground_cells,visual_map,looks))
        # Project above road and soil tiles. Remove the old fixed canopy stamps.
        scenery = [c for c in scenery if c.visual_id not in visual_map or
                   visual_map[c.visual_id].instance.layer != VisualLayer.GROUND_SHADOW]
        front = next((i for i,c in enumerate(scenery) if not c.remembered and
                      (c.visual_id not in visual_map or visual_map[c.visual_id].instance.layer
                       >= VisualLayer.GROUNDED)), len(scenery))
        room = max(0, MAX_COMMANDS-len(ground)-len(scenery)-1)
        beams = tuple(c for c in sunlight if c.visual_id!='sun-shadow:player') + casts
        scenery[front:front] = beams[:room]
        first=next((i for i,c in enumerate(scenery) if c.visual_id.startswith('actor:')),len(scenery))
        room=max(0,MAX_COMMANDS-len(ground)-len(scenery)-1)
        scenery[first:first]=contacts[:room]
    if show_player:
        # Self knowledge never depends on ground/roof admission. This exception
        # is only the player sprite, never NPCs or the floor behind a roof.
        scenery=[c for c in scenery if c.visual_id!='actor:gpu-viewer']
        if player_source is not None:
            x,y=camera.to_screen(viewer)
            half=camera.scale*(.775 if viewer_look else .4)
            body=(x-half,y-camera.scale*1.55,x+half,y)
            # A foreground building or battlement covers the viewer's near
            # shoulder. If the viewer's own foot is beneath an unadmitted
            # roof, retain self visibility without disclosing the floor.
            under_roof = viewer.cell in roofs_in_view and viewer.cell not in visible_cells
            front = next((i for i, c in enumerate(scenery)
                          if not c.remembered and (
                              (c.visual_id in elevations and c.fade_radius) or
                              (not under_roof and c.visual_id.startswith('building:') and
                               keys[c.visual_id][1] > viewer.y))),
                         len(scenery))
            scenery.insert(front, SpriteCommand('actor:gpu-viewer',*player_source,body,(body,),light_foot=0.))

    mask = ground[0].sight_mask if ground and camera.center.z == 0 else None
    if ground and (buildings or frozen_buildings):
        from .gpu_buildings import facade_backings
        scenery[:0]=facade_backings(buildings,frozen_buildings,ground,camera,
            min(512,MAX_COMMANDS-len(ground)-len(scenery)), materials=materials,
            mask=mask if viewport_offset == (0,0) else None)
    if len(ground)+len(scenery)>MAX_COMMANDS:
        raise ValueError('GPU screen has more commands than the bounded renderer')
    from .gl_worldspace import translate_commands
    scenery=translate_commands(scenery,*viewport_offset)
    if mask is not None:
        # Feather ground details. Complete houses and upright trees are
        # object silhouettes, not ground tiles cut by the sight frontier.
        from .gl_worldspace import _place_sprite
        def soften(command):
            if command.sight_mask is mask:
                return command
            if _soften_surface(command.visual_id, elevations):
                return _place_sprite(command, command.bounds, command.clip_rects, command.fade_center, mask)
            return command
        scenery=tuple(map(soften,scenery))
    return GPUPreparedFrame(ground,scenery,len(resource_by),visible_ground)


def _resident_clearance(people, scale, bounds):
    """Prefer the nearest overlapping pair of feet for a crown's one fade."""
    left, top, right, bottom = bounds
    nearest = None
    for x,y in people:
        if left-.3*scale < x < right+.3*scale and top < y < bottom+.4*scale:
            delta = (x-(left+right)/2)**2 + (y-(top+bottom)/2)**2
            if nearest is None or delta < nearest[0]:
                nearest = (delta,x,y)
    if nearest is None:
        return {}
    _,x,y = nearest
    return dict(fade_center=(x,y-.33*scale),fade_radius=scale*1.18,local_alpha=.08)


def _readable_player_cover(projection, camera):
    """Clear the viewer's whole body locally, even under several overlapping crowns.

    The old foot-centered 48% fade left the head behind opaque leaves and
    compounded into near opacity in dense woodland. Only already admitted
    canopy pixels are altered; trunks, rooms and hidden actors are untouched.
    """
    viewer=next((row for row in projection.visuals
                 if row.instance.instance_id=='actor:gpu-viewer' and not row.remembered_only),None)
    if viewer is None:return projection
    vx,vy=viewer.screen_foot
    center=(vx,vy-camera.scale*.76)
    player_bounds=viewer.screen_bounds
    fades=[]
    for row in projection.visuals:
        cover=row.instance
        if (cover.layer is not VisualLayer.OVERHEAD or cover.cover is None
                or cover.room_id!=viewer.instance.room_id or row.remembered_only):continue
        a,b,c,d=row.screen_bounds
        x0,y0,x1,y1=player_bounds
        if c<=x0 or a>=x1 or d<=y0 or b>=y1:continue
        # The viewer's body and this cover must overlap currently admitted
        # pixels, never merely a world-space cover polygon across a wall.
        if not any(min(c,x1,rx1)>max(a,x0,rx0) and min(d,y1,ry1)>max(b,y0,ry0)
                   for rx0,ry0,rx1,ry1 in row.clip_rects):continue
        fades.append(LocalCoverFade(cover.instance_id,viewer.instance.instance_id,
                                   center,camera.scale*1.12,.08))
        if len(fades)==8:break
    return replace(projection,cover_fades=tuple(fades))

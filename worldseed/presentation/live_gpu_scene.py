"""W1: detached, bounded GPU view of the authoritative prepared simulation.

Capture runs after simulation updates, on its owning thread. It never prepares
terrain/resources, advances time, discovers cells, rebuilds indexes or opens
interiors. W3 closed exterior shells use a separate exact-cell sight mask;
entered interiors use their own conservative wall/light admission. Unsupported
player-roof cells remain closed. No hidden rooms or inventories cross here.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from math import isfinite

from worldseed.core.coords import WorldPos
from worldseed.core.clock import SEASONS, DAYS_PER_SEASON
from worldseed.systems.resources import FeatureView
from worldseed.systems.light_sight import fire_spill
from worldseed.systems.building_shells import BuildingShell
from worldseed.systems.state import pos_key
from .gl_atmosphere import MAX_LIGHTS, WorldLight, weather_frame
from .gpu_scene_bridge import cell_bounds, prepare_gpu_frame
from .character_models import CharacterLook, npc_look, player_look
from .work_motion import water_look
from .animal_models import animal_look
from .gpu_buildings import (MAX_BUILDING_CELLS, MAX_BUILDING_EXTENT,
    MAX_PREPARED_BUILDINGS, PreparedBuildingDoor, PreparedBuildingShell)
from .construction_art import capture_sites, roof_sections, site_commands
from .gpu_interiors import PreparedInterior, capture_interior, prepare_interior_frame
from .gpu_objects import (MAX_PREPARED_OBJECTS, PreparedObject,
                          capture_objects, capture_roofs)
from .gpu_exterior_memory import remembered_object, legacy_base_terrain
from .worldspace import WorldCamera, WorldFoot
from .worldspace_adapter import MAX_PREPARED_ACTORS, MAX_PREPARED_RESOURCES, PreparedActor


def _fraction(value):
    value = float(value)
    if not isfinite(value):
        raise ValueError('actor fraction must be finite')
    return max(0., min(.999, value))


def player_foot(sim):
    """Free movement position or visual phase of an already committed step."""
    from worldseed.presentation.approach_walk import displayed_foot
    display = displayed_foot(sim)
    if display is not None:
        return display
    inside = sim.interiors.player_presence()
    if inside is not None and not getattr(sim.interiors,"current_space",lambda:None)():
        from worldseed.systems.interior_state import UNIT
        return WorldFoot(inside.x/UNIT, inside.y/UNIT, sim.player_pos.z)
    p = sim.player_pos
    return WorldFoot(p.x + _fraction(sim.state.player_fx),
                     p.y + _fraction(sim.state.player_fy), p.z)


@dataclass(frozen=True, slots=True)
class LiveFire:
    cell: tuple[int, int, int]
    intensity: int
    spill: int = 0
    structure: bool = False
    dawn_burn: bool = False
    lantern: bool = False
    torch_id: str = ""
    fuel: int | None = None
    spill_only: bool = False
    embers: bool = False
    vent: str = ""


def resident_home(sim, uid, plan):
    """Read only the existing space index. A visitor or a scheduled return isn't occupancy."""
    from worldseed.systems.illumination import lamps_lit
    if not lamps_lit(sim.clock.minute):
        return False
    ground = 'interior:'+uid
    for level in range(getattr(plan, 'floor_count', 1)):
        space = ground if not level else f'{ground}:floor:{level}'
        for key, _ in sim.interiors.actors_in_space(space):
            npc = sim.state.npcs.get(key)
            if npc and npc.alive and npc.hp > 0 and npc.home_id == uid:
                return True
    return False


def light_ground(sim,nearby,terrain,resources,current):
    clear = {cell for cell,tid in terrain if cell in nearby and cell in current
             and not sim.registry.terrains[tid].blocks_sight
             and not sim.building.blocks_sight(WorldPos(*cell))}
    for cell,view in resources:
        if cell in clear and view.stage=='mature' and sim.registry.resources[view.feature_id].blocks_sight:
            clear.discard(cell)
    return clear


def facade_ports(sim,buildings,terrain,resources,current):
    """Only expose rays from admitted ground-floor fronts onto visible, open ground."""
    from worldseed.systems.illumination import lamps_lit
    if not buildings or not lamps_lit(sim.clock.minute):
        return buildings
    from .portal_art import threshold_style, OUTWARD
    edges = []
    nearby = set()
    for row in buildings:
        doors = {d.cell for d in row.doors}
        edge = []
        for cell in sorted(row.visible_cells):
            x,y,z = cell
            if cell in doors:
                axis = ('south','west','north','east').index(threshold_style(row.shell,(x,y)))
            elif row.windows_lit:
                axis = next((i for i,(vx,vy) in enumerate(OUTWARD)
                             if (x+vx,y+vy) not in row.shell.footprint
                             and (x+vx,y+vy,z) in current),None)
                if axis is None:
                    continue
            else:
                continue
            dx,dy = OUTWARD[axis]
            origin = x+dx,y+dy,z
            if origin in current:
                edge.append((cell,origin,axis))
                nearby.update((x+i*dy+j*dx,y-i*dx+j*dy,z)
                              for i in (-1,0,1) for j in (1,2,3))
        edges.append(edge)
    if not nearby:
        return buildings
    clear = light_ground(sim,nearby,terrain,resources,current)
    # Low 25 bits are the same world-space visibility stencil as fires.
    # Two high bits encode which side of the building the opening faces.
    return [replace(row,outlets=tuple((cell,fire_spill(origin,clear) | (1<<12) | (axis<<25))
            for cell,origin,axis in edge if origin in clear)) for row,edge in zip(buildings,edges)]


def exterior_lights(sim, fires, objects, terrain, resources, current, viewer=None):
    """Only live, exposed sources contribute. Keep the hot center separate."""
    from worldseed.systems.illumination import lamps_lit
    from worldseed.systems import charcoal, workshop_fire
    from worldseed.systems.state import pos_key
    fires=list(fires)
    lit={f.cell for f in fires}
    for obj in objects:
        if obj.foot.cell in lit or obj.foot.cell not in current:continue
        if obj.content_id in (charcoal.STACK,charcoal.BIN):
            cell=obj.foot.cell
            uid=("stack:"+pos_key(*cell) if obj.content_id==charcoal.STACK else
                 charcoal.yard_uid(sim.settlement_physicalization.cell_at(WorldPos(*cell))))
            if charcoal.glowing(sim.state,uid,sim.clock.minute):
                fires.append(LiveFire(cell,30,structure=True,embers=True,vent=obj.uid))
                lit.add(cell)
            continue
        if obj.kind=='settlement_piece' and obj.content_id in workshop_fire.HEATED:
            cell=obj.foot.cell
            if not obj.damped:
                fires.append(LiveFire(cell,78,structure=True,vent=obj.uid))
                lit.add(cell)
            continue
        if obj.kind=='settlement_piece' and obj.content_id=='core:street_lantern':
            if lamps_lit(sim.clock.minute):
                fires.append(LiveFire(obj.foot.cell,86,structure=True,lantern=True))
                lit.add(obj.foot.cell)
        if obj.kind=='settlement_piece' and obj.content_id=='core:camp_bonfire':
            fires.append(LiveFire(obj.foot.cell,88,structure=True))
            lit.add(obj.foot.cell)
        if obj.kind!='structure':continue
        definition=sim.registry.structures.get(obj.content_id)
        if definition and 'fire' in definition.tags and not getattr(obj,'wet',False):
            from worldseed.systems.hearth import brightness,CAPACITY
            left = getattr(obj,'fuel',None)
            if left is None and getattr(obj,'damped',False):
                continue
            power = brightness(CAPACITY if left is None else left)
            if power:
                peak = min(96,max(72,definition.warmth*6))
                vent=obj.uid if obj.content_id=="core:forge" and (left is None or left>0) else ""
                fires.append(LiveFire(obj.foot.cell,max(1,peak*power//1000),structure=True,fuel=left,vent=vent))
                lit.add(obj.foot.cell)
    fringe = getattr(sim,"peripheral_lamps",())
    if fringe and current and lamps_lit(sim.clock.minute):
        for cell in fringe:
            if cell not in current and fire_spill(cell,current):
                fires.append(LiveFire(cell,86,structure=True,lantern=True,spill_only=True))
    if not fires:return ()
    if viewer is not None and len(fires)>MAX_LIGHTS:
        # Allocate the bounded pools by proximity. Keep render order stable
        # while walking past the same set of lights.
        x,y,_ = viewer.cell
        fires.sort(key=lambda f:(f.spill_only,not f.dawn_burn,(f.cell[0]-x)**2+(f.cell[1]-y)**2,f.cell))
    # Additional live fire sprites remain visible even without a light slot.
    sources=sorted(fires[:MAX_LIGHTS],key=lambda f:(not f.dawn_burn, f.cell))+fires[MAX_LIGHTS:]
    nearby={(x+i,y+j,z) for fire in sources[:MAX_LIGHTS] for x,y,z in (fire.cell,)
            for i in range(-2,3) for j in range(-2,3)}
    clear = light_ground(sim,nearby,terrain,resources,current)
    return tuple(replace(f,spill=fire_spill(f.cell,clear,f.embers)) if i<MAX_LIGHTS else f
                 for i,f in enumerate(sources))


@dataclass(frozen=True, slots=True)
class LiveGpuSnapshot:
    camera: WorldCamera
    viewer: WorldFoot
    terrain: tuple[tuple[tuple[int, int, int], str], ...]
    resources: tuple[tuple[tuple[int, int, int], FeatureView], ...]
    actors: tuple[PreparedActor, ...]
    current_cells: frozenset[tuple[int, int, int]]
    remembered_cells: frozenset[tuple[int, int, int]]
    fires: tuple[LiveFire, ...]
    weather: tuple[tuple[str, object], ...]
    minute: int
    season: str
    interior: bool = False
    buildings: tuple[PreparedBuildingShell, ...] = ()
    ambient_light: float | None = None
    interior_scene: PreparedInterior | None = None
    objects: tuple[PreparedObject, ...] = ()
    remembered_resources: tuple[tuple[tuple[int,int,int], FeatureView], ...] = ()
    remembered_buildings: tuple[PreparedBuildingShell, ...] = ()
    remembered_objects: tuple[PreparedObject, ...] = ()
    viewer_look: CharacterLook | None = None
    floor_camera: object | None = None
    construction: tuple = ()
    meters: tuple = ()

    def gpu_frame(self, *, materials, registry, resource_style,
                  show_explored_memory=True, viewport_offset=(0,0)):
        """Only static content/material services are needed after capture."""
        if self.interior_scene is not None and self.floor_camera is None:
            frame = prepare_interior_frame(self.interior_scene, self.camera,
                                          self.viewer, materials,
                                          viewer_look=self.viewer_look,
                                          show_explored_memory=show_explored_memory)
            if viewport_offset == (0,0):
                return frame
            from .gl_worldspace import translate_commands
            return replace(frame, ground=translate_commands(frame.ground,*viewport_offset),
                           scenery=translate_commands(frame.scenery,*viewport_offset))
        town = None
        # From inside only observed, static town memory is shown. Reuse its
        # projected geometry while the view is stationary, never actor state.
        if self.floor_camera is not None and hasattr(materials,'_cache'):
            key=(self.camera,self.terrain,self.remembered_cells,self.remembered_resources,
                 self.remembered_buildings,self.remembered_objects,self.season,self.minute,
                 self.floor_camera.space,viewport_offset,show_explored_memory)
            cached=getattr(materials,'cutaway_exterior',None)
            if cached and cached[0]==key:
                town=cached[1]
        else:
            key=None
        if town is None:
            town = prepare_gpu_frame(camera=self.camera, terrain_by=dict(self.terrain),
                show_player=self.floor_camera is None,
                resource_by={cell: (feature, None) for cell, feature in self.resources},
                resource_defs=registry.resources, resource_style=resource_style,
                visible_cells=self.current_cells, discovered_cells=self.remembered_cells,
                viewer=self.viewer, actors=self.actors, materials=materials,
                viewer_look=self.viewer_look,
                season=self.season, fire_cells=tuple(row.cell for row in self.fires
                                                   if not row.structure and not row.dawn_burn),
                buildings=self.buildings, terrain_defs=registry.terrains,
                objects=self.objects, show_explored_memory=show_explored_memory,
                remembered_resources=self.remembered_resources,
                remembered_buildings=self.remembered_buildings,
                remembered_objects=self.remembered_objects,sun_minute=self.minute,
                cloud_cover=max(0.,min(1.,dict(self.weather).get('cloud_cover',0)/100.)),
                viewport_offset=viewport_offset)
            if self.floor_camera and show_explored_memory:
                from .floor_cutaway import corner_matte
                matte=corner_matte(replace(self.floor_camera,camera=self.camera),town.ground,viewport_offset)
                if matte:
                    town=replace(town,ground=matte+town.ground)
            if key is not None:
                materials.cutaway_exterior=(key,town)
        if self.construction:
            sites = tuple(site_commands(self.construction,self.camera,viewport_offset))
            town = replace(town, ground=town.ground+sites)
        if self.floor_camera is None or not self.interior_scene:
            return town
        from .floor_cutaway import backing, frame_edges
        from .gl_worldspace import translate_commands
        camera = self.floor_camera
        key = (self.interior_scene, camera, self.viewer_look, show_explored_memory, viewport_offset)
        cached = getattr(materials, 'last_floor', None)
        if cached and cached[0] == key:
            return replace(town, scenery=town.scenery+cached[1])
        inside = prepare_interior_frame(self.interior_scene, camera, camera.center, materials,
                                        viewer_look=self.viewer_look,
                                        show_explored_memory=show_explored_memory)
        floor = (backing(camera), *inside.ground, *frame_edges(camera), *inside.scenery)
        layer = translate_commands(floor,*viewport_offset) if viewport_offset != (0,0) else floor
        if hasattr(materials, '_cache'):
            materials.last_floor = (key, layer)
        return replace(town, scenery=town.scenery+layer)

    def atmosphere(self, elapsed_seconds=0.):
        if self.interior:
            # Interior light quads already consume authoritative wall-occluded
            # illumination. Surface rain, snow, fog and sun stop at the roof.
            return replace(weather_frame({}, minute=self.minute,
                elapsed_seconds=elapsed_seconds), sun=1.)
        origin = self.camera.to_world(0, 0, ground_z=self.camera.center.z)
        lights = []
        for fire in self.fires[:MAX_LIGHTS]:
            x, y, z = fire.cell
            px, py = self.camera.to_screen(WorldFoot(x+.5, y+.5, z))
            # The bright core stays within the cell. The softer light uses
            # only the unobstructed cells approved at snapshot capture.
            lights.append(WorldLight(px, py, max(1., self.camera.scale*.48),
                                     min(1.5, fire.intensity/85.),spill=fire.spill,
                                     dawn_burn=fire.dawn_burn, lantern=fire.lantern,
                                     torch_id=fire.torch_id,spill_only=fire.spill_only,embers=fire.embers))
        weather = dict(self.weather)
        # The simulation uses rain 0..10 and v8 direction vectors +/-1024;
        # weather_frame accepts percent precipitation and a shader wind vector.
        weather['rain'] = float(weather.get('rain', 0))*10.
        speed = float(weather.get('wind_speed', 0))/100.
        weather['wind_dx'] = float(weather.get('wind_dx', 0))/1024.*speed
        weather['wind_dy'] = float(weather.get('wind_dy', 0))/1024.*speed
        return replace(weather_frame(weather, minute=self.minute,
            elapsed_seconds=elapsed_seconds, camera_pixel_x=origin.x*self.camera.scale,
            camera_pixel_y=origin.y*self.camera.scale, lights=tuple(lights)), sun=self.ambient_light,
            outdoors=self.camera.center.z==0)


@lru_cache(maxsize=2, typed=True)
def _viewport_keys(left, top, right, bottom, z):
    """Reuse only coordinate strings, bounded by cell_bounds for two viewports."""
    return tuple(tuple(pos_key(x, y, z) for x in range(left, right))
                 for y in range(top, bottom))


def capture_live_scene(sim, camera: WorldCamera, *, floor_view=None, interior_memory=True) -> LiveGpuSnapshot:
    """Copy one viewport using simulation sight and prepared spatial indexes.

    Current sight is never inferred from discovery or lighting. The existing
    engine's NPC/creature model has no separate hidden-NPC flag: outdoor living
    actors are admitted by current sight, exterior membership and roof masks.
    Player stealth remains entirely simulation-owned; capture never asks the
    detection system to recompute awareness or changes observer state.
    """
    left, top, right, bottom = cell_bounds(camera)
    viewer = player_foot(sim)
    z = sim.player_pos.z
    if camera.center.z != z:
        raise ValueError('live GPU camera must match player elevation')
    minute = sim.clock.minute
    season = SEASONS[(minute//1440//DAYS_PER_SEASON) % len(SEASONS)]
    presence = sim.interiors.player_presence()
    interior = presence is not None
    viewer_look = player_look(sim.state, activity=getattr(presence, 'action', ''), minute=minute)
    if hasattr(sim, 'entities') and hasattr(sim, 'player_id'):
        from worldseed.entities.components import Vitals
        vitals = sim.entities.try_get(sim.player_id, Vitals)
        if vitals and vitals.hp <= 0:
            viewer_look = replace(viewer_look, pose=replace(viewer_look.pose, action='dead'))
    space = getattr(sim.interiors,'current_space',lambda:None)() if interior else None
    floor_camera = scene = None
    if space:
        from .floor_cutaway import FloorCamera
        floor_camera = FloorCamera(floor_view or camera, space, viewer)
        scene = capture_interior(sim, floor_camera, memory=interior_memory)
        if not interior_memory:
            # The play view draws only the current room and admitted panes.
            # Avoid walking thousands of invisible exterior memory cells.
            return LiveGpuSnapshot(camera, viewer, (), (), (), frozenset(), frozenset(),
                (), (), minute, season, True, (), None, scene, viewer_look=viewer_look,
                floor_camera=floor_camera)
    elif interior:
        camera = replace(camera, center=viewer)
        scene = capture_interior(sim, camera, memory=interior_memory)
        return LiveGpuSnapshot(camera, viewer, (), (), (), frozenset(), frozenset(),
            (), (), minute, season, True, (), None, scene, viewer_look=viewer_look)
    terrain = []
    resources = []
    current = set()
    remembered = set()
    actors = []
    fires = []
    buildings = {}
    remembered_resources = []
    remembered_buildings = {}
    remembered_objects = []
    legacy_base_chunks = {}
    roof_sight = set()
    physical = sim.settlement_physicalization
    cabins = getattr(getattr(sim,'homestead',None),'completed_shells',{})

    if not interior or space:
        # Both membership views are live for this capture. Never cache sight,
        # even if the camera and clock have not moved since the last frame.
        visible = sim.visible_tiles_set if not interior else ()
        discovered = sim.discovered_tiles_set
        for y, row in enumerate(_viewport_keys(left, top, right, bottom, z), top):
            for x, token in enumerate(row, left):
                if space and (x,y) in space.shell.footprint:
                    continue
                seen = token in visible
                if not seen and token not in discovered:
                    continue  # no geometry reads for unexplored cells
                if not seen:
                    # Read only the last observed static record. Hidden live
                    # roofs, shells, tiles, harvests and props are not queried.
                    cell = (x,y,z)
                    memory = sim.state.exterior_memory.get(cell)
                    if memory is None:
                        if interior:continue
                        # Older saves knew terrain before appearance memory
                        # existed. Preserve that basemap from immutable cached
                        # geography, never today's hidden props or deltas.
                        base = legacy_base_terrain(sim.world,cell,legacy_base_chunks)
                        if base is not None:
                            terrain.append((cell,base))
                            remembered.add(cell)
                        continue  # static appearances warm on actual sight
                    if not (memory.terrain_id or memory.shell_key or memory.objects):
                        continue
                    remembered.add(cell)
                    if memory.terrain_id:
                        terrain.append((cell,memory.terrain_id))
                    if memory.resource:
                        remembered_resources.append((cell,FeatureView(*memory.resource)))
                        if len(remembered_resources) > MAX_PREPARED_RESOURCES:
                            raise ValueError('live GPU remembered resource budget exceeded')
                    for prop in memory.objects:
                        if prop.kind == 'job_notice':
                            continue  # a pinned notice, not a second prop
                        remembered_objects.append(remembered_object(cell, prop))
                        if len(remembered_objects) > MAX_PREPARED_OBJECTS:
                            raise ValueError('live GPU remembered object budget exceeded')
                    if memory.shell_key:
                        frozen = sim.state.exterior_memory.shell(memory.shell_key)
                        if frozen is not None:
                            if memory.shell_key not in remembered_buildings:
                                if len(remembered_buildings) >= MAX_PREPARED_BUILDINGS:
                                    raise ValueError('live GPU remembered building budget exceeded')
                                remembered_buildings[memory.shell_key] = (frozen,set(),[])
                            appearance,cells,doors = remembered_buildings[memory.shell_key]
                            cells.add(cell)
                            if memory.door is not None:
                                doors.append(PreparedBuildingDoor(memory.door[0],cell,memory.door[1]))
                    continue
                cell = (x, y, z)
                roof_sight.add(cell)
                pos = WorldPos(x, y, z)
                roof = sim.building.roof_at(pos)
                if roof is not None and roof.condition > 0:
                    continue  # player-built covered spaces also fail closed
                shell = physical.shell_at(pos) or cabins.get(cell)
                if shell is not None:
                    if z == 0 and isinstance(shell, BuildingShell):
                        # O(1) local cell index lookup. Do not use the existing
                        # shells_in_bounds helper: it scans every active shell.
                        if shell.uid not in buildings:
                            if len(buildings) >= MAX_PREPARED_BUILDINGS:
                                raise ValueError('live GPU building budget exceeded')
                            buildings[shell.uid] = (shell, set())
                        buildings[shell.uid][1].add(cell)
                    continue  # no floor/actor/resource leakage through a roof
                plan_cell = physical.cell_at(pos)
                if plan_cell is not None and (plan_cell.room_id or plan_cell.roof_piece_id):
                    continue  # legacy roof/room plans have no whole shell
                tile = sim.world.prepared_tile_at(pos)
                if tile is None:
                    continue  # missing prepared terrain remains unknown
                terrain.append((cell, tile.terrain_id))
                current.add(cell)
                feature = sim.resources.prepared_feature_at(pos, minute)
                if feature is not None and feature.stage != 'depleted':
                    resources.append((cell, feature))
                    if len(resources) > MAX_PREPARED_RESOURCES:
                        raise ValueError('live GPU resource budget exceeded')

    if not interior:
        # Never fall back to world-size dictionaries or repair stale indexes.
        if viewer.cell in current:
            viewer_look = water_look(sim, sim.player_pos, viewer_look)
            if (getattr(sim.state,'player_torch_until',0)>minute and not viewer_look.cargo
                    and viewer_look.pose.action not in ('downed','sleep','swim','dead')):
                from worldseed.systems.hearth import free_hand, brightness, TORCH
                if free_hand(sim.state,sim.registry):
                    viewer_look = replace(viewer_look,watch_torch=True)
                    torch_fuel = sim.state.player_torch_until - minute
                    fires.append(LiveFire(viewer.cell, max(1,86*brightness(torch_fuel,TORCH)//1000),
                                          structure=True,torch_id='actor:gpu-viewer',fuel=torch_fuel))
        from worldseed.systems.remains import bodies
        for npc, grave in bodies(sim,left,top,right-1,bottom-1,z):
            if (grave.x,grave.y,z) not in current:
                continue
            actors.append(PreparedActor('body:'+npc.uid, 'core:npc',
                WorldFoot(grave.x+.5,grave.y+.5,z), True, look=npc_look(sim,npc,npc.uid)))
            if len(actors) >= MAX_PREPARED_ACTORS:
                raise ValueError('live GPU actor budget exceeded')
        candidates = sim.npcs.indexed_npcs_in_rect(left, top, right-1, bottom-1, z)
        for npc in candidates:
            cell = (npc.x, npc.y, npc.z)
            if (not npc.alive or npc.hp <= 0 or npc.uid in sim.state.interior_actors
                    or cell not in current):
                continue
            actors.append(PreparedActor('npc:'+npc.uid, 'core:npc',
                WorldFoot(npc.x+_fraction(npc.fx), npc.y+_fraction(npc.fy), npc.z), True,
                look=water_look(sim, WorldPos(*cell), npc_look(sim, npc, npc.uid))))
            look = actors[-1].look
            if getattr(look, 'watch_torch', False) and look.pose.action not in ('dead','downed','sleep'):
                fires.append(LiveFire(cell,72,structure=True,torch_id='actor:npc:'+npc.uid))
            if len(actors) >= MAX_PREPARED_ACTORS:
                raise ValueError('live GPU actor budget exceeded')
        for creature in sim.state.creatures.near_rect(left, top, right-1, bottom-1, z):
            if creature.hp <= 0 or (creature.x, creature.y, creature.z) not in current:
                continue
            actors.append(PreparedActor('creature:'+creature.uid, creature.species_id,
                WorldFoot(creature.x+.5, creature.y+.5, creature.z), True, look=animal_look(creature)))
            if len(actors) >= MAX_PREPARED_ACTORS:
                raise ValueError('live GPU actor budget exceeded')
        if z==0:
            from .caravan_art import visible_party
            actors.extend(visible_party(sim,current,MAX_PREPARED_ACTORS-1-len(actors)))
        for fire in sim.state.fires.near_rect(left, top, right-1, bottom-1, z):
            cell = (fire.x, fire.y, fire.z)
            if cell in current and fire.fuel > 0 and fire.intensity > 0:
                from worldseed.systems.hearth import brightness
                power = brightness(min(fire.fuel,80),80)
                fires.append(LiveFire(cell,max(1,fire.intensity*power//1000),fuel=min(80,fire.fuel)))
                if len(fires) > 32:
                    raise ValueError('live GPU fire budget exceeded')
        # A fading flash uses the fire shader without igniting terrain or
        # granting a usable heat source. Recheck sight after the turn boundary.
        for event in getattr(sim,'visual_effects',()):
            if event.get('kind')=='embers' and len(fires)<32:
                from worldseed.systems.hearth import brightness, EMBERS
                cell, age = event['target'], minute-event['minute']
                if (0<=age<EMBERS and cell in current and not any(f.cell==cell for f in fires)):
                    fires.append(LiveFire(cell,max(1,brightness(-age)//12),fuel=-age))
                continue
            if event.get('kind') != 'dawn_burn' or len(fires) >= 32:
                continue
            age = minute - event['minute']
            cell = event['target']
            if 0 <= age < 2 and cell in current and not any(f.cell == cell for f in fires):
                fires.append(LiveFire(cell, 90 - age * 52, dawn_burn=True))

    weather = {}
    ambient_light = None
    if z == 0 and not interior and hasattr(getattr(sim, 'environment', None), 'visual_conditions'):
        weather, lighting = sim.environment.visual_conditions(minute, sim.player_pos)
        if lighting is not None:
            ambient_light = max(0., min(1., lighting.ambient_light/65535.))
    # Copy only numeric/string shader inputs, never a mutable weather dictionary.
    keys = ('kind', 'temp_c', 'rain', 'snow', 'snow_depth', 'wetness', 'humidity', 'fog', 'cloud_cover', 'wind_dx', 'wind_dy', 'wind_speed')
    weather_values = tuple((key, weather[key]) for key in keys if key in weather)
    prepared_buildings = []
    for uid, (shell, cells) in sorted(buildings.items()):
        # Unsupported huge/modded plans stay hidden instead of expanding a
        # bounded presentation query into their complete physical footprint.
        left, top, right, bottom = shell.bounds
        if (len(shell.footprint) > MAX_BUILDING_CELLS
                or right-left+1 > MAX_BUILDING_EXTENT
                or bottom-top+1 > MAX_BUILDING_EXTENT):
            if not shell.building_form.startswith('log_cabin_'):
                continue
            sections=roof_sections(shell,cells)
        else:
            sections=((shell,cells),)
        from worldseed.systems.exterior_memory import door_is_open, shell_thresholds
        doors = []
        for point,door_uid in shell_thresholds(shell):
            threshold = (*point, 0)
            if threshold in cells:
                doors.append(PreparedBuildingDoor(door_uid,threshold,door_is_open(sim,door_uid)))
        # Reuse only a prepared/persisted visual pin. Never open/prepare a room
        # to choose exterior art, and never copy its occupants or private name.
        plan = sim.state.interiors.get('interior:'+uid)
        from worldseed.systems.settlement_regions import facade_variant
        variant_id = facade_variant(shell, plan)
        lit = resident_home(sim, uid, plan)
        for part,observed in sections:
            prepared_buildings.append(PreparedBuildingShell.observed(
                part,observed,variant_id,[d for d in doors if d.cell in observed],
                windows_lit=lit))
    prepared_buildings = facade_ports(sim,prepared_buildings,terrain,resources,current)
    objects = () if interior else (*capture_objects(sim, current, camera),
               *capture_roofs(sim, camera, roof_sight))
    if len(objects) > MAX_PREPARED_OBJECTS:
        raise ValueError('live GPU object budget exceeded')
    from worldseed.systems.hearth import CAPACITY, TORCH
    wild = {f.cell for f in fires if not f.structure and not f.dawn_burn}
    meters = [(obj.foot.cell,obj.fuel,CAPACITY,obj.wet) for obj in objects
              if obj.fuel is not None and obj.foot.cell not in wild]
    meters.extend((f.cell,f.fuel,TORCH,False) for f in fires if f.torch_id=='actor:gpu-viewer')
    return LiveGpuSnapshot(camera, viewer, tuple(terrain), tuple(resources),
        tuple(sorted(actors, key=lambda actor: actor.uid)), frozenset(current),
        frozenset(remembered), exterior_lights(sim,fires,objects,terrain,resources,current,viewer),
        weather_values, minute, season, interior, tuple(prepared_buildings),
        ambient_light, scene, tuple(objects), tuple(remembered_resources),
        tuple(PreparedBuildingShell.observed(row.shell,cells,row.variant_id,doors)
            for key,(row,cells,doors) in sorted(remembered_buildings.items())),
        tuple(remembered_objects), viewer_look=viewer_look, floor_camera=floor_camera, meters=tuple(meters),
        construction=capture_sites(sim,current) if not interior and z==0 else ())

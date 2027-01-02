"""Continuous indoor collision and stable building portals.

Layouts are created only by explicit entry/preparation. All inspection methods
read existing plans. Exterior geography, capacities and fixture goods remain
owned by the existing physical plan and ledgers.
"""
from __future__ import annotations

from heapq import heappop, heappush
from math import isqrt

from worldseed.core.coords import WorldPos, split_world
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Position, Vitals
from worldseed.systems.ground_floor import floor_space, align_actor, entrance_point
from worldseed.systems.interior_state import (
    ACTOR_RADIUS, UNIT, InteriorActor, InteriorFurniture, InteriorPlan,
    InteriorRect, InteriorRoom,
)
from worldseed.systems.interior_templates import profile_for, rooms_for_profile
from worldseed.systems.interior_expansion import (
    align_entry, expand_rooms, floor_voids, identify_workshop, station_bay,
)
from worldseed.systems.workshops import STATION_PIECE_ALIASES
from worldseed.systems.building_variants import building_variant
from worldseed.systems.interior_furnishing import furniture_base_piece, furniture_variant, is_bed_piece
from worldseed.systems.npc_schedule import preferred_goal, schedule_at


def furniture_size(piece_id: str) -> tuple[int, int]:
    from worldseed.systems.interior_furnishing import furniture_dimensions
    return furniture_dimensions(piece_id)


def build_interior(structure, door, source_rooms=(), pieces=(), *, shell=None) -> InteriorPlan:
    """Project the prepared shell, keeping the v4 fallback for legacy layouts.

    Every furnishing is a projection of an existing stable plan-piece identity;
    the template supplies space, not extra beds, production or material stocks.
    """
    cells = structure.footprint or [(door.x, door.y)]
    span_x = max(x for x, _ in cells) - min(x for x, _ in cells) + 1
    span_y = max(y for _, y in cells) - min(y for _, y in cells) + 1
    from .interior_templates import ground_layout
    from .trade_interiors import ground_profile
    profile = profile_for(structure)
    profile = (ground_layout(profile, structure) if shell is not None
               else ground_profile(profile, structure.function))
    variant = building_variant(structure)
    width = max(profile["width"], min(30000, span_x * 1500))
    height = max(profile["height"], min(26000, span_y * 1500))
    plan = InteriorPlan(
        "interior:" + structure.uid, structure.uid, door.uid, door.x, door.y,
        door.z, width, height, structure.function.replace("_", " ").title(),
        structure.function, door.owner_uid, version=4, layout_id=profile["id"],
        variant_id=variant["id"] if variant else "",
        floor_material=variant["floor"] if variant else "",
        wall_material=variant["wall"] if variant else "",
    )
    if variant:
        plan.name = variant["name"]
    if plan.function == "prison":
        plan.floor_material, plan.wall_material = "core:floor_slate", "core:wall_fieldstone"
    pieces = sorted((p for p in pieces if p.role in {"fixture", "tile_decor"}), key=lambda p: p.uid)
    station_uid = workshop_uid = None
    if shell is not None and expand_rooms(plan, profile, shell.footprint, source_rooms):
        align_entry(plan, shell)
        station_uid, workshop_uid = station_bay(plan, pieces)
    else:
        plan.rooms, plan.walls, (plan.entry_x, plan.entry_y) = rooms_for_profile(plan.uid, profile, width, height, source_rooms)
    from worldseed.systems.interior_furnishing import place_source_fixture
    from .room_groups import exterior_aprons
    aprons = exterior_aprons(plan, shell)
    fixture_rooms = {uid: i + 1 for i, room in enumerate(sorted(source_rooms, key=lambda r: r.uid)) for uid in room.fixture_ids}
    for piece in pieces:
        w, h = furniture_size(piece.piece_id)
        original_room = plan.rooms[min(len(plan.rooms) - 1, fixture_rooms.get(piece.uid, 1))]
        furnishing = place_source_fixture(plan, piece.piece_id, piece.uid, door.owner_uid,
                                           piece.uid, solid=piece.role == "fixture",
                                           preferred_room_uid=workshop_uid if piece.uid == station_uid else original_room.uid,
                                           width=w, depth=h, aprons=aprons)
        if furnishing is not None:
            plan.furniture.append(furnishing)
    from .frontier_sites import SITES
    if plan.function in SITES:
        furniture = place_source_fixture(plan,"core:frontier_"+plan.function,
            "frontier:"+structure.uid,door.owner_uid,structure.uid,
            preferred_room_uid=plan.rooms[0].uid,width=1650,depth=1000,aprons=aprons)
        if furniture:
            plan.furniture.append(furniture)
    identify_workshop(plan, station_uid, workshop_uid)
    return plan


def position_clear(plan: InteriorPlan, x: int, y: int, radius: int = ACTOR_RADIUS) -> bool:
    if plan.layout_id=='core:modular_home' and not room_at(plan,x,y):
        return False
    if x - radius < 0 or y - radius < 0 or x + radius > plan.width or y + radius > plan.height:
        return False
    actor = InteriorRect(x - radius, y - radius, 2 * radius, 2 * radius)
    if plan.version == 5 and any(actor.overlaps(void) for void in floor_voids(plan)):
        return False
    return not any(actor.overlaps(w) for w in plan.walls) and not any(
        f.solid and actor.overlaps(f) for f in plan.furniture
    )


def move_actor(plan: InteriorPlan, actor: InteriorActor, dx: int, dy: int) -> bool:
    """Axis sliding with small bounded substeps prevents thin-wall tunnelling."""
    dx, dy = max(-4000, min(4000, int(dx))), max(-4000, min(4000, int(dy)))
    count = max(1, (max(abs(dx), abs(dy)) + 89) // 90)
    origin = actor.x, actor.y
    previous_x = previous_y = 0
    for i in range(1, count + 1):
        cumulative_x, cumulative_y = dx * i // count, dy * i // count
        step_x, step_y = cumulative_x - previous_x, cumulative_y - previous_y
        previous_x, previous_y = cumulative_x, cumulative_y
        if position_clear(plan, actor.x + step_x, actor.y):
            actor.x += step_x
        if position_clear(plan, actor.x, actor.y + step_y):
            actor.y += step_y
    return origin != (actor.x, actor.y)


def follow_opening(plan, actor, dx, dy):
    """Guide a blocked cardinal step past a nearby jamb, never across a wall.

    The actor's boots can be level with the gap while one shoulder catches
    its corner. Only assist at a real gap between collinear wall sections.
    Keep both legs of the turn clear, including any intervening furniture.
    """
    if bool(dx)==bool(dy):
        return False
    axis,side = (actor.x,actor.y) if dx else (actor.y,actor.x)
    distance=dx or dy
    forward=axis+distance
    radius=ACTOR_RADIUS
    def along(w):
        if dx:
            return w.x,w.x+w.w,w.y,w.y+w.h
        return w.y,w.y+w.h,w.x,w.x+w.w
    for wall in plan.walls:
        lo,hi,start,end=along(wall)
        if not (forward+radius>lo and forward-radius<hi and side+radius>start and side-radius<end):
            continue
        before=abs(side-start)<abs(side-end)
        destination=start-radius-12 if before else end+radius+12
        shift=destination-side
        if abs(shift)>radius*2:
            continue
        for neighbor in plan.walls:
            a,b,c,d=along(neighbor)
            gap=start-d if before else c-end
            if (a,b)==(lo,hi) and radius*2+24<=gap<=3000:
                break
        else:
            continue
        # Probe with the same collision substeps as direct walking. Even
        # an actor exactly tangent to the jamb can safely slide along it.
        probe=InteriorActor(actor.space_id,actor.x,actor.y)
        move_actor(plan,probe,*((0,shift) if dx else (shift,0)))
        if (probe.y if dx else probe.x)!=destination or not move_actor(plan,probe,dx,dy):
            continue
        sideways=max(-abs(distance),min(abs(distance),shift))
        remaining=round((distance**2-sideways**2)**.5)*(1 if distance>0 else -1)
        moved=move_actor(plan,actor,*((0,sideways) if dx else (sideways,0)))
        if remaining:
            moved=move_actor(plan,actor,*((remaining,0) if dx else (0,remaining))) or moved
        return moved
    return False


def placement_clear(plan: InteriorPlan, rect: InteriorRect, ignore_uid: str = "") -> bool:
    if plan.layout_id=='core:modular_home':
        from .home_furnishings import fits_room
        if not fits_room(plan,rect):return False
    if rect.w <= 0 or rect.h <= 0 or rect.x < 250 or rect.y < 250 or rect.x + rect.w > plan.width - 250 or rect.y + rect.h > plan.height - 250:
        return False
    if plan.version == 5 and any(rect.overlaps(void) for void in floor_voids(plan)):
        return False
    if any(rect.overlaps(w) for w in plan.walls):
        return False
    if any(f.uid != ignore_uid and rect.overlaps(f.rect) for f in plan.furniture):
        return False
    exit_apron = InteriorRect(plan.entry_x - 650, plan.entry_y - 650, 1300, 1300)
    if any(rect.overlaps(InteriorRect(s.x - 250, s.y - 250, s.w + 500, s.h + 500)) for s in plan.stairs):
        return False
    from .interior_furnishing import door_aprons
    return not rect.overlaps(exit_apron) and not any(rect.overlaps(a) for a in door_aprons(plan))


def room_at(plan: InteriorPlan, x: int, y: int) -> InteriorRoom | None:
    return next((room for room in plan.rooms if room.rect.contains(x, y)), None)


def _segment_hits_rect(a: tuple[int, int], b: tuple[int, int], rect: InteriorRect) -> bool:
    # Separating axes are x, y and the normal to the segment. Double the
    # midpoint coordinates to keep this exact for odd fixed-point extents.
    # A tangent to an inflated jamb still blocks the segment.
    return not _visible(a, b, ((rect.x, rect.y, rect.x + rect.w, rect.y + rect.h),))


def _visible(a, b, bounds):
    """Use one segment box for all walls on a visibility graph edge."""
    x, y = a
    u, v = b
    x0, x1 = (x, u) if x <= u else (u, x)
    y0, y1 = (y, v) if y <= v else (v, y)
    dx, dy = u-x, v-y
    for left, top, right, bottom in bounds:
        if left > x1 or top > y1 or right < x0 or bottom < y0:
            continue
        offset = dx*(top+bottom-y-v) - dy*(left+right-x-u)
        if abs(offset) <= (x1-x0)*(bottom-top) + (y1-y0)*(right-left):
            return False
    return True


def _expanded_obstacles(obstacles, radius):
    return tuple((r.x-radius, r.y-radius, r.x+r.w+radius, r.y+r.h+radius) for r in obstacles)


def segment_clear(plan: InteriorPlan, start: tuple[int, int], target: tuple[int, int], radius: int = ACTOR_RADIUS) -> bool:
    if not position_clear(plan, *start, radius) or not position_clear(plan, *target, radius):
        return False
    obstacles = plan.walls + [f for f in plan.furniture if f.solid]
    return _visible(start, target, _expanded_obstacles(obstacles, radius))


def reachable_floor_piles(plan: InteriorPlan, actor: InteriorActor, pile_uid: str = ''):
    """Share the same arm's reach and obstruction checks with the context menu."""
    return tuple(pile for pile in plan.piles
                 if (not pile_uid or pile.uid == pile_uid)
                 and (pile.x-actor.x)**2 + (pile.y-actor.y)**2 <= 1400**2
                 and segment_clear(plan, (actor.x, actor.y), (pile.x, pile.y), radius=1))


def interior_path(plan: InteriorPlan, start: tuple[int, int], target: tuple[int, int], *,
                  walking: bool = False) -> list[tuple[int, int]] | None:
    """Bounded continuous corner visibility graph, shared by every room grammar."""
    if not position_clear(plan, *start) or not position_clear(plan, *target):
        return None
    obstacles = plan.walls + [f for f in plan.furniture if f.solid]
    # Fixture placement has a legacy endpoint-only check for missing floor.
    # Locomotion must route around the cutout or the mover stalls at its edge.
    if walking:
        obstacles.extend(floor_voids(plan))
    # This path search cannot move furnishings. All candidate endpoints are
    # already checked, so inflate obstacles once, not for every graph edge.
    expanded = _expanded_obstacles(obstacles, ACTOR_RADIUS)
    if _visible(start, target, expanded):
        return [target] if start != target else []
    nodes = [start, target]
    clearance = ACTOR_RADIUS + 25
    # A corner can touch an inflated edge, unlike a travelling segment.
    blockers = expanded if walking else expanded + _expanded_obstacles(floor_voids(plan), ACTOR_RADIUS)
    right, bottom = plan.width - ACTOR_RADIUS, plan.height - ACTOR_RADIUS
    modular = plan.layout_id == "core:modular_home"
    for rect in obstacles:
        for px in (rect.x - clearance, rect.x + rect.w + clearance):
            for py in (rect.y - clearance, rect.y + rect.h + clearance):
                if not (ACTOR_RADIUS <= px <= right and ACTOR_RADIUS <= py <= bottom):
                    continue
                if modular and not room_at(plan, px, py):
                    continue
                for x0, y0, x1, y1 in blockers:
                    if x0 < px < x1 and y0 < py < y1:
                        break
                else:
                    nodes.append((px, py))
    # Household plans are bounded; de-duplicate corner nodes before graph work.
    nodes = list(dict.fromkeys(nodes))[:180]
    # Fewer bends alone can send people the long way around a counter.
    # Use the walking metric and a small turn penalty. The heap breaks ties
    # by stable corner index, as does the bounded scan in the Blood kernel.
    def length(a, b):
        return isqrt(int((a[0]-b[0])**2 + (a[1]-b[1])**2))

    remaining = [length(node, target) for node in nodes]
    costs = [float("inf")] * len(nodes)
    costs[0] = 0
    parents, queue, closed = {}, [(remaining[0], 0)], set()
    while queue:
        _, index = heappop(queue)
        if index in closed:
            continue
        if index == 1:
            path = []
            while index:
                path.append(nodes[index])
                index = parents[index]
            return path[::-1]
        closed.add(index)
        for other, destination in enumerate(nodes):
            if other in closed:
                continue
            cost = costs[index] + length(nodes[index], destination) + 60
            if cost >= costs[other] or cost + remaining[other] >= costs[1]:
                continue
            if _visible(nodes[index], destination, expanded):
                parents[other] = index
                costs[other] = cost
                heappush(queue, (cost + remaining[other], other))
    return None


def exit_reachable(plan: InteriorPlan, x: int, y: int) -> bool:
    if plan.layout_id=='core:modular_home':
        from .home_furnishings import lane_access
        return lane_access(plan,x,y) and lane_access(plan,plan.entry_x,plan.entry_y)
    return interior_path(plan, (x, y), (plan.entry_x, plan.entry_y)) is not None


class InteriorSystem:
    def __init__(self, sim):
        self.sim = sim
        self.state = sim.state
        self._actors_by_space: dict[str, set[str]] = {}
        self._storage_by_space: dict[str, dict] = {}
        self._fixture_targets = {}
        self.door_open_until = {}
        self._landing_cache = {}
        self._door_traffic = None
        for container in getattr(self.state,'containers',{}).values():
            if container.interior_space_id and container.interior_furniture_uid:
                self._storage_by_space.setdefault(container.interior_space_id,{})[container.interior_furniture_uid]=container
        for uid, actor in self.state.interior_actors.items():
            self._actors_by_space.setdefault(actor.space_id, set()).add(uid)
        self._last_sight_stamp = None

    def attach_door_traffic(self, system):
        # Independently composed interiors can have a live NPC controller
        # before the enclosing simulation publishes its service attributes.
        self._door_traffic = system

    def current_space(self):
        return floor_space(self.sim, self.current_plan())

    def approach_door(self, tile, fx, fy, dx, dy):
        """Start swinging an unlocked leaf on approach. Crossing rechecks the lock."""
        from worldseed.systems.ground_floor import walk_in_door
        if abs(dx) > abs(dy):
            if not .2 <= fy <= .8:
                return
            dest = tile.moved(1 if dx > 0 else -1, 0)
        else:
            if not .2 <= fx <= .8:
                return
            dest = tile.moved(0, 1 if dy > 0 else -1)
        uid = walk_in_door(self.sim, tile, dest)
        if uid and not self.sim.property_security.blocks_player(dest):
            self._swing(uid)

    def _swing(self, door_uid):
        minute = int(self.sim.clock.minute)
        if len(self.door_open_until) > 64:
            self.door_open_until = {k:v for k,v in self.door_open_until.items() if v >= minute}
        self.door_open_until[door_uid] = minute + 1

    def _landing(self, plan, uid):
        space = floor_space(self.sim, plan)
        if not space or (uid == space.shell.door_uid and not space.shell.building_form.startswith("log_cabin_")):
            return plan.entry_x, plan.entry_y
        key = plan.uid, uid
        if key not in self._landing_cache:
            self._landing_cache[key] = entrance_point(plan, space, uid)
        return self._landing_cache[key]

    def exits(self, plan):
        if plan.floor_index:
            return ()
        space = floor_space(self.sim, plan)
        if not space:
            return ((plan.door_uid, (plan.entry_x, plan.entry_y)),)
        return tuple((uid, point) for uid in space.shell.door_uids
                     if (point := self._landing(plan, uid)) is not None)

    def _nearest_exit(self, plan, actor):
        return min(self.exits(plan), key=lambda row:
                   abs(actor.x-row[1][0]) + abs(actor.y-row[1][1]))

    def remember_player_sight(self, force: bool = False) -> None:
        """Persist only conservatively seen floor cells at gameplay boundaries.

        No GPU, rendering, input, or save path can cause new exploration.
        A 250-unit movement / 10-minute stamp avoids repeating full LOS
        queries on every small continuous motion substep.
        """
        actor, plan = self.player_presence(), self.current_plan()
        if actor is None or plan is None:
            return
        minute = int(self.sim.clock.minute)
        stamp = (plan.uid, actor.x//250, actor.y//250, minute//10)
        if not force and stamp == self._last_sight_stamp:
            return
        from worldseed.systems.illumination import indoor_sources, interior_ambient
        from worldseed.systems.interior_visibility import (
            visible_floor_rects, remember_floor_rects, MAX_MEMORY_CELLS, GRID)
        # Skip unsupported/modded gigantic interiors rather than scanning them.
        cols = (plan.width + 499)//500
        rows = (plan.height + 499)//500
        modular=plan.layout_id=='core:modular_home'
        if not modular and not 0 < cols*rows <= MAX_MEMORY_CELLS:
            return
        ambient = interior_ambient(getattr(self.sim, 'environment', None), minute, plan)
        from .workroom_doors import sight_plan
        found = visible_floor_rects(sight_plan(self.sim,plan), actor.x, actor.y, minute, ambient, indoor_sources(plan,self.sim))
        remember_floor_rects(plan,found)
        from worldseed.systems.interior_state import InteriorObservation
        from worldseed.systems.interior_furnishing import furniture_visual
        # Each admitted fragment lies inside one grid cell. Check only
        # overlapping rows, then the exact fragment, so longer sight does
        # not require scanning the whole room for every furnishing and wall.
        sight_rows={}
        for rect in found:
            sight_rows.setdefault(rect[1]//GRID,[]).append(rect)
        first=min(sight_rows,default=0)
        last=max(sight_rows,default=-1)
        def seen(x,y,w,h):
            return any(x < c and x+w > a and y < d and y+h > b
                       for row in range(max(first,y//GRID),min(last,(y+h-1)//GRID)+1)
                       for a,b,c,d in sight_rows.get(row,()))
        # Clear stale records only where the player can observe the old place.
        # Unseen rearrangement/removal remains last-seen knowledge until a
        # later gameplay observation. Inventories and actors are never saved.
        observed={row.uid:row for row in plan.observed_objects
                  if not seen(row.x,row.y,row.w,row.h)}
        from .trade_interiors import orientation
        for fixture in (plan.furniture if modular else plan.furniture[:512]):
            if seen(fixture.x,fixture.y,fixture.w,fixture.h):
                style=furniture_visual(fixture.piece_id)
                observed[fixture.uid]=InteriorObservation(fixture.uid,'furniture',fixture.piece_id,
                    fixture.x,fixture.y,fixture.w,fixture.h,
                    style['height_ratio'],style['flat'],bool(fixture.solid),orientation(plan,fixture))
        for stair in plan.stairs[:32]:
            if seen(stair.x,stair.y,stair.w,stair.h):
                observed[stair.uid]=InteriorObservation(stair.uid,'stairs',stair.direction,
                    stair.x,stair.y,stair.w,stair.h,flat=True)
        if plan.floor_index == 0 and seen(plan.entry_x-500,plan.entry_y-700,1000,900):
            observed[plan.door_uid]=InteriorObservation(plan.door_uid,'exit','wood_open',
                plan.entry_x-500,plan.entry_y-700,1000,900)
        plan.observed_objects=sorted(observed.values(),key=lambda row:row.uid)[:672]
        def borders_sight(wall):
            return seen(wall.x-250,wall.y-250,wall.w+500,wall.h+500)
        # Last-seen wall geometry also survives unseen destruction. Only an
        # observation beside the old position may clear or replace a record.
        known_walls={(w.x,w.y,w.w,w.h):w for w in (plan.observed_walls or ())
                     if not borders_sight(w)}
        for wall in (plan.walls if modular else plan.walls[:256]):
            if borders_sight(wall):
                key=(wall.x,wall.y,wall.w,wall.h)
                known_walls[key]=InteriorRect(*key)
        plan.observed_walls=[known_walls[key] for key in sorted(known_walls)[:256]]
        self._last_sight_stamp = stamp

    def player_presence(self) -> InteriorActor | None:
        return self.state.interior_actors.get("player")

    def current_plan(self) -> InteriorPlan | None:
        actor = self.player_presence()
        return self.state.interiors.get(actor.space_id) if actor else None

    def actors_in_space(self, space_id: str):
        return tuple((uid, self.state.interior_actors[uid]) for uid in sorted(self._actors_by_space.get(space_id, ()))
                     if uid in self.state.interior_actors and self.state.interior_actors[uid].space_id == space_id)

    def _put_actor(self, uid: str, actor: InteriorActor) -> None:
        previous = self.state.interior_actors.get(uid)
        if previous is not None:
            self._actors_by_space.get(previous.space_id, set()).discard(uid)
        self.state.interior_actors[uid] = actor
        self._actors_by_space.setdefault(actor.space_id, set()).add(uid)

    def _remove_actor(self, uid: str) -> None:
        actor = self.state.interior_actors.pop(uid, None)
        if actor:
            self._actors_by_space.get(actor.space_id, set()).discard(uid)
            # Exit callers set the authoritative exterior landing before
            # removing presence. Refresh its locator at the same boundary.
            npc = self.state.npcs.get(uid)
            if npc and hasattr(npc, 'fx'):
                npc.fx = npc.fy = .5
            self._refresh_npc_index(uid)

    def _refresh_npc_index(self, uid: str) -> None:
        npc = getattr(self.state, "npcs", {}).get(uid)
        index_npc = getattr(self._door_traffic or getattr(self.sim, "npcs", None), "_index_npc", None)
        if npc is not None and callable(index_npc):
            index_npc(npc)

    def room_at(self, x: int, y: int) -> InteriorRoom | None:
        plan = self.current_plan()
        return room_at(plan, x, y) if plan else None

    def hit_test(self, x: int, y: int) -> InteriorFurniture | None:
        plan = self.current_plan()
        return next((f for f in reversed(plan.furniture) if f.rect.contains(x, y)), None) if plan else None

    def container_for_furniture(self, furniture_uid: str):
        """Observe the current building's real inventory binding, in O(1)."""
        plan=self.current_plan()
        return self._storage_by_space.get(plan.uid,{}).get(str(furniture_uid)) if plan else None

    def container_in_reach(self, container_uid: str, reach: int = 1800) -> bool:
        plan=self.current_plan()
        if plan is None:return False
        if plan.function == "market" and not plan.floor_index:
            from . import workroom_doors
            market = workroom_doors.stock(self.sim,plan)
            if market and market.uid==str(container_uid) and market.locked:
                if workroom_doors.gate_reach(self.sim,plan,market,reach):
                    return True
        return any(c.uid==str(container_uid) and self.furniture_in_reach(uid,reach)
                   for uid,c in self._storage_by_space.get(plan.uid,{}).items())

    def _bind_storage(self, plan) -> None:
        from worldseed.systems.interior_storage import bind_storage
        self._storage_by_space[plan.uid]=bind_storage(plan,self.state.containers.values(),
                                                    (actor for _,actor in self.actors_in_space(plan.uid)))

    def station_ids_near_player(self) -> set[str]:
        """Observe recipe station aliases within continuous indoor reach.

        This reads only the currently occupied persisted plan, never prepares
        another building or exposes stations through interior partitions.
        """
        plan, actor = self.current_plan(), self.player_presence()
        if plan is None or actor is None:
            return set()
        reserved = self._reserved_furniture_uids(plan)
        return {station_id for furnishing in plan.furniture
                if (station_id := STATION_PIECE_ALIASES.get(furnishing.piece_id))
                and station_id in self.sim.registry.structures
                and furnishing.uid not in reserved
                and self._furniture_reachable(plan, actor, furnishing, 1800)}

    def _reserved_furniture_uids(self, plan: InteriorPlan, *, working=False) -> set[str]:
        """Read reservations through physically present workers' task links.

        This deliberately avoids scanning the world's NPC or reservation
        collections whenever a retained crafting panel refreshes. A worker's
        existing reservation remains the sole activity authority.
        """
        now = int(getattr(getattr(self.sim, "clock", None), "minute", 0))
        busy = set()
        npcs = getattr(self.state, "npcs", {})
        reservations = getattr(self.state, "activity_reservations", {})
        for uid, actor in self.actors_in_space(plan.uid):
            if uid == "player":
                continue
            npc = npcs.get(uid)
            if npc is None:
                continue
            for task in getattr(npc, "tasks", ()):
                row = reservations.get(str(task.get("reservation_uid", "")))
                if (row is not None and row.actor_uid == uid
                        and row.status in {"reserved", "active"}
                        and (not working or (row.status == "active" and npc.alive
                             and row.started_minute <= now < row.started_minute+row.duration_minutes))
                        and row.metadata.get("space_id") == plan.uid
                        and (row.expires_minute < 0 or now <= row.expires_minute)):
                    busy.add(row.target_uid)
        return busy

    def furniture_use_status(self, furniture_uid: str) -> str:
        """Observe reach and exclusive use without advancing an activity."""
        plan, actor = self.current_plan(), self.player_presence()
        if plan is None or actor is None:
            return "unavailable"
        furnishing = next((f for f in plan.furniture if f.uid == furniture_uid), None)
        if furnishing is None:
            return "unavailable"
        if not self._furniture_reachable(plan, actor, furnishing, 1800):
            return "out_of_reach"
        if plan.function == "inn" and is_bed_piece(furnishing.piece_id):
            from .taverns import booked
            if not booked(self.sim, plan, furniture_uid):
                return "unrented"
        if furnishing.piece_id == "core:hospital_bed_piece":
            if any(guest.action == "receiving care" and self._furniture_reachable(plan,guest,furnishing,550)
                   for _,guest in self.actors_in_space(plan.uid)):
                return "busy"
        if furnishing.uid in self._reserved_furniture_uids(plan):
            return "busy"
        return "available"

    def furniture_in_reach(self, furniture_uid: str, reach: int = 1800) -> bool:
        """Observe actual furniture reach in the player's current space."""
        plan, actor = self.current_plan(), self.player_presence()
        if plan is None or actor is None:
            return False
        if plan.function=="prison" and furniture_uid==plan.uid+":furnishing:evidence":
            # The barred gate is a live door, not a static wall. Do not
            # let a long reach open the coffer from the corridor.
            from .watch_evidence import room_in
            room = room_in(plan)
            if not room or not room.rect.contains(actor.x,actor.y):
                return False
        furnishing = next((f for f in plan.furniture if f.uid == furniture_uid), None)
        return bool(furnishing and self._furniture_reachable(plan, actor, furnishing, max(0, int(reach))))

    def stairs_target(self, stair_uid: str):
        """Observe a prepared stair endpoint without creating another level."""
        plan = self.current_plan()
        if plan is None:
            return None
        stair = next((s for s in plan.stairs if s.uid == stair_uid), None)
        target = self.state.interiors.get(stair.target_space_id) if stair else None
        return (stair, target) if target and target.building_id == plan.building_id else None

    def _transfer_stairs(self, uid: str, actor: InteriorActor, stair) -> bool:
        source = self.state.interiors.get(actor.space_id)
        target = self.state.interiors.get(stair.target_space_id)
        if (source is None or target is None or source.building_id != target.building_id
                or not position_clear(target, stair.target_x, stair.target_y)):
            return False
        reverse_direction = "down" if stair.direction == "up" else "up"
        if not any(back.target_space_id == source.uid and back.direction == reverse_direction
                   for back in target.stairs):
            return False
        self._actors_by_space.get(actor.space_id, set()).discard(uid)
        actor.space_id, actor.x, actor.y = target.uid, stair.target_x, stair.target_y
        actor.target_x = actor.target_y = None
        actor.waypoints.clear()
        actor.action = "arriving"
        self._actors_by_space.setdefault(target.uid, set()).add(uid)
        align_actor(self.sim, target, uid, actor)
        if uid == "player":
            self.remember_player_sight(force=True)
        return True

    def use_stairs(self, stair_uid: str) -> str:
        endpoint = self.stairs_target(stair_uid)
        actor, plan = self.player_presence(), self.current_plan()
        if endpoint is None or actor is None or plan is None:
            return "Those stairs are not in this interior."
        stair, target = endpoint
        if not self._furniture_reachable(plan, actor, stair, 1300):
            return "Move closer to the stairs first."
        if not self._transfer_stairs("player", actor, stair):
            return "The stair landing is obstructed."
        return f"You go {stair.direction} to floor {target.floor_index + 1} of {target.name.lower()}."

    def _prepare(self, door, *, player_entry=False) -> InteriorPlan | None:
        space_id = "interior:" + door.property_id
        homestead = getattr(self.sim, "homestead", None)
        site = homestead.completed(door.property_id) if homestead is not None else None
        if site is not None:
            from worldseed.systems.homestead_access import structure_projection
            from worldseed.systems.homestead_blueprints import catalog, door_uid
            if door.uid != door_uid(site):
                return None
            plan = self.state.interiors.get(space_id)
            if plan is None and 'rooms' in site:
                from .home_design import prepare_plan
                plan = prepare_plan(self.sim, site)
            if plan is None:
                plan = build_interior(structure_projection(site), door)
                plan.name = catalog()[0][site["home_id"]]["name"]
                # The construction depot pays for a shell. Furnishings and
                # their goods must be authored through later player actions.
                plan.furnishing_version = 2
                self.state.interiors[space_id] = plan
            plan.exterior_x, plan.exterior_y, plan.exterior_z = door.x, door.y, door.z
            self._bind_storage(plan)
            return plan
        physical = self.sim.settlement_physicalization
        structure = physical.structure_by_id(door.property_id)
        if structure is None or structure.destroyed or not structure.enclosed:
            return None
        # The plan, its furnishing seed and ownership do not depend on
        # which door was first used. Secondary doors share that same floor.
        shell = getattr(physical, "shell_at", lambda pos: None)(WorldPos(door.x,door.y,door.z))
        if shell and shell.door_uid and shell.door_uid != door.uid:
            door = self.sim.property_security.door_by_id(shell.door_uid) or door
        if getattr(getattr(self.sim, "world", None), "settlement_plan_version", 0) < 14:
            shell = None
        existing = self.state.interiors.get(space_id)
        if existing:
            # A returned player can adopt the larger floor only after a
            # detached, all-or-nothing fit. NPC visits never remodel a room.
            existing.exterior_x,existing.exterior_y,existing.exterior_z=door.x,door.y,door.z
            profile = profile_for(structure, variant_id=existing.variant_id)
            if (player_entry and shell and existing.version == 4
                    and not self._actors_by_space.get(space_id)):
                from worldseed.systems.interior_refit import refit_unoccupied
                prop = getattr(self.state, "properties", {}).get(door.property_id)
                if (door.owner_uid != "player" and getattr(prop, "owner_uid", "") != "player"
                        and "player" not in getattr(prop, "occupants", ())):
                    candidate = refit_unoccupied(existing, shell, profile, self.sim.registry)
                    if candidate is not None:
                        space = floor_space(self.sim, candidate)
                        if space and all(entrance_point(candidate, space, uid) is not None
                                         for uid in shell.door_uids):
                            self._landing_cache.clear()
                            self.state.interiors[space_id] = existing = candidate
                            physical.register_interior(existing)
            from worldseed.systems.interior_floors import prepare_floors
            floors = prepare_floors(self, existing, structure, profile)
            self._bind_storage(existing)
            self._furnish_prepared(floors)
            return existing
        skeleton = physical.skeleton_for(door.settlement_id)
        if skeleton is None:
            return None
        rooms = [r for r in skeleton.rooms if r.structure_plan_id == structure.uid]
        pieces = [p for p in skeleton.pieces if p.structure_plan_id == structure.uid]
        floors = self._new_floors(structure, door, rooms, pieces, shell)
        self._furnish_prepared(floors)
        register=getattr(physical,'register_interior',None)
        if register is not None:
            for floor in floors:register(floor)
        return floors[0]

    def _new_floors(self, structure, door, rooms, pieces, shell):
        """Prepare geometry before adding household goods or registering fixtures."""
        plan = build_interior(structure, door, rooms, pieces, shell=shell)
        self.state.interiors[plan.uid] = plan
        from worldseed.systems.interior_floors import prepare_floors
        floors = prepare_floors(self, plan, structure,
                                profile_for(structure, variant_id=plan.variant_id), new_ground=True)
        self._bind_storage(plan)
        return floors

    def _furnish_prepared(self, floors) -> None:
        from worldseed.systems.interior_furnishing import furnish_plan
        from worldseed.systems.furniture_storage import materialize_storage
        from worldseed.systems.household_goods import supply_floor
        for floor in floors:
            if floor.function == "ship_deck":
                continue  # The freight ledger is the only source of a hull's goods.
            from .trade_interiors import programs
            workplace = floor.function in programs() and floor.owner_uid != "player"
            if workplace and floor.function == "inn" and floor.floor_index and floor.furnishing_version >= 3:
                from .taverns import clear_legacy_landing
                clear_legacy_landing(self,floor)
            target = 3 if workplace else 2
            if floor.furnishing_version < target:
                from .room_groups import exterior_aprons
                space = floor_space(self.sim, floor)
                furnish_plan(floor, self.sim.registry, (a for _, a in self.actors_in_space(floor.uid)),
                             aprons=exterior_aprons(floor, space.shell if space else None))
                floor.furnishing_version = target
            # Furnishings on every prepared floor share the same inventory
            # objects as player storage, theft, household supply and NPC hauling.
            self._bind_storage(floor)
            materialize_storage(self.state,floor,self.sim.registry)
            self._bind_storage(floor)
            supply_floor(self.sim, floor, self._storage_by_space[floor.uid])
            if floor.function == "market" and not floor.floor_index:
                from .market_counter import stock_room
                stock_room(self.sim,floor,self._storage_by_space[floor.uid])

    def enter(self, door_uid: str) -> str:
        if self.player_presence():
            return "You are already indoors."
        security = self.sim.property_security
        door = security.door_by_id(door_uid)
        if door is None or door.role != "entrance":
            return "That is not a building entrance."
        pos = self.sim.player_pos
        if pos.z != door.z or abs(pos.x - door.x) + abs(pos.y - door.y) > 1:
            return "Move next to the entrance first."
        homestead = getattr(self.sim, "homestead", None)
        site = homestead.completed(door.property_id) if homestead is not None else None
        if site is not None:
            from worldseed.systems.homestead_blueprints import doorway
            if (pos.x, pos.y, pos.z) != doorway(site)[1]:
                return "Approach the cabin's outside doorway first."
        if security.blocks_actor(WorldPos(door.x, door.y, door.z), "player"):
            return "The door is locked. Knock, use your key, or unlock it first."
        plan = self._prepare(door, player_entry=True)
        if plan is None:
            return "This open-air structure has no enclosed interior."
        entry = dict(self.exits(plan)).get(door_uid)
        if entry is None or not position_clear(plan, *entry):
            return "The inside landing is obstructed."
        player = InteriorActor(plan.uid, *entry)
        self._put_actor("player", player)
        self._swing(door_uid)
        align_actor(self.sim, plan, 'player', self.player_presence())
        if self.current_space():
            self.sim._visible_tile_set = set()
            self.sim._refresh_combat_candidates()
        self.remember_player_sight(force=True)
        notice = getattr(security, "note_interior_entry", None)
        from worldseed.systems.housing import note_entry
        note_entry(self.sim, plan)
        messages = notice(plan, int(self.sim.clock.minute), getattr(self.sim, "stealth", None)) if notice else []
        return f"You enter the {plan.name.lower()}. WASD moves freely. Right-click people or furniture to interact." + (" " + " ".join(messages) if messages else "")

    def _exterior_landing(self, plan: InteriorPlan, actor_uid: str = "player", door_uid: str = "") -> WorldPos | None:
        world = self.sim.world
        homestead = getattr(self.sim, "homestead", None)
        site = homestead.completed(plan.building_id) if homestead is not None else None
        frontage_lookup = getattr(self.sim.settlement_physicalization, "frontage_for", None)
        space = floor_space(self.sim, plan)
        door_uid = door_uid or plan.door_uid
        if space and site is None:
            frontage = frontage_lookup(plan.building_id, door_uid)
        else:
            frontage = frontage_lookup(plan.building_id) if frontage_lookup else None
        if space and site is None:
            candidates = [frontage] if frontage else []
            if actor_uid == "player":
                # A corner can border roads on two sides. Use the outward
                # normal of the actual doorway rather than the nearest road.
                x,y,dx,dy = space.threshold(door_uid)
                candidates = [WorldPos(x+dx,y+dy,plan.exterior_z)]
        elif site is not None:
            from worldseed.systems.homestead_blueprints import doorway
            candidates = [WorldPos(*doorway(site)[1])]
        else:
            candidates = ([frontage] if frontage else []) + [WorldPos(plan.exterior_x + dx, plan.exterior_y + dy, plan.exterior_z) for dx, dy in ((0, 0), (0, 1), (-1, 0), (1, 0), (0, -1))]
        # A resident standing in the doorway must not imprison a visitor.
        # Search a SMALL prepared frontage apron after normal exits, never
        # skipping blocked terrain/locks or generating an unseen world cell.
        # For player egress only; NPC delivery/entry keeps its exact portal.
        if actor_uid == "player" and site is None and not space:
            origins=tuple(dict.fromkeys(p for p in candidates if p is not None))
            for distance in (2,3):
                for base in origins[:2]:
                    for dy in range(-distance,distance+1):
                        dx=distance-abs(dy)
                        for sx in ((-dx,dx) if dx else (0,)):
                            candidates.append(WorldPos(base.x+sx,base.y+dy,base.z))
        for pos in dict.fromkeys(candidates):
            if pos is None:
                continue
            if site is not None and not homestead._prepared(pos):
                continue
            if (actor_uid == 'player' and site is None and not space and pos not in origins
                    and self.sim.settlement_physicalization.shell_at(pos) is not None):
                continue  # never recover through a neighbor's roof/occupied shell
            key, lx, ly = split_world(pos)
            chunk = world.cache.peek(key)
            if chunk is None:
                continue
            terrain = self.sim.registry.terrain(self.sim.registry.terrain_id(chunk.get(lx, ly)))
            if not terrain.passable or "water" in terrain.tags:
                continue
            if not self.sim.building.passable(pos, True):
                continue
            if not self.sim.environment.fluid_passable(pos):
                continue
            if self.sim.resources.blocks_movement(pos) and not self.sim.settlement_physicalization.clears_natural_feature(pos):
                continue
            actors = self._door_traffic or getattr(self.sim, "npcs", None)
            nearby = getattr(actors, "nearby_npcs", None)
            # Cabins have one legal landing. A visitor may have arrived since
            # the last AI index update, so validate that one tile against the
            # live roster. Village apron searches keep their bounded lookup.
            residents = nearby(pos, 0) if nearby and site is None else self.state.npcs.values()
            if any(n.alive and n.uid != actor_uid and n.uid not in self.state.interior_actors
                   and (n.x, n.y, n.z) == (pos.x, pos.y, pos.z) for n in residents):
                # A household can share one threshold even without a mapped
                # floor. A second departure needs the first person to take a
                # legal adjacent step, never to be overwritten or skipped.
                planner = getattr(self.sim.settlement_physicalization, "skeleton_planner", None)
                landing = space or (actor_uid != "player" and site is None and pos == frontage
                                    and getattr(planner, "version", 0) >= 21)
                step = getattr(actors, "step_aside", None)
                if not (landing and step and step(pos, self.sim.clock.minute, leaving=True)):
                    if actor_uid != "player" and pos == frontage and hasattr(actors, "yield_doorway"):
                        actors.yield_doorway(pos, self.sim.clock.minute)
                    continue
            nearby_animals = getattr(self.state.creatures, "near_rect", None)
            animals = (nearby_animals(pos.x, pos.y, pos.x, pos.y, pos.z)
                       if nearby_animals else self.state.creatures.values())
            if any(c.hp > 0 and (c.x, c.y, c.z) == (pos.x, pos.y, pos.z) for c in animals):
                continue
            if actor_uid != "player" and not self.player_presence() and pos == self.sim.player_pos:
                continue
            # Egress may pass the building's own locked threshold; an unrelated
            # adjoining door still follows actor-specific security.
            other_door = self.sim.property_security.door_at(pos)
            if (other_door and other_door.property_id != plan.building_id
                    and self.sim.property_security.blocks_actor(pos, actor_uid)):
                continue
            if space:
                self._swing(door_uid)
            return pos
        return None

    def exit(self, *, escort=False) -> str:
        plan, actor = self.current_plan(), self.player_presence()
        if not plan or not actor:
            return "You are already outside."
        if plan.floor_index:
            return "Take the stairs down to the ground-floor entrance first."
        uid, (ex, ey) = self._nearest_exit(plan, actor)
        if (abs(actor.x-ex)+abs(actor.y-ey) > 1300
                or not segment_clear(plan, (actor.x,actor.y), (ex,ey))):
            return "Walk to the exit doorway first."
        if plan.function == "ship_deck":
            from .ship_deck import disembark
            return disembark(self.sim, plan)
        space = self.current_space()
        landing = self._exterior_landing(plan, door_uid=uid)
        if landing is None:
            return "The outside landing is blocked or not prepared; you cannot exit there."
        if escort and space:
            from . import lock_rounds
            landing = lock_rounds.clear_threshold(self.sim, landing, space.threshold(uid))
        self.sim.entities.get(self.sim.player_id, Position).value = landing
        self._remove_actor("player")
        if space:
            _, _, dx, dy = space.threshold(uid)
            self.state.player_fx, self.state.player_fy = .5-.32*dx, .5-.32*dy
            self.sim._discover(landing)
            self.sim._refresh_combat_candidates()
        notice = getattr(self.sim.property_security, "note_interior_exit", None)
        messages = notice(plan, int(self.sim.clock.minute)) if notice else []
        return "You step outside." + (" " + " ".join(messages) if messages else "")

    def move_player(self, dx: int, dy: int, *, step: int = 180) -> str:
        plan, actor = self.current_plan(), self.player_presence()
        if not plan or not actor:
            return "You are not indoors."
        dx, dy = max(-1, min(1, int(dx))), max(-1, min(1, int(dy)))
        space = self.current_space()
        if space and not plan.floor_index and (dx or dy):
            uid, (ex,ey) = self._nearest_exit(plan, actor)
            _, _, ox, oy = space.threshold(uid)
            if (ox*dx+oy*dy > 0 and abs(actor.x-ex)+abs(actor.y-ey) <= 850
                    and segment_clear(plan, (actor.x,actor.y), (ex,ey))):
                return self.exit()
        if dx and dy:step = round(step * .70710678)
        old_x, old_y = actor.x, actor.y
        moved = move_actor(plan, actor, dx * step, dy * step)
        if not moved:
            moved = follow_opening(plan,actor,dx*step,dy*step)
        if moved and plan.function in ("market","inn"):
            from .workroom_doors import crossing
            if crossing(self.sim,plan,(old_x,old_y),actor):
                actor.x,actor.y=old_x,old_y
                if plan.function == "inn":
                    return "Guest room locked. Rent a room from the innkeeper downstairs."
                return "Stock room locked. Right-click the door to inspect or pick it."
        if moved and plan.function in ("prison","stockade"):
            from .custody import locked
            if locked(self.sim,plan,(old_x,old_y),actor):
                actor.x,actor.y=old_x,old_y
                return "The cell is locked."
        actor.action = "walking" if moved else "idle"
        if moved:
            from .workroom_doors import approach
            approach(self,plan,actor,(old_x,old_y),"player")
            # Contact may slide along just one axis. Persist the accepted
            # direction just as we do for NPCs on the same indoor floor.
            align_actor(self.sim, plan, 'player', actor)
            self.state.player_facing_dx = (actor.x>old_x)-(actor.x<old_x)
            self.state.player_facing_dy = (actor.y>old_y)-(actor.y<old_y)
            self.remember_player_sight()
            # Free movement bypasses the command clock. Check each crossed
            # metre, just as an outdoor step does, never on a render frame.
            if (actor.x//UNIT,actor.y//UNIT) != (old_x//UNIT,old_y//UNIT):
                from .stealth_response import notice
                notice(self.sim,moved=True)
                if getattr(self.state,"player_trespass_property_id",""):
                    for message in self.sim.property_security.update_response(
                            self.sim.player_pos,self.sim.clock.minute,self.sim.stealth):
                        self.sim._message(message)
        # A held movement key can contact the same wall each frame.
        # The actor stopping already conveys that collision.
        return ""

    def rearrange(self, furniture_uid: str, x: int, y: int) -> str:
        plan, actor = self.current_plan(), self.player_presence()
        if not plan or not actor:
            return "You must be indoors to move furniture."
        furniture = next((f for f in plan.furniture if f.uid == furniture_uid), None)
        if furniture is None:
            return "That furnishing is not in this interior."
        if not self.can_rearrange(furniture):
            return "Only the owner may rearrange this furnishing."
        if any(row.target_uid == furniture.uid and row.status in {"reserved", "active"}
               for row in self.state.activity_reservations.values()):
            return "That work station is reserved; wait until its current activity finishes."
        if not self._furniture_reachable(plan, actor, furniture, 1800):
            return "Move closer to the furnishing first."
        rect = InteriorRect(int(x), int(y), furniture.w, furniture.h)
        if not placement_clear(plan, rect, furniture.uid):
            return "The furnishing would overlap a wall, another furnishing, or the exit."
        old = furniture.x, furniture.y
        furniture.x, furniture.y = rect.x, rect.y
        # Furniture cannot bury an occupant or strand any room behind a blocked
        # passage. All actors in this room share the same collision authority.
        occupants = self.actors_in_space(plan.uid)
        safe = all(position_clear(plan, a.x, a.y) and exit_reachable(plan, a.x, a.y) for _, a in occupants)
        if plan.layout_id!='core:modular_home':
            safe = safe and all(exit_reachable(plan, r.rect.x + r.rect.w // 2, r.rect.y + r.rect.h - 400) for r in plan.rooms)
        safe = safe and all(position_clear(plan,*point) and exit_reachable(plan,*point)
                            for _,point in self.exits(plan))
        if not safe:
            furniture.x, furniture.y = old
            return "That placement would block an occupant or a room's route to the exit."
        return "You reposition the furnishing freely."

    def can_rearrange(self, furniture: InteriorFurniture) -> bool:
        plan = self.current_plan()
        if plan is None:
            return False
        prop = getattr(self.state, "properties", {}).get(plan.building_id)
        # Ownership changes after an interior was first entered must not leave
        # a stale furniture snapshot granting or denying permission forever.
        if prop is not None:
            return prop.owner_uid == "player" and not getattr(prop, "occupants", ())
        return furniture.owner_uid == "player" or plan.owner_uid == "player"

    @staticmethod
    def _distance(actor: InteriorActor, furniture: InteriorFurniture) -> int:
        dx = max(furniture.x - actor.x, 0, actor.x - furniture.x - furniture.w)
        dy = max(furniture.y - actor.y, 0, actor.y - furniture.y - furniture.h)
        return isqrt(dx * dx + dy * dy)

    @classmethod
    def _furniture_reachable(cls, plan: InteriorPlan, actor: InteriorActor, furniture: InteriorFurniture, reach: int) -> bool:
        if cls._distance(actor, furniture) > reach:
            return False
        nearest = (max(furniture.x, min(actor.x, furniture.x + furniture.w)),
                   max(furniture.y, min(actor.y, furniture.y + furniture.h)))
        return not any(_segment_hits_rect((actor.x, actor.y), nearest, wall) for wall in plan.walls)

    def interact(self, furniture_uid: str) -> str:
        plan, actor = self.current_plan(), self.player_presence()
        if not plan or not actor:
            return "You are not indoors."
        furniture = next((f for f in plan.furniture if f.uid == furniture_uid), None)
        if furniture is None:
            return "That furnishing is not in this room."
        if not self._furniture_reachable(plan, actor, furniture, 1500):
            return "Move closer to interact with the furnishing."
        container=self.container_for_furniture(furniture_uid)
        if container is not None:
            from .furniture_storage import lockable
            if not lockable(container):
                return f"{container.name}: open storage. Right-click to open or inspect it."
            return f"{container.name}: {'locked' if container.locked else 'unlocked'} storage. Right-click to open or inspect it."
        definition = self.sim.registry.settlement_pieces.get(furniture.piece_id)
        name = definition.name if definition else furniture.piece_id.split(":")[-1].replace("_", " ")
        if plan.function == "inn" and is_bed_piece(furniture.piece_id):
            if self.furniture_use_status(furniture_uid) != "available":
                return "This bed is reserved. Ask the innkeeper downstairs about a room."
            return "This is your bed. Choose Sleep to rest until checkout or for up to 12 hours."
        if is_bed_piece(furniture.piece_id) or any(word in furniture_base_piece(furniture.piece_id) for word in ("chair", "bench", "stool")):
            vitals = self.sim.entities.get(self.sim.player_id, Vitals)
            if vitals:
                vitals.stamina = min(100, vitals.stamina + 5)
                vitals.pain = max(0, vitals.pain - 1)
            actor.action = "resting"
            return f"You rest on the {name.lower()}."
        if not furniture.source_uid:
            if "hearth" in furniture.piece_id or "brazier" in furniture.piece_id:
                return f"{name}: a domestic fireside, not a second productive workshop or a free fuel source."
            if "washbasin" in furniture.piece_id:
                return f"{name}: washing needs water and supplies; it cannot create drinking water or heal wounds."
            if "desk" in furniture.piece_id or "shelf" in furniture.piece_id:
                return f"{name}: a household reading and organizing place. Books and stored items remain in their real inventories."
            return f"{name}: household furnishing. You can freely reposition it if you own this home."
        return f"{name}. This is the original building fixture, not a duplicate source of goods."

    def _npc_entry_point(self,plan:InteriorPlan,door_uid="")->tuple[int,int]|None:
        """Find an accessible free arrival point so residents do not stack."""
        entry = self._landing(plan, door_uid or plan.door_uid)
        if entry is None:
            return None
        gap=ACTOR_RADIUS*3
        for dx,dy in ((0,0),(gap,0),(-gap,0),(0,gap),(0,-gap),
                      (gap,gap),(-gap,gap),(gap,-gap),(-gap,-gap)):
            x,y=entry[0]+dx,entry[1]+dy
            if not segment_clear(plan, entry, (x,y)):continue
            if any(abs(a.x-x)<ACTOR_RADIUS*2+40 and abs(a.y-y)<ACTOR_RADIUS*2+40
                   for _,a in self.actors_in_space(plan.uid)):continue
            return x,y
        return None

    def enter_npc(self, npc, door_uid: str) -> bool:
        """Home arrival uses the same physical door and lock authority as players."""
        if npc.uid in self.state.interior_actors:
            return False
        security = self.sim.property_security
        door = security.door_by_id(door_uid)
        if door is None or door.role != "entrance" or door.property_id != npc.home_id:
            return False
        if (npc.z != door.z or abs(npc.x - door.x) + abs(npc.y - door.y) > 1
                or security.blocks_actor(WorldPos(door.x, door.y, door.z), npc.uid)):
            return False
        homestead = getattr(self.sim, "homestead", None)
        site = homestead.completed(door.property_id) if homestead is not None else None
        if site is not None:
            from worldseed.systems.homestead_blueprints import doorway
            if (npc.x, npc.y, npc.z) != doorway(site)[1]:
                return False
        plan = self._prepare(door)
        if plan is None or plan.function not in {"residence", "inn", "barracks", "outskirt_camp"}:
            return False
        entry=self._npc_entry_point(plan, door_uid)
        if entry is None:return False
        minute = int(self.sim.clock.minute)
        self._put_actor(npc.uid, InteriorActor(plan.uid, entry[0], entry[1], action="arriving", last_need_minute=minute))
        npc.x, npc.y, npc.z = door.x, door.y, door.z
        self._swing(door_uid)
        align_actor(self.sim, plan, npc.uid, self.state.interior_actors[npc.uid])
        self._refresh_npc_index(npc.uid)
        return True

    def prepare_workplace(self, building_id: str, door_uid: str = "") -> InteriorPlan | None:
        security = self.sim.property_security
        door = security.door_by_id(door_uid) if door_uid else next((d for d in security.doors_for_property(building_id) if d.role == "entrance"), None)
        if door is None or door.property_id != building_id:
            return None
        return self._prepare(door)

    @staticmethod
    def fixture_faces(fixture):
        distance = ACTOR_RADIUS + 70
        return ((fixture.x + fixture.w // 2, fixture.y + fixture.h + distance),
                (fixture.x + fixture.w + distance, fixture.y + fixture.h // 2),
                (fixture.x + fixture.w // 2, fixture.y - distance),
                (fixture.x - distance, fixture.y + fixture.h // 2))

    @staticmethod
    def fixture_use_position(plan: InteriorPlan, fixture: InteriorFurniture | None) -> tuple[int, int] | None:
        if fixture is None:
            return None
        candidates = InteriorSystem.fixture_faces(fixture)
        return next((p for p in candidates if position_clear(plan, *p) and exit_reachable(plan, *p)), None)

    def fixture_target(self, plan, fixture):
        """Repeated storage ticks share only a static, geometry-dependent approach."""
        if fixture is None:
            return None
        key = plan.uid, fixture.uid
        geometry = (plan.width, plan.height, plan.entry_x, plan.entry_y, plan.version, plan.layout_id,
                    tuple((r.x,r.y,r.w,r.h) for r in floor_voids(plan)),
                    tuple((r.rect.x,r.rect.y,r.rect.w,r.rect.h) for r in plan.rooms)
                    if plan.layout_id == "core:modular_home" else (),
                    fixture.piece_id, fixture.x, fixture.y, fixture.w, fixture.h,
                    tuple((w.x, w.y, w.w, w.h) for w in plan.walls),
                    tuple((f.x, f.y, f.w, f.h) for f in plan.furniture if f.solid))
        previous = self._fixture_targets.get(key)
        if previous and previous[0] == geometry:
            return previous[1]
        # Desks have a staff side. Both runtimes use the same approach
        # policy before asking the general four-face search for a fallback.
        target = None
        if fixture.piece_id == "core:frontier_mayoral_manor":
            behind = self.fixture_faces(fixture)[2]
            if position_clear(plan,*behind) and exit_reachable(plan,*behind):
                target = behind
        if target is None:
            target = self.fixture_use_position(plan, fixture)
        if len(self._fixture_targets) >= 256:
            self._fixture_targets.clear()
        self._fixture_targets[key] = geometry, target
        return target

    def enter_work_npc(self, npc, door_uid: str) -> bool:
        if npc.uid in self.state.interior_actors:
            return False
        security = self.sim.property_security
        door = security.door_by_id(door_uid)
        if door is None or door.property_id != npc.workplace_id or door.role != "entrance":
            return False
        if (npc.z != door.z or abs(npc.x - door.x) + abs(npc.y - door.y) > 1
                or security.blocks_actor(WorldPos(door.x, door.y, door.z), npc.uid)):
            return False
        plan = self._prepare(door)
        if plan is None:return False
        entry=self._npc_entry_point(plan, door_uid)
        if entry is None:return False
        self._put_actor(npc.uid, InteriorActor(plan.uid, entry[0], entry[1], action="working", last_need_minute=int(self.sim.clock.minute)))
        npc.x, npc.y, npc.z = door.x, door.y, door.z
        self._swing(door_uid)
        align_actor(self.sim, plan, npc.uid, self.state.interior_actors[npc.uid])
        self._refresh_npc_index(npc.uid)
        return True

    def enter_visit_npc(self, npc, door_uid: str, minute: int) -> bool:
        """Transfer a scheduled customer or worker at their actual frontage."""
        from worldseed.systems.npc_portals import allowed
        from worldseed.systems.npc_visits import visit_action
        if npc.uid in self.state.interior_actors or len(npc.tasks) < 2:
            return False
        door = self.sim.property_security.door_by_id(door_uid)
        if not allowed(self.sim.npcs, npc, door, minute):
            return False
        physical = self.sim.settlement_physicalization
        shell = physical.shell_for_building(door.property_id)
        service = npc.tasks[1]
        if (not shell or shell.settlement_id != npc.settlement_id or door_uid not in shell.door_uids
                or not visit_action(npc, shell.uid, shell.function, service)
                or abs(npc.x-door.x)+abs(npc.y-door.y) != 1
                or physical.frontage_for(shell.uid, door_uid) != WorldPos(npc.x, npc.y, npc.z)):
            return False
        plan = self._prepare(door)
        entry = self._npc_entry_point(plan, door_uid) if plan else None
        if entry is None:
            return False
        actor = InteriorActor(plan.uid, *entry, action="arriving", last_need_minute=minute)
        self._put_actor(npc.uid, actor)
        service["visit_property"] = shell.uid
        self._swing(door_uid)
        align_actor(self.sim, plan, npc.uid, actor)
        self._refresh_npc_index(npc.uid)
        return True

    def enter_storage_npc(self, npc, door_uid: str) -> bool:
        """Cargo uses the same owned home/work portal and security checks."""
        door = self.sim.property_security.door_by_id(door_uid)
        if door is None:
            return False
        if door.property_id == npc.home_id:
            return self.enter_npc(npc, door_uid)
        if door.property_id == npc.workplace_id:
            return self.enter_work_npc(npc, door_uid)
        return False

    def _storage_tick(self, npc, actor, plan, minute: int) -> bool:
        task = npc.tasks[0] if npc.tasks else {}
        if not task.get("storage_task"):
            return False
        container = next((c for c in self.state.containers.values()
                          if c.uid == task.get("container_uid")), None)
        target_plan = self.state.interiors.get(container.interior_space_id) if container else None
        if target_plan is None or target_plan.building_id != plan.building_id:
            return False
        if plan.building_id not in {npc.home_id, npc.workplace_id}:
            return False
        if self._household_floor_step(npc, actor, plan, target_plan.floor_index):
            return True
        fixture = next((f for f in plan.furniture if f.uid == container.interior_furniture_uid), None)
        target = self.fixture_target(plan, fixture)
        if target is None:
            # A moved/obstructed furnishing cannot be reached through a wall.
            # Keep cargo authoritative and let the worker replan after exiting.
            npc.tasks.pop(0)
            return True
        action=str(task.get("action", ""))
        actor.action = "storing goods" if "deposit" in action or action in {"household_dropoff","commerce_return"} else "collecting goods"
        if max(abs(actor.x-target[0]), abs(actor.y-target[1])) <= 200:
            actor.waypoints.clear()
            if task.get("kind") == "move":
                npc.tasks.pop(0)
            else:
                town = self.state.settlements.get(npc.settlement_id)
                if town is not None:
                    self.sim.npcs.execute_interior_storage(npc, town, minute)
            return True
        if (actor.target_x, actor.target_y) != target or not actor.waypoints:
            actor.target_x, actor.target_y = target
            self._household_route(plan, actor, target)
        self._walk_inside(npc, plan, actor)
        return True

    def _npc_exit(self, plan, actor):
        """Keep a chosen egress while walking, prefer an unoccupied landing."""
        options = self.exits(plan)
        if len(options) == 1:
            return options[0]
        selected = (actor.target_x, actor.target_y)
        if actor.action == "leaving" and actor.waypoints:
            current = next((row for row in options if row[1] == selected), None)
            if current:
                return current
        from worldseed.systems.walking import traffic
        def score(candidate):
            uid, (x, y) = candidate
            point = self.sim.settlement_physicalization.frontage_for(plan.building_id, uid)
            busy = not point or bool(traffic(self.state, self._door_traffic or self.sim.npcs, point, 0, "exit")[0])
            queue = sum(1 for _, a in self.actors_in_space(plan.uid) if a is not actor
                        and a.action == "leaving" and (a.target_x, a.target_y) == (x, y))
            return (busy, abs(actor.x-x)+abs(actor.y-y)+2500*queue, uid)
        return min(options, key=score)

    def _workplace_tick(self, npc, actor: InteriorActor, plan: InteriorPlan, minute: int, *, leaving=False) -> None:
        task = npc.tasks[0] if npc.tasks else {}
        reservation = self.state.activity_reservations.get(str(task.get("reservation_uid", "")))
        meta = reservation.metadata if reservation else {}
        working_here = bool(plan.building_id == npc.workplace_id and meta.get("space_id") == plan.uid
                            and "interior_use_x" in meta and "interior_use_y" in meta
                            and task.get("kind") in {"move", "activity"})
        if not leaving and working_here and reservation.status in {"reserved", "active"}:
            if plan.function == "clinic" and task.get("action") == "clinic_duty" and npc.occupation == "healer":
                from .clinic import rounds
                if rounds(self,npc,actor,plan,minute):
                    return
            target = int(meta["interior_use_x"]), int(meta["interior_use_y"])
            if ((actor.target_x,actor.target_y) != target or
                    (not actor.waypoints and max(abs(actor.x-target[0]),abs(actor.y-target[1])) > 200)):
                actor.target_x, actor.target_y = target
                self._household_route(plan, actor, target)
            if max(abs(actor.x - target[0]), abs(actor.y - target[1])) <= 200:
                actor.waypoints.clear()
                actor.action = str(task.get("action", reservation.phase))
                if task.get("kind") == "move":
                    npc.tasks.pop(0)
                else:
                    town = self.state.settlements.get(npc.settlement_id)
                    if town is not None:
                        self.sim.npcs.execute_interior_activity(npc, town, minute)
                return
        else:
            if task.get("kind") == "activity" and reservation and reservation.status in {"cancelled", "completed"}:
                npc.tasks.pop(0)
            exit_uid, target = self._npc_exit(plan, actor)
            if actor.action != "leaving" or not actor.waypoints:
                actor.target_x, actor.target_y = target
                self._household_route(plan, actor, target)
            actor.action = "leaving"
            if abs(actor.x - target[0]) + abs(actor.y - target[1]) <= 350:
                landing = self._exterior_landing(plan, npc.uid, exit_uid)
                if landing:
                    if npc.occupation == "merchant" and plan.function == "market" and self.state.freight_orders:
                        from .caravan_consignments import stage_at_exit
                        stage_at_exit(self.state, npc, plan, exit_uid)
                    npc.x, npc.y, npc.z = landing.x, landing.y, landing.z
                    self._remove_actor(npc.uid)
                return
        self._walk_inside(npc, plan, actor)

    def _household_route(self, plan: InteriorPlan, actor: InteriorActor, target: tuple[int, int]) -> None:
        route = interior_path(plan, (actor.x, actor.y), target, walking=True)
        actor.waypoints = [list(p) for p in route or ()]

    def _walk_inside(self, npc, plan, actor):
        """Spend up to one tile per tick, following the exact corners of a checked route.

        Stopping short of a corner and then heading for the next waypoint clips
        desks and door jambs. A moved obstacle invalidates only the route.
        """
        budget = UNIT
        for _ in range(4):
            if not actor.waypoints or budget <= 0:
                return
            tx, ty = actor.waypoints[0]
            dx, dy = tx-actor.x, ty-actor.y
            distance = isqrt(dx*dx+dy*dy)
            if distance > budget:
                dx, dy = dx*budget//distance, dy*budget//distance
            if distance and not self._move_npc(npc, plan, actor, dx, dy):
                actor.waypoints.clear()
                return
            if (actor.x, actor.y) != (tx, ty):
                return
            actor.waypoints.pop(0)
            budget -= distance

    def _move_npc(self, npc, plan: InteriorPlan, actor: InteriorActor, dx: int, dy: int) -> bool:
        old_x, old_y = actor.x, actor.y
        moved = move_actor(plan, actor, dx, dy)
        if moved:
            from .workroom_doors import approach, crossing
            if plan.function == "inn" and plan.floor_index and crossing(self.sim,plan,(old_x,old_y),actor,npc.uid):
                actor.x,actor.y = old_x,old_y
                return False
            if self.current_plan() is plan:
                approach(self,plan,actor,(old_x,old_y),npc.uid)
            self._align_npc(npc, plan, actor, old_x, old_y)
        return moved

    def _align_npc(self, npc, plan, actor, old_x, old_y):
        align_actor(self.sim, plan, npc.uid, actor)
        npc.facing_dx = 0 if actor.x == old_x else (1 if actor.x > old_x else -1)
        npc.facing_dy = 0 if actor.y == old_y else (1 if actor.y > old_y else -1)

    def _household_floor_step(self, npc, actor, plan, destination_index: int) -> bool:
        """Walk to a real stair before crossing spaces; never teleport rooms."""
        if plan.floor_index == destination_index:
            return False
        direction = "up" if destination_index > plan.floor_index else "down"
        stair = next((s for s in plan.stairs if s.direction == direction), None)
        if stair is None:
            return True
        target = stair.x + stair.w // 2, stair.y + stair.h - 300
        if abs(actor.x - target[0]) + abs(actor.y - target[1]) <= 250:
            self._transfer_stairs(npc.uid, actor, stair)
            return True
        if (actor.target_x, actor.target_y) != target or not actor.waypoints:
            actor.target_x, actor.target_y = target
            self._household_route(plan, actor, target)
        actor.action = "using stairs"
        self._walk_inside(npc, plan, actor)
        return True

    def _sleep_floor(self, npc, plan):
        ground_id = "interior:" + plan.building_id
        floors = [self.state.interiors.get(ground_id if index == 0 else ground_id + ":floor:" + str(index))
                  for index in range(plan.floor_count)]
        assigned = next((floor for floor in floors if floor and any(f.uid == npc.bed_fixture_id for f in floor.furniture)), None)
        return assigned or next((floor for floor in floors if floor and any(is_bed_piece(f.piece_id) for f in floor.furniture)), plan)

    def tick_update(self, minute: int) -> None:
        """Bounded domestic routines on simulation ticks, never rendering frames.

        Work arrivals call the existing reservation/completion authority only
        after continuous station arrival. Household routines create no goods.
        """
        minute = int(minute)
        from worldseed.systems.party import reserved
        for uid, actor in tuple(self.state.interior_actors.items()):
            if uid == "player" or actor.last_tick == minute:
                continue
            npc = self.state.npcs.get(uid)
            plan = self.state.interiors.get(actor.space_id)
            if npc is None or not npc.alive or plan is None:
                self._remove_actor(uid)
                continue
            old_tick = actor.last_tick
            actor.last_tick = minute
            elapsed_hours = min(24, max(0, (minute - actor.last_need_minute) // 60)) if actor.last_need_minute >= 0 else 0
            if elapsed_hours:
                households = getattr(self.sim, "households", None)
                if households is None or not households.manages_meals(npc):
                    npc.hunger = min(100, npc.hunger + elapsed_hours * 3)
                    npc.thirst = min(100, npc.thirst + elapsed_hours * 5)
                    npc.rest = min(100, npc.rest + elapsed_hours * 2)
                actor.last_need_minute += elapsed_hours * 60
            speaking = getattr(getattr(self.sim, "npcs", None), "speaking", None)
            if npc.home_id == plan.building_id and npc.memories:
                from .beast_alarm import alert, FLEE, SHELTER_MINUTES
                warning = alert(npc, minute, duration=SHELTER_MINUTES)
                if warning and warning["response"] == FLEE:
                    continue
            if reserved(self.state,uid,minute) or (speaking and speaking(npc)):
                continue
            if (getattr(self.state,"graves",None) or getattr(self.state,"watch",None)
                    or getattr(self.state,"frontier",None) or getattr(self.state,"player_bounties",None)
                    or getattr(self.state,"player_stolen_goods",None)):
                from .watch_patrol import indoor
                if indoor(self,npc,actor,plan,minute):
                    continue
            if uid in getattr(getattr(self.sim,"property_security",None),"rounds",()):
                from . import lock_rounds
                if lock_rounds.inside(self,npc,actor,plan,minute):
                    continue
            if uid.startswith(("bandit:","office:")):
                from .custody import duty
                if duty(self,npc,actor,plan,minute):
                    continue
            town = self.state.settlements.get(npc.settlement_id)
            from .rummage import investigate
            if investigate(self.sim,npc,minute,plan,actor):
                continue
            refresh = getattr(getattr(self.sim, "npcs", None), "refresh_schedule", None)
            if town is not None and callable(refresh):
                refresh(npc, town, minute)
            if plan.function == "inn" and npc.occupation == "innkeeper" and npc.workplace_id == plan.building_id:
                from .inn_staff import serve
                serve(self, npc, plan, actor, minute)
                continue
            if (plan.function == 'market' and npc.occupation == 'merchant'
                    and npc.workplace_id == plan.building_id and 7 <= minute//60%24 < 19
                    and not npc.migration_uid and not npc.employment
                    and (not npc.tasks or npc.tasks[0].get('reason') in ('work','settle_in'))):
                from .market_counter import attend
                if attend(self,npc,plan,actor):
                    continue
            if self._storage_tick(npc, actor, plan, minute):
                continue
            if npc.tasks and npc.tasks[0].get("visit_property") == plan.building_id:
                if plan.function == "inn" and npc.tasks[0].get("action") == "tavern":
                    from . import tavern_visits
                    tavern_visits.visit(self, npc, actor, plan, town, minute)
                    continue
                from worldseed.systems import npc_visits
                if npc_visits.tick(self, npc, plan, actor, town, minute):
                    continue
            if plan.building_id not in {npc.home_id, npc.workplace_id}:
                # Public visitors and reassigned sleepers must leave by a
                # real ground-floor portal before starting their next trip.
                if not self._household_floor_step(npc, actor, plan, 0):
                    self._workplace_tick(npc, actor, plan, minute)
                continue
            if plan.building_id == npc.workplace_id and (actor.action == "working" or plan.function not in {"residence", "inn", "barracks", "outskirt_camp"}
                    or any(t.get("profession_task") or t.get("space_id") == plan.uid for t in npc.tasks)):
                self._workplace_tick(npc, actor, plan, minute)
                continue
            answering = any(t.get("action") == "answer_door" or t.get("door_answer_uid") for t in npc.tasks)
            block = schedule_at(npc, self.sim.seed, minute)
            scheduled_goal = preferred_goal(npc, self.sim.seed, minute, block)
            # Voluntary recovery can finish during work. Fresh hourly
            # fatigue on the walk out must not turn someone back to bed.
            recovering = npc.goal == "rest" and npc.rest > 0 and actor.action != "leaving"
            block_start = minute // 1440 * 1440 + block.start_minute
            # A voluntary meal may leave some hunger. Once served, release
            # the resident to resume duty instead of waiting out the shift.
            wants_meal = (npc.goal == "eat" and npc.hunger >= 20
                          and actor.last_meal_minute < block_start and actor.action != "leaving")
            # If hunger and fatigue peak together, finish the urgent meal
            # before going to bed. Otherwise each entry immediately exits.
            sleeping = (block.activity == "sleep" or npc.rest >= 80 or recovering) and not (
                wants_meal and npc.hunger >= 80)
            dining = (scheduled_goal == "eat" or wants_meal) and not sleeping
            domestic = sleeping or scheduled_goal == "rest" or dining
            # Food need sends residents toward seating, not straight back
            # outdoors. True medical distress still overrides the meal.
            medical_urgent=npc.hp<=50 or npc.needs.get("health",0)>=60
            leave = (bool(npc.tasks) or answering or medical_urgent
                     or (npc.thirst >= 75 and not dining)
                     or (npc.hunger >= 80 and not dining and npc.goal != "rest") or not domestic)
            # Use the same square neighbourhood as the outdoor spatial
            # index. A diagonal Tier A arrival must still reach their bed.
            distant = max(abs(plan.exterior_x - self.sim.player_pos.x),
                          abs(plan.exterior_y - self.sim.player_pos.y)) > 80
            if distant:
                # Tier-C does not replay household locomotion indefinitely.
                # Coarse demotion may fold locomotion, but always exits via the
                # same ground-floor property doorway, not an upper-floor exit.
                ground = self.state.interiors.get("interior:" + plan.building_id, plan)
                landing = self._exterior_landing(ground, uid) if leave else None
                if landing:
                    npc.x, npc.y, npc.z = landing.x, landing.y, landing.z
                    self._remove_actor(uid)
                continue
            households=getattr(self.sim,"households",None)
            served_locally=(dining and households is not None and town is not None
                            and households.manages_meals(npc))
            if served_locally and not leave and actor.last_meal_minute<block_start:
                from worldseed.systems import household_meals
                if not household_meals.carried_food(households,npc):
                    steps=household_meals.pantry_steps(households,npc,town,inside=True)
                    if steps:
                        npc.tasks=steps
                        npc.goal="eat"
                        continue
                    # No available portion. Leave for the market without
                    # applying any seated meal benefit or consuming cargo.
                    leave=True
            desired_floor = 0 if leave or not sleeping else self._sleep_floor(npc, plan).floor_index
            if self._household_floor_step(npc, actor, plan, desired_floor):
                continue
            if leave:
                exit_uid, target = self._npc_exit(plan, actor)
                if actor.action != "leaving" or not actor.waypoints:
                    actor.target_x, actor.target_y = target
                    self._household_route(plan, actor, target)
                actor.action = "leaving"
                if abs(actor.x - target[0]) + abs(actor.y - target[1]) <= 350:
                    landing = self._exterior_landing(plan, uid, exit_uid)
                    if landing:
                        npc.x, npc.y, npc.z = landing.x, landing.y, landing.z
                        self._remove_actor(uid)
                    continue
            elif actor.action in {"resting", "relaxing", "eating"} and actor.action != (
                    "resting" if sleeping else "eating" if dining else "relaxing"):
                actor.waypoints.clear()
                actor.target_x = actor.target_y = None
            settled = (actor.action in {"resting", "eating", "relaxing"}
                       and (actor.x, actor.y) == (actor.target_x, actor.target_y))
            if not leave and not actor.waypoints and not settled:
                phase = minute // 30
                tables=[f for f in plan.furniture if "table" in furniture_base_piece(f.piece_id)]
                if sleeping:
                    candidates=[f for f in plan.furniture if is_bed_piece(f.piece_id)]
                    if plan.function == "inn":
                        from .taverns import occupants
                        leased = {r["bed"] for who, r in occupants(self.state, plan.building_id, minute)
                                  if who != uid}
                        candidates = [f for f in candidates if f.uid not in leased]
                else:
                    candidates=[f for f in plan.furniture if any(k in furniture_base_piece(f.piece_id) for k in ("chair","bench"))]
                    if dining and tables:
                        # Seat nearest an actual dining table, not inside its
                        # collision box. All candidates are real fixtures.
                        candidates.sort(key=lambda f:(min(abs(f.x-t.x)+abs(f.y-t.y) for t in tables),f.uid))
                candidate = next((f for f in candidates if f.uid == npc.bed_fixture_id), None) if sleeping else None
                if candidate is None and candidates:
                    candidate = candidates[0] if dining else sorted(candidates, key=lambda f: f.uid)[hash_u64(self.sim.seed, "interior-household-routine", uid, phase) % len(candidates)]
                if candidate:
                    from worldseed.systems.npc_visits import household_spot
                    target = household_spot(self, plan, actor, candidate, candidates)
                else:
                    rooms = plan.rooms[1:] or plan.rooms
                    room = rooms[hash_u64(self.sim.seed, "interior-household-room", uid, phase) % len(rooms)]
                    target = (room.rect.x + room.rect.w // 2, room.rect.y + room.rect.h // 2)
                actor.action = "resting" if sleeping else "eating" if dining else "relaxing"
                if target:
                    actor.target_x,actor.target_y=target
                    self._household_route(plan, actor, target)
                else:
                    actor.target_x = actor.target_y = None
            self._walk_inside(npc, plan, actor)
            if (not actor.waypoints and old_tick // 30 != minute // 30 and actor.action=="resting"
                    and (actor.x, actor.y) == (actor.target_x, actor.target_y)):
                npc.rest=max(0,npc.rest-20)
            # A scheduled meal lasts just thirty minutes, frequently exactly
            # between two half-hour boundaries. The old shared resting timer
            # never completed one before the block ended. Consume once, after
            # the NPC has had ten in-world minutes and actually walked to the
            # selected chair or its usable apron.
            if dining and actor.action=="eating" and not actor.waypoints:
                seat=(actor.target_x,actor.target_y)
                seated=(None not in seat and
                        abs(actor.x-seat[0])+abs(actor.y-seat[1])<=250)
                if seated and minute>=block_start+10 and actor.last_meal_minute<block_start:
                    if served_locally:
                        if household_meals.serve_carried(households,npc,minute):
                            actor.last_meal_minute=minute
                    else:
                        npc.hunger=max(0,npc.hunger-32)
                        actor.last_meal_minute=minute

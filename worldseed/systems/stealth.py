"""Read-only stealth perception over the same physical world used by gameplay.

Stealth is not a second visibility model. Observer cones use terrain, natural
features, player construction, and generated settlement walls/doors through the
same obstruction rules used by the simulation. The system exposes bounded
snapshots for UI and crime checks; it never mutates NPC positions or settlement
plans while rendering.
"""
from __future__ import annotations

from dataclasses import dataclass

from worldseed.core.coords import WorldPos, split_world
from worldseed.core.rng import hash_u64
from worldseed.systems.interior_state import UNIT
from worldseed.systems.talents import effective
from worldseed.systems.stealth_rules import (
    alertness, gear_bonus, indoor_cover, natural_obstruction, outdoor_cover, recognition_scale,
)
from worldseed.systems.illumination import (
    Q, indoor_light, indoor_line_clear, indoor_sources,
    interior_ambient, light_description, outdoor_light, outdoor_sources,
)


@dataclass(frozen=True, slots=True)
class StealthObserverView:
    uid: str
    x: int
    y: int
    z: int
    facing_dx: int
    facing_dy: int
    vision_range: int
    sees_player: bool


class StealthSystem:
    MAX_OBSERVERS = 20
    MAX_RANGE = 12

    def __init__(self, state, seed: bytes, world, resources, building, physicalization, environment):
        self.state = state
        self.seed = seed
        self.world = world
        self.resources = resources
        self.building = building
        self.physicalization = physicalization
        self.environment = environment
        self.registry = getattr(building, "registry", None) or getattr(world, "registry", None)
        self.interiors = None
        self._observer_query = None

    def attach_observer_query(self,query) -> None:
        """Use the simulation-maintained actor locator, not render-time scans."""
        self._observer_query=query

    def attach_interior_system(self,system) -> None:
        self.interiors=system

    def _awake(self, npc, minute, actor=None):
        if not npc or not npc.alive or npc.hp <= 0:
            return False
        if self.state.combat_recovery.get(npc.uid, 0) > minute:
            return False
        if actor is not None:
            return actor.action != "resting"
        return not (npc.tasks and npc.tasks[0].get("action") == "rest")

    def _interior_snapshot(self, minute, *, cones=False):
        if self.interiors is None:
            return None
        player = self.interiors.player_presence()
        plan = self.interiors.current_plan()
        if player is None or plan is None:
            return None
        ambient = interior_ambient(self.environment,minute,plan)
        sources = indoor_sources(plan,getattr(self.interiors,"sim",None))
        light = indoor_light(plan,player.x,player.y,minute,ambient_light=ambient,sources=sources)
        gear = gear_bonus(self.state,self.registry)
        observers = []
        for uid,actor in self.interiors.actors_in_space(plan.uid):
            npc = self.state.npcs.get(uid)
            if uid == "player" or not self._awake(npc,minute,actor):
                continue
            distance = (player.x-actor.x)**2 + (player.y-actor.y)**2
            if distance <= (self.MAX_RANGE*UNIT)**2:
                observers.append((distance,uid,npc,actor))
        observers.sort(key=lambda row:row[:2])
        views,seen = [],[]
        best_cover = 0
        samples = {}
        target = (player.x,player.y)
        for _,uid,npc,actor in observers[:self.MAX_OBSERVERS]:
            fx,fy = self.facing(npc)
            reach = max(3,min(self.MAX_RANGE,self._role_range(npc)))
            sees,radius,cover = self._recognizes(npc,target,reach,light,gear,None,plan=plan,actor=actor)
            best_cover = max(best_cover,cover)
            if sees:
                seen.append(uid)
            views.append({"uid":uid,"x":actor.x,"y":actor.y,"z":0,"facing_dx":fx,"facing_dy":fy,
                          "range":radius,"sees_player":sees,"space_id":plan.uid})
            if cones:
                self._indoor_cone(samples,plan,actor,npc,reach,gear,target,minute,ambient,sources)
        room = self.interiors.room_at(*target)
        return {"active":True,"cells":(),"observers":tuple(views),"seen_by":tuple(sorted(seen)),
                "indoor_cells":tuple((key,tuple(ids)) for key,(_,ids) in samples.items() if ids),
                "structure_id":plan.building_id,"room_id":room.uid if room else "","space_id":plan.uid,
                "target_light":light,"light_label":light_description(light),
                "detection_scale":recognition_scale(self.state,light,gear),"gear_bonus":gear,"cover":best_cover}

    def _indoor_cone(self, samples, plan, actor, npc, reach, gear, target, minute, ambient, sources):
        """Sample metres for display only. The occupied metre uses exact feet.
        The renderer admits only currently visible floor and observer IDs.
        """
        from .illumination import indoor_actor_visible
        if not indoor_actor_visible(plan,*target,actor.x,actor.y,minute,ambient_light=ambient,sources=sources):
            return
        ox,oy = actor.x//UNIT,actor.y//UNIT
        occupied = target[0]//UNIT,target[1]//UNIT
        for cy in range(max(0,oy-reach),min((plan.height+UNIT-1)//UNIT,oy+reach+1)):
            for cx in range(max(0,ox-reach),min((plan.width+UNIT-1)//UNIT,ox+reach+1)):
                key = cx,cy
                x,y = target if key==occupied else (cx*UNIT+UNIT//2,cy*UNIT+UNIT//2)
                if not self._inside_cone(npc,x-actor.x,y-actor.y,reach*UNIT,UNIT):
                    continue
                if key not in samples:
                    samples[key] = indoor_light(plan,x,y,minute,ambient_light=ambient,sources=sources),[]
                light,ids = samples[key]
                if self._recognizes(npc,(x,y),reach,light,gear,None,plan=plan,actor=actor)[0]:
                    ids.append(npc.uid)

    @staticmethod
    def _sign(value: int) -> int:
        return 0 if value == 0 else (1 if value > 0 else -1)

    def visible_from(
        self,
        origin: WorldPos,
        target: WorldPos,
        opaque_cache: dict[tuple[int, int, int], bool] | None = None,
        *, cover=None,
    ) -> bool:
        if origin.z != target.z:
            return False
        x0, y0 = origin.x, origin.y
        x1, y1 = target.x, target.y
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        line: list[WorldPos] = []
        while True:
            line.append(WorldPos(x0, y0, origin.z))
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy
        for cell in line[1:-1]:
            key = (cell.x, cell.y, cell.z)
            blocked = None if opaque_cache is None else opaque_cache.get(key)
            if blocked is None:
                cache=getattr(self.world,"cache",None)
                peek=getattr(cache,"peek",None)
                if callable(peek):
                    key_chunk,lx,ly=split_world(cell)
                    chunk=peek(key_chunk)
                    # Unknown/unprepared terrain is opaque. Sight and light
                    # reads must never load/generate hidden chunks.
                    if chunk is None:
                        if opaque_cache is not None:opaque_cache[key]=True
                        return False
                    tid=self.world.registry.terrain_id(chunk.get(lx,ly))
                    terrain=self.world.registry.terrain(tid)
                else:
                    # Small injected test worlds have no materialization/cache.
                    terrain=self.world.tile_at(cell).terrain
                door_lookup=getattr(self.physicalization,"door_at",None)
                physical_door=door_lookup(cell) if callable(door_lookup) else None
                door_state=(
                    self.state.door_security.get(physical_door.structure_piece_uid)
                    if physical_door is not None and getattr(physical_door,"structure_piece_uid","")
                    else None
                )
                blocked = bool(
                    terrain.blocks_sight
                    or natural_obstruction(self.resources,self.physicalization,cell,"blocks_sight")
                    or self.building.blocks_sight(cell)
                    or bool(door_state and door_state.locked and not door_state.forced)
                )
                if opaque_cache is not None:
                    opaque_cache[key] = blocked
            if blocked:
                return False
            if cover is not None:
                cover.append(outdoor_cover(self.physicalization,self.building,self.resources,cell))
        return True

    def _fallback_facing(self, npc) -> tuple[int, int]:
        directions = ((0, -1), (1, 0), (0, 1), (-1, 0))
        return directions[hash_u64(self.seed, "stealth-facing", npc.uid) % len(directions)]

    def facing(self, npc) -> tuple[int, int]:
        dx = self._sign(int(getattr(npc, "facing_dx", 0)))
        dy = self._sign(int(getattr(npc, "facing_dy", 0)))
        if dx == 0 and dy == 0:
            return self._fallback_facing(npc)
        return dx, dy

    @staticmethod
    def _role_range(npc) -> int:
        base = {
            "guard": 10,
            "hunter": 9,
            "merchant": 8,
            "healer": 7,
            "priest": 7,
        }.get(str(npc.occupation), 7)
        if str(getattr(npc, "goal", "")) == "guard":
            base += 1
        return base + alertness(npc)

    def observer_range(self, npc, minute: int) -> int:
        base = self._role_range(npc)
        if npc.z != 0:
            return max(3, min(self.MAX_RANGE, base - 2))
        try:
            weather, lighting = self.environment.visual_conditions(int(minute), WorldPos(npc.x, npc.y, npc.z))
            visibility = max(3, min(8, int(weather.get("visibility", 8))))
            base = max(3, base * visibility // 8)
            if int(weather.get("fog", 0)) >= 55:
                base -= 1
        except Exception:
            pass
        return max(3, min(self.MAX_RANGE, base))

    def _inside_cone(self, npc, dx, dy, radius, unit=1):
        if dx*dx + dy*dy > radius*radius:
            return False
        fx,fy = self.facing(npc)
        dot = dx*fx + dy*fy
        if abs(dx)+abs(dy) <= unit:
            # Crouching preserves a blind spot behind an adjacent observer.
            return dot>=0 or self.state.player_hunting_stance!="stalk"
        return dot > 0 and abs(dx*fy - dy*fx) <= dot

    def can_see(self, npc, target: WorldPos, minute: int) -> bool:
        indoor=self._interior_snapshot(minute)
        if indoor is not None:return npc.uid in indoor["seen_by"]
        if npc.uid in getattr(self.state,"interior_actors",{}) or not self._awake(npc,minute):
            return False
        light=outdoor_light(self.environment,minute,target,state=self.state,physicalization=self.physicalization,
                            clear_line=self.visible_from)
        gear = gear_bonus(self.state,self.registry)
        return self._recognizes(npc,target,self.observer_range(npc,minute),light,gear,{})[0]

    def _recognizes(self, npc, target, reach, light, gear, cache, *, plan=None, actor=None):
        """One cone, distance, light and cover rule. Only ray geometry changes."""
        if plan is None:
            if target.z != npc.z:
                return False,0,0
            # Retain the same fractional reach on diagonal outdoor rays as
            # indoor ones. Only the returned display distance changes units.
            dx,dy,divisor = (target.x-npc.x)*UNIT,(target.y-npc.y)*UNIT,UNIT
        else:
            dx,dy,divisor = target[0]-actor.x,target[1]-actor.y,1
        radius = max(UNIT,reach * UNIT * recognition_scale(self.state,light,gear)//Q)
        if not self._inside_cone(npc,dx,dy,radius,UNIT):
            return False,radius//divisor,0
        if plan is None:
            pieces = []
            if not self.visible_from(WorldPos(npc.x,npc.y,npc.z), target, cache, cover=pieces):
                return False, radius//divisor, 100
            cover = max(pieces,default=0)
        else:
            if not indoor_line_clear(plan,actor.x,actor.y,*target):
                return False,radius,100
            cover = indoor_cover(plan,(actor.x,actor.y),target)
        if cover:
            radius = max(UNIT,reach * UNIT * recognition_scale(self.state,light,gear,cover)//Q)
        return cover < 100 and dx*dx+dy*dy <= radius*radius, radius//divisor, cover

    def status(self, player_pos, minute):
        """Fast single-target read for the HUD and crime checks. No full cone map."""
        indoor = self._interior_snapshot(minute)
        if indoor is not None:
            return indoor
        cache = {}
        light = outdoor_light(self.environment, minute, player_pos, state=self.state,physicalization=self.physicalization,
                              clear_line=lambda a,b:self.visible_from(a,b,cache))
        gear = gear_bonus(self.state,self.registry)
        seen, cover = [], 0
        for _, uid, npc, reach in self._nearby_observers(player_pos, minute):
            watches, _, obstruction = self._recognizes(npc, player_pos, reach, light, gear, cache)
            if watches:
                seen.append(uid)
            cover = max(cover, obstruction)
        return {"seen_by":tuple(sorted(seen)), "target_light":light,
                "light_label":light_description(light), "gear_bonus":gear, "cover":cover}

    def movement_noise(self, base_noise: int) -> int:
        """Reduce player movement noise while sneaking without making it silent."""
        skill = max(0, int(effective(self.state,"stealth")))
        agility = max(1, int(self.state.player_attributes.get("agility", 5)))
        from .talents import power
        reduction = min(72, power(self.state,"stealth","hush") + skill * 6 + max(0, agility - 5) * 4 + gear_bonus(self.state,self.registry))
        return max(1, int(base_noise) * (100 - reduction) // 100)

    def _nearby_observers(self, player_pos: WorldPos, minute: int):
        rows = []
        reach=self.MAX_RANGE*2
        if self._observer_query is not None:
            candidates=self._observer_query(player_pos,reach)
        else:
            # Isolated legacy/test fixtures do not construct Simulation/NPCSystem.
            # Their explicit fallback is tightly capped, never a world-wide scan.
            candidates=tuple(self.state.npcs.values()) if len(self.state.npcs)<=64 else ()
        for npc in candidates:
            if not self._awake(npc,minute) or npc.uid in self.state.interior_actors or npc.z != player_pos.z:
                continue
            radius = self.observer_range(npc, minute)
            distance = abs(int(npc.x) - player_pos.x) + abs(int(npc.y) - player_pos.y)
            if distance > radius * 2:
                continue
            rows.append((distance, npc.uid, npc, radius))
        rows.sort(key=lambda row: (row[0], row[1]))
        return rows[: self.MAX_OBSERVERS]

    def snapshot(self, player_pos: WorldPos, minute: int, active: bool = True) -> dict:
        if not active:
            return {
                "active": False,
                "cells": (),
                "observers": (),
                "seen_by": (),
                "structure_id": "",
                "room_id": "",
            }
        indoor=self._interior_snapshot(minute,cones=True)
        if indoor is not None:return indoor
        cell_watchers: dict[tuple[int, int, int], set[str]] = {}
        observer_views: list[StealthObserverView] = []
        opaque_cache: dict[tuple[int, int, int], bool] = {}
        sources=outdoor_sources(self.state,player_pos,self.MAX_RANGE*2+6,physicalization=self.physicalization,minute=minute)
        ambient=outdoor_light(self.environment,minute,player_pos,sources=())
        lights={}
        gear=gear_bonus(self.state,self.registry)
        best_cover=0
        target_light=outdoor_light(self.environment,minute,player_pos,sources=sources,
                                   ambient_light=ambient,clear_line=lambda a,b:self.visible_from(a,b,opaque_cache))
        for _, _, npc, radius in self._nearby_observers(player_pos, minute):
            origin = WorldPos(int(npc.x), int(npc.y), int(npc.z))
            sees_player = False
            player_radius=max(1,radius * recognition_scale(self.state,target_light,gear)//Q)
            for y in range(origin.y - radius, origin.y + radius + 1):
                for x in range(origin.x - radius, origin.x + radius + 1):
                    target = WorldPos(x, y, origin.z)
                    if not self._inside_cone(npc, x-origin.x, y-origin.y, radius):
                        continue
                    key=(x,y,origin.z)
                    light=lights.get(key)
                    if light is None:
                        light=outdoor_light(self.environment,minute,target,sources=sources,
                            ambient_light=ambient,clear_line=lambda a,b:self.visible_from(a,b,opaque_cache))
                        lights[key]=light
                    watches, effective, cover = self._recognizes(npc,target,radius,light,gear,opaque_cache)
                    if target == player_pos:
                        player_radius=effective
                        best_cover=max(best_cover,cover)
                    if not watches:
                        continue
                    cell_watchers.setdefault((x, y, origin.z), set()).add(npc.uid)
                    if target == player_pos:
                        sees_player = True
            fx, fy = self.facing(npc)
            observer_views.append(
                StealthObserverView(
                    npc.uid, origin.x, origin.y, origin.z, fx, fy,
                    player_radius,
                    sees_player
                )
            )
        observers_by_uid = {row.uid: row for row in observer_views}
        cells = tuple(
            {
                "x": x,
                "y": y,
                "z": z,
                "observer_uids": tuple(sorted(uids)),
                "alert": any(observers_by_uid[uid].sees_player for uid in uids),
            }
            for (x, y, z), uids in sorted(cell_watchers.items(), key=lambda row: (row[0][2], row[0][1], row[0][0]))
        )
        seen_by = tuple(sorted(row.uid for row in observer_views if row.sees_player))
        physical = self.physicalization.cell_at(player_pos)
        return {
            "active": True,
            "cells": cells,
            "observers": tuple(
                {
                    "uid": row.uid,
                    "x": row.x,
                    "y": row.y,
                    "z": row.z,
                    "facing_dx": row.facing_dx,
                    "facing_dy": row.facing_dy,
                    "range": row.vision_range,
                    "sees_player": row.sees_player,
                }
                for row in observer_views
            ),
            "seen_by": seen_by,
            "structure_id": physical.structure_id if physical is not None else "",
            "room_id": physical.room_id if physical is not None else "",
            "target_light":target_light,"light_label":light_description(target_light),
            "gear_bonus":gear,"cover":best_cover,
        }

    def witnesses(self, player_pos: WorldPos, minute: int, settlement_id: str = "") -> tuple[str, ...]:
        snap = self.status(player_pos, minute)
        if not settlement_id:
            return tuple(snap["seen_by"])
        return tuple(
            uid
            for uid in snap["seen_by"]
            if uid in self.state.npcs and self.state.npcs[uid].settlement_id == settlement_id
        )

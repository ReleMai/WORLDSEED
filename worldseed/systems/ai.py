from __future__ import annotations
from functools import wraps
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.systems.state import LivingWorldState, NPCState
from worldseed.systems.history import HistorySystem
from worldseed.systems.pathfinding import local_path, passing_steps
from worldseed.systems import walking, npc_portals, dock_work, dock_haul
from worldseed.systems.household_economy import FOODS
from worldseed.systems import household_meals, npc_metabolism
from worldseed.systems.npc_schedule import preferred_goal, schedule_at
from worldseed.systems import npc_water
from worldseed.systems import npc_trauma, trauma, party


def _refresh_index_after_execution(function):
    @wraps(function)
    def execute(self,npc,*args,**kwargs):
        try:return function(self,npc,*args,**kwargs)
        finally:self._index_npc(npc)
    return execute

class NPCSystem:
    # Explicit local durations release completed routines on simulation ticks.
    # Actions touching goods, cash, learning or aggregate work retain an hour
    # per completion; faster ticking cannot multiply their old coarse output.
    ROUTINE_MINUTES = {
        "dock_lift": 5, "dock_stow": 5, "dock_unstrap": 5, "dock_store": 5,
        "dock_signon": 10, "dock_caulk": 20,
        "workplace_stow": 5, "workplace_unstrap": 5, "workplace_park": 5,
        "pump_service": 10, "drink": 5, "rest": 30, "socialize": 15, "worship": 30,
        "work": 60, "eat": 60, "heal": 60, "learn": 60, "steal": 60,
        "guard": 60, "territory_guard": 60, "market_shift": 60, "hired_shift": 60,
    }

    @classmethod
    def _timed_routine(cls, task: dict) -> bool:
        return (task.get("kind") in {"social", "wait"}
                or (task.get("kind") == "perform"
                    and task.get("action") in cls.ROUTINE_MINUTES))

    def __init__(self,state:LivingWorldState,seed:bytes,history:HistorySystem,world=None,building=None,lod=None):
        self.state=state;self.seed=seed;self.history=history;self.world=world;self.building=building;self.lod=lod
        self.settlement_physicalization=None;self.settlement_population=None;self.economy=None;self.property_security=None;self.households=None;self.workplace_logistics=None;self.route_planner=None;self.territory=None;self.activities=None;self.mining=None;self.professions=None;self.interiors=None
        self.storage_access=None;self.commerce=None
        # Graphical outdoor play may interpolate cached local paths between
        # deterministic simulation ticks. Text/terminal play keeps the legacy
        # fixed-tick stepping path by leaving this disabled.
        self.continuous_motion_enabled=False
        self.speaker_uid=""  # transient, never put a conversation hold in a save
        self._schedule_blocks={}
        self._npc_spatial_buckets={};self._npc_spatial_positions={};self._npc_spatial_level_counts={}
        self._npc_spatial_order={};self._npc_next_order=0
        self.rebuild_spatial_index()

    def _index_npc(self,npc)->None:
        """Maintain a transient locator, never a second actor/state authority."""
        if npc.uid not in self._npc_spatial_order:
            self._npc_spatial_order[npc.uid]=self._npc_next_order
            self._npc_next_order+=1
        current=(int(npc.x)//16,int(npc.y)//16,int(npc.z)) if (npc.alive and not npc.migration_uid and not dock_work.aboard(self.state, npc) and self.state.npcs.get(npc.uid) is npc) else None
        previous=self._npc_spatial_positions.get(npc.uid)
        if previous!=current and previous is not None:
            bucket=self._npc_spatial_buckets.get(previous,{})
            bucket.pop(npc.uid,None)
            if not bucket:self._npc_spatial_buckets.pop(previous,None)
            self._npc_spatial_positions.pop(npc.uid,None)
            count=self._npc_spatial_level_counts.get(previous[2],0)-1
            if count>0:self._npc_spatial_level_counts[previous[2]]=count
            else:self._npc_spatial_level_counts.pop(previous[2],None)
        if current is not None:
            if previous!=current:
                self._npc_spatial_level_counts[current[2]]=self._npc_spatial_level_counts.get(current[2],0)+1
            self._npc_spatial_buckets.setdefault(current,{})[npc.uid]=npc
            self._npc_spatial_positions[npc.uid]=current

    def rebuild_spatial_index(self)->None:
        """Explicit startup/activation preparation only, never a UI query."""
        self._npc_spatial_buckets.clear();self._npc_spatial_positions.clear()
        self._npc_spatial_level_counts.clear()
        self._npc_spatial_order.clear();self._npc_next_order=0
        self._schedule_blocks={uid:token for uid,token in self._schedule_blocks.items()
                               if uid in self.state.npcs and self.state.npcs[uid].alive}
        for npc in self.state.npcs.values():self._index_npc(npc)

    def _indexed_npcs(self, minute=None):
        # Reuse the existing simulation enumeration. The post-yield update
        # captures movement/death even when the caller takes an early continue;
        # no extra population scan is added to ticks or hourly decisions.
        actors = self.state.npcs.values()
        if minute is not None and self.households is not None:
            actors = npc_metabolism.hourly_residents(actors, self.households, minute)
        for npc in actors:
            if npc.migration_uid or dock_work.aboard(self.state, npc):
                continue
            try:yield npc
            finally:self._index_npc(npc)

    def nearby_npcs(self,pos:WorldPos,radius:int=24)->tuple:
        """Read only buckets intersecting a bounded local query."""
        radius=max(0,min(256,int(radius)));rows=[]
        x0,x1=pos.x-radius,pos.x+radius
        y0,y1=pos.y-radius,pos.y+radius
        for by in range((pos.y-radius)//16,(pos.y+radius)//16+1):
            for bx in range((pos.x-radius)//16,(pos.x+radius)//16+1):
                for uid,npc in self._npc_spatial_buckets.get((bx,by,pos.z),{}).items():
                    if (x0<=npc.x<=x1 and y0<=npc.y<=y1 and npc.alive and npc.z==pos.z
                            and self.state.npcs.get(uid) is npc):
                        rows.append(npc)
        return tuple(sorted(rows,key=lambda npc:npc.uid))

    def indexed_npcs_in_rect(self,x0:int,y0:int,x1:int,y1:int,z:int)->tuple:
        """Return authoritative live actors in a prepared exterior rectangle.

        Only intersecting 16-tile buckets are visited. The insertion ordinal
        retains simulation actor order for collision-contending movement; the
        uid-sorted nearby_npcs read API keeps its existing ordering contract.
        Interior membership remains the caller's filter because NPC exterior
        coordinates also represent their portal anchors.
        """
        x0,y0,x1,y1,z=map(int,(x0,y0,x1,y1,z))
        if x1<x0 or y1<y0 or z not in self._npc_spatial_level_counts:return ()
        rows=[]
        for by in range(y0//16,y1//16+1):
            for bx in range(x0//16,x1//16+1):
                for uid,npc in self._npc_spatial_buckets.get((bx,by,z),{}).items():
                    if (self.state.npcs.get(uid) is npc and npc.alive and npc.z==z
                            and x0<=npc.x<=x1 and y0<=npc.y<=y1):
                        rows.append(npc)
        return tuple(sorted(rows,key=lambda npc:self._npc_spatial_order[npc.uid]))

    def tick_managed_npcs(self,player_pos:WorldPos)->tuple:
        """Select bounded actors managed by the existing fixed-tick classifier.

        Ordinary walkers belong to Tier A. Explicit profession/commerce trips
        may continue in Tier B, including its adjacent underground levels.
        Re-evaluating the existing classifier each frame makes player movement,
        actor death, portal entry and LOD transitions effective immediately.
        Coarse distant movement remains owned by the simulation cadence.
        """
        radius=int(getattr(self.lod,"B_RADIUS",256))
        # Production LOD assigns 96 tiles of distance to each z transition.
        # This is a bounded candidate window; _tick_managed is authoritative.
        levels=(range(player_pos.z-radius//96,player_pos.z+radius//96+1)
                if self.lod is not None else tuple(self._npc_spatial_level_counts))
        interiors=getattr(self.state,"interior_actors",{})
        rows=[]
        for z in levels:
            for npc in self.indexed_npcs_in_rect(player_pos.x-radius,player_pos.y-radius,
                                                 player_pos.x+radius,player_pos.y+radius,z):
                if npc.uid not in interiors and self._tick_managed(npc,player_pos):
                    rows.append(npc)
        return tuple(sorted(rows,key=lambda npc:self._npc_spatial_order[npc.uid]))

    def speaking(self, npc):
        """Only hold the current speaker while the actual conversation remains legal."""
        if not self.speaker_uid or npc.uid != self.speaker_uid:
            return False
        sim = getattr(self.interiors, "sim", None)
        if sim is None or sim._conversation_target(npc.uid, notify=False) is not npc:
            return False
        if sim.combat_active() or npc.goal in {"attack", "fight", "flee", "escape"}:
            return False
        if not self._inside(npc):
            from worldseed.systems.state import pos_key
            fire = self.state.fires.get(pos_key(npc.x, npc.y, npc.z))
            if fire and fire.intensity:
                return False
        return True

    def continuous_movement_npcs(self,player_pos:WorldPos)->tuple:
        """Read managed cached walks; taskless actors still receive fixed ticks."""
        return tuple(npc for npc in self.tick_managed_npcs(player_pos)
                     if npc.tasks and npc.tasks[0].get("kind")=="move"
                     and npc.tasks[0].get("_local_path") and not self.speaking(npc)
                     and not party.reserved(self.state,npc.uid,self.state.clock_minute))

    def _indexed_tick_npcs(self,actors,minute=None):
        """The tick minute can precede the clock endpoint during a long command."""
        for npc in actors:
            try:yield npc
            finally:self._index_npc(npc)

    def attach_settlement_population(self,physicalization,population_binder)->None:
        self.settlement_physicalization=physicalization
        self.settlement_population=population_binder
    def attach_economy(self,economy)->None:
        self.economy=economy
        if economy is not None:
            economy.harbor_ai=self
    def attach_property_security(self,security)->None:self.property_security=security
    def attach_households(self,households)->None:self.households=households
    def attach_workplace_logistics(self,system)->None:self.workplace_logistics=system
    def attach_route_planner(self,system)->None:self.route_planner=system
    def attach_territory(self,system)->None:self.territory=system
    def attach_activity_system(self,system)->None:self.activities=system
    def attach_mining_profession(self,system)->None:self.mining=system
    def attach_profession_system(self,system)->None:self.professions=system
    def attach_interior_system(self, system) -> None:
        self.interiors = system
        attach = getattr(system, "attach_door_traffic", None)
        if attach is not None:
            attach(self)

    def _inside(self,npc:NPCState)->bool:
        return npc.uid in getattr(self.state,"interior_actors",{})

    def _home_entry_task(self,npc:NPCState):
        if self.interiors is None or self.property_security is None or not npc.home_id:
            return None
        if (getattr(self.world, "settlement_plan_version", 0) >= 14
                and getattr(self.settlement_physicalization, "shell_for_building", None)):
            shell = self.settlement_physicalization.shell_for_building(npc.home_id)
            if shell:
                selection = npc_portals.choose(self, npc, shell, self.state.clock_minute)
                if selection:
                    _, uid, p = selection
                    return dict(kind="move", x=p.x, y=p.y, z=p.z, exact=True,
                                physical_path=True, interior_home_door_uid=uid)
        doors=(door for door in self.property_security.doors_for_property(npc.home_id) if door.role=="entrance")
        doors = list(doors)
        if not doors:return None
        door = doors[0]
        frontage_lookup=getattr(self.settlement_physicalization,"frontage_for",None)
        threshold=frontage_lookup(npc.home_id) if callable(frontage_lookup) else None
        if callable(frontage_lookup) and len(doors) > 1:
            candidates = []
            for option in doors:
                step = frontage_lookup(npc.home_id, option.uid)
                if step is not None and not self.property_security.blocks_actor(
                        WorldPos(option.x,option.y,option.z), npc.uid):
                    crowded = bool(walking.traffic(self.state, self, step, 0, npc.uid)[0])
                    score = abs(step.x-npc.x)+abs(step.y-npc.y)+8*crowded
                    candidates.append((score, option.uid, option, step))
            if candidates:
                _, _, door, threshold = min(candidates)
        target=threshold or WorldPos(door.x,door.y,door.z)
        # A decorative frontage can be several cells from the portal.
        # Only a tile at most one step from the real door can trigger entry.
        if abs(target.x-door.x)+abs(target.y-door.y)>1 or target.z!=door.z:
            neighbors=(WorldPos(door.x+dx,door.y+dy,door.z)
                       for dx,dy in ((0,1),(1,0),(-1,0),(0,-1)))
            target=next((p for p in neighbors if self.movement_passable(npc,p,self.state.clock_minute)),
                        WorldPos(door.x,door.y,door.z))
        # Residents approach the same physical door as the player before the
        # shared portal authority transfers them to a continuous local space.
        return {"kind":"move","x":target.x,"y":target.y,"z":target.z,
                "exact":True,"physical_path":True,"interior_home_door_uid":door.uid}
    @staticmethod
    def _face_step(npc:NPCState,old_x:int,old_y:int)->None:
        dx=int(npc.x)-int(old_x);dy=int(npc.y)-int(old_y)
        npc.facing_dx=0 if dx==0 else (1 if dx>0 else -1)
        npc.facing_dy=0 if dy==0 else (1 if dy>0 else -1)

    def movement_passable(self,npc:NPCState,p:WorldPos,minute:int)->bool:
        """Shared local locomotion authority used by pathfinding and interpolation."""
        occupied, _ = walking.traffic(self.state, self, p, 0, npc.uid)
        return not occupied and bool(self._walk_cost(npc, p, minute))

    def _walk_cost(self, npc, p, minute, wet=False):
        if self.world is None:
            return 0
        # Surface walks must never load an unknown chunk just to test a route.
        read = getattr(self.world, "prepared_tile_at", None) if not p.z else None
        if read:
            tile = read(p)
            if tile is None:
                return 0
            terrain = tile.terrain
            world_pass = terrain.passable
        else:
            terrain = None
            world_pass = self.world.is_passable(p)
        physical = self.settlement_physicalization
        crossing = walking.crossing_mode(physical, self.route_planner, p, minute)
        if not crossing and not world_pass and walking.built_bridge(self.building, p):
            crossing = "bridge"
        if not (world_pass or crossing):
            return 0
        resources=getattr(self,"resources",None)
        if resources is not None and resources.blocks_movement(p):return 0
        if self.building and not self.building.passable(p, True):return 0
        if self.property_security and self.property_security.blocks_actor(p,npc.uid,minute):return 0
        return walking.ground_cost(self.state, physical, p, getattr(terrain, "tags", ()), crossing, wet)

    def step_aside(self, threshold, minute, *, leaving=False, trail=()):
        """Take one legal step off a congested threshold without losing work."""
        people = [n for n in self.nearby_npcs(threshold, 0)
                  if n.alive and not self._inside(n)]
        if len(people) != 1:
            return False
        other = people[0]
        if (other.uid == getattr(self.state,'tactical_foe','')
                or other.uid in getattr(self.state,'tactical_support',())
                or getattr(self.state,'combat_recovery',{}).get(other.uid,0) > minute
                or self.speaking(other) or other.hp <= 0 or other.goal in {'attack','fight','flee'}):
            return False
        first = other.tasks[0] if other.tasks else {}
        if not leaving and first.get('kind') == 'move' and npc_portals.door_key(first):
            # Someone already about to go through gets priority.
            if (first.get('x'),first.get('y')) == (threshold.x,threshold.y):
                return False
        neighbors = [threshold.moved(dx,dy) for dx,dy in ((-1,0),(1,0),(0,1),(0,-1))]
        # Move each member of a short queue at most one cell. Try empty
        # ground first and stop after three people, even in dense crowds.
        for dest in sorted(neighbors,key=lambda p: not self.movement_passable(other,p,minute)):
            if dest in trail or not self._walk_cost(other, dest, minute):
                continue
            if not self.movement_passable(other, dest, minute):
                if len(trail) >= 2 or not self.step_aside(dest, minute, trail=trail+(threshold,)):
                    continue
                if not self.movement_passable(other, dest, minute):
                    continue
            if first.get("kind") == "move":
                first.pop("_local_path", None)
                first.pop("_local_path_goal", None)
                first.pop("_yield_until", None)
            elif self._protected_plan(other):
                # Return to the real station before continuing paid/reserved work.
                other.tasks.insert(0,dict(kind="move", physical_path=True, exact=True,
                                          x=threshold.x,y=threshold.y,z=threshold.z))
            other.x, other.y = dest.x, dest.y
            other.fx, other.fy = .5, .5
            self._face_step(other, threshold.x, threshold.y)
            self._index_npc(other)
            return True
        return False

    def yield_doorway(self, threshold, minute):
        """Give an idle bystander a real walk off an occupied portal. Protect work and cargo."""
        for other in self.nearby_npcs(threshold, 0):
            if self._inside(other) or self.speaking(other) or self._protected_plan(other):
                continue
            if other.tasks and other.tasks[0].get("kind") != "wait":
                continue
            p = walking.stand_near(self, other, threshold, minute)
            if p != threshold:
                other.tasks.insert(0, dict(kind="move", physical_path=True, exact=True,
                                           x=p.x, y=p.y, z=p.z, clear_frontage=True))

    def _plan_walk(self, npc, start, goal, minute, exact):
        occupied, merging = walking.traffic(self.state, self, start, 40, npc.uid)
        wet = walking.wet_ground(self.building, start, minute)
        def cost(p):
            point = p.x, p.y
            if point in occupied:
                return 0
            step = self._walk_cost(npc, p, minute, wet)
            return step + 6 if step and point in merging else step

        radius = 0
        if max(abs(start.x-goal.x), abs(start.y-goal.y)) <= 40:
            # Prefer the destination itself. Stopping one cell short can
            # strand a worker in a doorway. Only blocked interactions may
            # fall back to an adjacent cell. Leased exact stations must wait.
            if not cost(goal):
                if exact and ((goal.x, goal.y) not in occupied
                              or not self._walk_cost(npc, goal, minute, wet)):
                    return []
                # A busy threshold can clear before arrival. Approach it now,
                # but only the exact cell can complete a lease or portal walk.
                radius = 1
            if not any(cost(goal.moved(dx, dy)) for dx, dy in ((0,-1),(-1,0),(1,0),(0,1))):
                return []
        return local_path(start, goal, cost, 1000, goal_radius=radius,
                          min_cost=walking.ROAD_COST, waypoint=True)

    def _route_failed(self, npc, task, minute):
        """Back off on simulation minutes. Never discard paid cargo or trips."""
        if task.get("clear_frontage"):
            npc.tasks.pop(0)
            return
        failures = min(4, task.get("_route_failures", 0) + 1)
        task["_route_failures"] = failures
        # A single moving blocker can clear by the very next tick.
        task["_yield_until"] = minute + (1, 10, 15, 30)[failures-1]
        npc.routine_phase = "route_blocked"
        goal = task.get("schedule_goal")
        if failures >= 4 and task.get("pump_key"):
            from . import mine_crews
            mine_crews.cancel(self.state, npc, task["pump_key"])
            return
        if failures < 4 or not goal:
            return
        if self._protected_plan(npc):
            # A lapsed station lease cannot ever complete. The inputs stay
            # where they are, and the next order must reserve its own slot.
            if not task.get("reservation_uid") or any(
                step.get(key) for step in npc.tasks
                for key in ("trip_uid", "delivery_uid", "shipment_uid", "door_answer_uid")
            ):
                return
            lease = self.state.activity_reservations.get(task["reservation_uid"])
            if lease and lease.status in {"reserved", "active"}:
                return
            if self.activities:
                self.activities.cancel_actor(npc.uid, minute)
        if npc.z != 0:
            return
        # Release an inaccessible scheduled routine as a whole. Popping just
        # the move could execute its effect without reaching the destination.
        npc.memories = [m for m in npc.memories if m.get("type") != "route_blocked"][-39:]
        npc.memories.append(dict(type="route_blocked", subject=goal, minute=minute,
                                 salience=3, valence=-2))
        npc.tasks.clear()

    def _is_active_local(self,npc:NPCState,player_pos:WorldPos)->bool:
        if self.lod is not None:
            return self.lod.npc_tier(player_pos,npc)=="A"
        return npc.z==player_pos.z and max(abs(npc.x-player_pos.x),abs(npc.y-player_pos.y))<=64

    def _tick_managed(self,npc:NPCState,player_pos:WorldPos)->bool:
        if self._is_active_local(npc,player_pos):
            return True
        # Let an already planned local walk finish at a prepared doorstep
        # just beyond Tier A, including a route detouring around a long wall.
        if (npc.tasks and npc.z == player_pos.z == 0 and npc_portals.door_key(npc.tasks[0])
                and max(abs(npc.x-player_pos.x), abs(npc.y-player_pos.y)) <= 80
                and max(abs(npc.tasks[0].get("x", npc.x)-player_pos.x),
                        abs(npc.tasks[0].get("y", npc.y)-player_pos.y)) <= 80):
            return True
        mining_active=self.mining is not None and self.mining.has_active_trip(npc)
        ashore = npc.occupation in ("dock_porter", "sailor") and bool(self.state.merchant_ships)
        # A keeper may live across a large capital or walk to a distant well.
        # Keep the same bounded Tier-B commute as an active dock worker.
        profession_active=ashore or npc.occupation == "innkeeper" or (self.professions is not None and self.professions.has_active_work(npc)) or any(
            task.get("inn_evening") or task.get("dock_ship") or task.get("commerce_task") or task.get("hired_by") or task.get("departure")
            or task.get("action") == "market_shift" for task in npc.tasks)
        if not (mining_active or profession_active):
            return False
        # Explicit profession trips may cross the immediate viewport boundary.
        # Tier B keeps those bounded physical plans on the fixed tick.
        if self.lod is not None:
            return self.lod.npc_tier(player_pos,npc)=="B"
        return max(abs(npc.x-player_pos.x),abs(npc.y-player_pos.y))<=256

    def _advance_needs(self,npc:NPCState,town,*,physical_meals=False)->None:
        if not physical_meals:
            npc.hunger=min(100,npc.hunger+3);npc.thirst=min(100,npc.thirst+5);npc.rest=min(100,npc.rest+2)
        defaults={"social":20,"safety":15,"health":0,"faith":10,"learning":10,"purpose":20}
        for key,value in defaults.items():npc.needs.setdefault(key,value)
        npc.needs["social"]=min(100,npc.needs["social"]+2)
        npc.needs["health"]=min(100,max(npc.needs["health"],100-npc.hp)+(8 if npc.infections else 0))
        if npc.occupation=="priest":npc.needs["faith"]=min(100,npc.needs["faith"]+3)
        if npc.occupation=="scholar" or "curious" in npc.traits:npc.needs["learning"]=min(100,npc.needs["learning"]+2)
        if town.food_stress>55:npc.needs["safety"]=min(100,npc.needs["safety"]+2)

    def decision_update(self,minute:int,player_pos:WorldPos,execute_active:bool=False)->None:
        """Run coarse need/decision cadence without driving active locomotion.

        Tier-A execution belongs to tick_update during normal play. Long
        fast-forwards may request execute_active to retain bounded legacy
        coarse progress instead of replaying every exact local tick.
        """
        for uid in tuple(self._schedule_blocks):
            actor=self.state.npcs.get(uid)
            if actor is None or not actor.alive:self._schedule_blocks.pop(uid,None)
        if self.activities is not None:self.activities.cleanup(minute)
        provisioned_towns=set()
        from . import tavern_visits
        evenings=tavern_visits.open_tables(self,minute)
        for npc in self._indexed_npcs(minute):
            if not npc.alive:
                self._schedule_blocks.pop(npc.uid,None)
                continue
            inside = self._inside(npc)
            physical_meals = (self.households is not None and npc.settlement_id
                              and self.households.manages_meals(npc))
            if physical_meals:
                npc_metabolism.advance_hour(npc, minute)
            # Existing wounds still progress indoors. Outdoor fire exposure
            # requires a surface actor and a world with a fire index.
            if npc.wounds or npc.pain or npc.blood < 100 or (not inside and getattr(self.state, "fires", None)):
                npc_trauma.update(self, npc, minute, local=self._is_active_local(npc, player_pos))
                if not npc.alive or trauma.blackout(npc.wounds, minute):
                    continue
            if inside or npc.backstory.get("post") and npc.uid.startswith(("bandit:","office:")):continue
            tier=None
            if self.lod is not None:
                tier=self.lod.npc_tier(player_pos,npc)
                if not self.lod.should_update(tier,minute,"ai"):continue
            elif abs(npc.x-player_pos.x)+abs(npc.y-player_pos.y)>1200:continue
            town=self.state.settlements.get(npc.settlement_id)
            if not town:continue
            self._advance_needs(npc,town,physical_meals=physical_meals)
            if self.speaking(npc) or party.reserved(self.state,npc.uid,minute):
                continue
            if not npc.home_id:self._assign_property(npc,town)
            self.refresh_schedule(npc,town,minute)
            if evenings and town.uid in evenings:
                tavern_visits.invite(self,npc,town,minute,evenings[town.uid])
            if not npc.tasks:self._choose_goal_and_plan(npc,town,minute)
            active=self._tick_managed(npc,player_pos)
            if active and town.uid not in provisioned_towns:
                provisioned_towns.add(town.uid)
                equipment=getattr(self.settlement_population,"equipment",None)
                provision=getattr(equipment,"provision_settlement",None)
                if callable(provision):provision(town)
            # Local timed routines can complete at this boundary too. Exact
            # locomotion and reserved work still belong to the fixed tick.
            task=npc.tasks[0] if npc.tasks else {}
            task_kind=task.get("kind","")
            profession_task=self.professions is not None and self.professions.is_physical_task(task)
            physical_task=profession_task or task.get('commerce_task') or task.get('storage_task') or task_kind in {"move","activity","mining_transition"} or (task_kind=="perform" and task.get("action") in {"mining_deposit","answer_door"})
            if active and not execute_active and self._timed_routine(task):
                self.execute_tick(npc,town,minute,player_pos)
            elif execute_active or not active or not physical_task:
                self._execute_task(npc,town,minute,player_pos)

    def tick_update(self,minute:int,player_pos:WorldPos)->None:
        """Execute one deterministic action slice for physically active NPCs."""
        if self.activities is not None:self.activities.cleanup(minute)
        # This is the single interior routine clock. Rendering may interpolate
        # presentation but cannot execute domestic actions or move residents.
        interior_start=set(getattr(self.state,"interior_actors",{})) if self.interiors is not None else set()
        if self.interiors is not None:self.interiors.tick_update(minute)
        from worldseed.systems.pen_routines import tend_pens
        tend_pens(self, minute, player_pos)
        sim = getattr(self.interiors,"sim",None)
        from .beast_alarm import step as alarm_step
        from .rummage import investigate
        if sim and getattr(self.state,"player_party",()):
            party.follow(sim)
        from .road_parties import coordinate
        walkers = tuple(self.tick_managed_npcs(player_pos))
        hold = coordinate(sim, (n for n in walkers if n.uid not in interior_start and not self.speaking(n)),
                          minute) if sim else set()
        for npc in self._indexed_tick_npcs(walkers,minute):
            if party.reserved(self.state,npc.uid,minute):continue
            if not npc.alive or npc.uid in interior_start or self._inside(npc) or self.speaking(npc):continue
            if sim and npc.memories and alarm_step(sim, npc, minute):
                continue
            if sim and investigate(sim,npc,minute):
                continue
            if npc.uid in hold:
                continue
            if sim and (getattr(self.state,"frontier",None) or getattr(self.state,"watch",None)
                        or getattr(self.state,"player_bounties",None) or getattr(self.state,"graves",None)
                        or getattr(self.state,"player_stolen_goods",None)):
                from .bounty_board import escort
                if escort(sim,npc,minute):continue
                from .watch_patrol import patrol
                if patrol(sim,npc,minute):continue
            if sim and npc.uid in getattr(getattr(sim,"property_security",None),"rounds",()):
                from . import lock_rounds
                if lock_rounds.outside(sim,npc,minute):continue
            if sim and getattr(self.state,"frontier",None):
                from .custody import outdoor
                if outdoor(sim,npc,minute):continue
            town=self.state.settlements.get(npc.settlement_id)
            if not town:continue
            if npc.occupation == "merchant" and 1125 <= minute%1440 < 1140:
                from .npc_commerce import at_market, market_frontage
                from .market_counter import pack_up
                if sim and self.settlement_physicalization:
                    point = market_frontage(self.settlement_physicalization,town)
                    if point and at_market(self.state,self.settlement_physicalization,npc,town,point):
                        pack_up(sim,npc,town,minute)
            if not npc.home_id:self._assign_property(npc,town)
            self.refresh_schedule(npc,town,minute)
            if not npc.tasks:self._choose_goal_and_plan(npc,town,minute)
            # Timed domestic routines release their next walk on this tick;
            # productive work remains on its own duration/reservation authority.
            if npc.tasks:
                task=npc.tasks[0];kind=task.get("kind")
                profession_task=self.professions is not None and self.professions.is_physical_task(task)
                if self._timed_routine(task) or profession_task or task.get('commerce_task') or task.get('storage_task') or kind in {"move","activity","mining_transition"} or (kind=="perform" and task.get("action") in {"mining_deposit","answer_door"}):
                    self.execute_tick(npc,town,minute,player_pos)

    def hourly_update(self,minute:int,player_pos:WorldPos)->None:
        """Compatibility entry point for older callers/tests."""
        self.decision_update(minute,player_pos,execute_active=True)

    def _binding_destination(self,structure_id:str,room_id:str,town)->WorldPos:
        if self.settlement_physicalization is not None and structure_id:
            target=self.settlement_physicalization.destination_for(structure_id,room_id)
            if target is not None:return target
        return WorldPos(int(town.x),int(town.y),0)

    def _service_destination(self,town,functions)->WorldPos:
        if self.settlement_physicalization is not None:
            target=self.settlement_physicalization.destination_for_function(town.uid,functions)
            if target is not None:return target
        return WorldPos(int(town.x),int(town.y),0)

    def _guard_destination(self, npc, town, minute):
        """Keep a local watch shift within reach of the settlement."""
        radius = int(getattr(self.lod, "A_RADIUS", 64)) // 2
        def local(point):
            return max(abs(point.x-npc.x), abs(point.y-npc.y)) <= radius
        if getattr(town, "founding_population", 0):
            from worldseed.systems.town_arrivals import watch_target
            post = watch_target(self.settlement_physicalization,npc,town,self.seed,minute)
            if post:
                return post,None
        if self.route_planner is not None:
            monument = self.route_planner.territory_target_for_settlement(town.uid)
            if monument is not None and local(monument):
                return WorldPos(monument.x, monument.y), monument
            if getattr(town, "frontier_status", "core") in {"frontier","contested"}:
                post = self.route_planner.patrol_destination_for_settlement(town.uid)
                if post is not None and local(post):
                    return post, None
        watch = self._service_destination(town, ("watchhouse",))
        lookup = getattr(self.settlement_physicalization, "skeleton_for", None)
        skeleton = lookup(town.uid) if callable(lookup) else None
        if skeleton is not None:
            gates = [WorldPos(x,y) for x,y in sorted(skeleton.plan.gateway_cells)
                     if max(abs(x-town.x),abs(y-town.y)) <= radius]
            stops = [watch, *gates]
            commons = getattr(skeleton.plan, "common_cells", ())
            if commons:
                stops.append(self._meeting_place(npc, town, minute))
            return stops[(minute//60) % len(stops)], None
        return watch, None

    def _meeting_place(self, npc, town, minute):
        physical = self.settlement_physicalization
        lookup = getattr(physical, "skeleton_for", None)
        skeleton = lookup(town.uid) if lookup else None
        commons = getattr(getattr(skeleton, "plan", None), "common_cells", ())
        if commons and getattr(physical, "cell_at", None):
            market = physical.market_points.get(town.uid, WorldPos(town.x, town.y))
            # Start with a seat beside a neighbor already waiting to chat.
            candidates = []
            busy = walking.destinations(self, npc, market)
            for x,y in commons:
                if (x,y) in busy:
                    continue
                p = WorldPos(x,y)
                cell = physical.cell_at(p)
                if (cell and cell.road_ids) or not self.movement_passable(npc, p, minute):
                    continue
                company = any(n.uid != npc.uid and n.goal == "socialize" and not self._inside(n)
                              and abs(n.x-x)+abs(n.y-y)==1 for n in self.nearby_npcs(p,1))
                candidates.append((not company, abs(x-market.x)+abs(y-market.y),
                                   abs(x-npc.x)+abs(y-npc.y), y, x, p))
            if candidates:
                return min(candidates)[-1]
        return self._service_destination(town,("market","shrine"))

    def _social_partner(self, npc, minute, radius):
        """Consider residents who are actually outdoors and free to meet."""
        kin=set(npc.parents)|set(npc.children)|set(npc.kinship)
        if npc.spouse_uid:kin.add(npc.spouse_uid)
        def rank(other):
            prefer_work = npc.occupation == "unemployed" and not npc.employment and other.workplace_id
            return (not prefer_work, other.uid not in kin, abs(npc.x-other.x)+abs(npc.y-other.y),
                    -npc.relationships.get(other.uid,{}).get("affection",0),
                    hash_u64(self.seed,"social-target",npc.uid,minute//60,other.uid),other.uid)
        peers = (p for p in self.nearby_npcs(WorldPos(npc.x,npc.y,npc.z),radius)
                 if p.uid != npc.uid and p.settlement_id == npc.settlement_id
                 and not self._inside(p) and abs(p.x-npc.x)+abs(p.y-npc.y) <= radius
                 and (not p.tasks or p.goal=="socialize") and not self._protected_plan(p))
        return min(peers,key=rank,default=None)

    def _routine_bias(self,npc:NPCState,minute:int,block=None,goal:str|None=None)->dict[str,int]:
        """Personal timeline preferences; urgent needs retain priority."""
        block=block or schedule_at(npc,self.seed,minute)
        goal=goal or preferred_goal(npc,self.seed,minute,block)
        out={key:0 for key in ("eat","drink","rest","work","socialize","guard","worship","learn","heal")}
        bonus={"work":55,"guard":90,"school":165,"meal":120,"sleep":220,
               "leisure":150,"personal":150}[block.activity]
        # The tavern provides a shift meal on site. Reach the counter before
        # seeking an ordinary meal elsewhere. Urgent needs still preempt work.
        out[goal] = 330 if npc.occupation == "innkeeper" and block.activity == "work" else bonus
        return out

    def _urgent_goals(self,npc:NPCState,town,minute:int)->set[str]:
        goals=set()
        if npc.hunger>=80:goals.add("eat")
        if npc.thirst>=75 and not npc_water.retry_later(npc,town,minute):goals.add("drink")
        if npc.rest>=80:goals.add("rest")
        if npc.hp<=50 or npc.needs.get("health",0)>=60:goals.add("heal")
        if npc.hunger>=85 and npc.wealth<=1 and ("greedy" in npc.traits or town.food_stress>=70):goals.add("steal")
        return goals

    def _protected_plan(self,npc:NPCState, *, allow_guard_duty=False)->bool:
        """Finish a reserved batch, cargo transfer or paid trade before replanning.

        Timelines never own goods or station reservations. Those authorities
        keep their current chain until its existing completion/deposit path runs.
        """
        if self.mining is not None and self.mining.has_active_trip(npc):return True
        for task in npc.tasks:
            if any(task.get(key) for key in ("dock_ship","profession_task","commerce_task","storage_task",
                    "reservation_uid","trip_uid","delivery_uid","shipment_uid","door_answer_uid")):
                return True
            if task.get("action")=="answer_door" or task.get("departure"):return True
            if allow_guard_duty and task.get("action") in {"guard","territory_guard"}:
                continue
            if (task.get("kind")=="perform" and task.get("action") in
                    {"work","market_shift","hired_shift","eat","heal","learn","steal","guard","territory_guard"}
                    and "started_minute" in task):return True
        return False

    def refresh_schedule(self,npc:NPCState,town,minute:int)->None:
        """Reconsider safe routines at a phase boundary or an urgent need.

        This fixed-tick check does not advance needs or execute economic effects.
        The first observation keeps an existing save's plan until its next
        boundary, while urgent needs can redirect an ordinary domestic walk.
        """
        block=schedule_at(npc,self.seed,minute)
        token=(int(minute)//1440,block.start_minute,block.end_minute,block.activity)
        previous=self._schedule_blocks.get(npc.uid)
        self._schedule_blocks[npc.uid]=token
        if npc.occupation=="innkeeper" and block.is_work and npc.hp>=30:
            from .inn_staff import report_for_work
            report_for_work(self,npc,minute)
        if npc.tasks and npc.tasks[0].get("inn_evening") and npc.tasks[0]["kind"] == "move":
            if minute >= npc.tasks[0]["inn_evening"] or self._urgent_goals(npc,town,minute):
                npc.tasks = [t for t in npc.tasks if not t.get("inn_evening")]
        if npc.tasks and npc.tasks[0].get("reason") == "settle_in":
            if self._urgent_goals(npc,town,minute) or minute > npc.tasks[0]["complete_minute"]:
                npc.tasks.pop(0)
        if not npc.tasks or self._protected_plan(npc):return
        planned=next((str(task["schedule_goal"]) for task in npc.tasks if task.get("schedule_goal")),"")
        # Unmarked/legacy tasks may be an explicit caller/player plan rather
        # than a scheduled AI routine. Finish that bounded plan before taking
        # ownership; the default NPC goal alone is not evidence of ownership.
        if not planned:return
        urgent=self._urgent_goals(npc,town,minute)
        changed=previous is not None and previous!=token
        if not changed and not (urgent and planned not in urgent):return
        goal,_=self.select_utility_goal(npc,town,minute)
        if goal==planned:return
        if self.activities is not None:self.activities.cancel_actor(npc.uid,minute)
        npc.tasks.clear()
        if not self._inside(npc):self.generate_plan(npc,town,minute,goal)

    def select_utility_goal(self,npc:NPCState,town,minute:int)->tuple[str,int]:
        war=bool(self.state.factions.get(npc.faction_id).at_war) if npc.faction_id in self.state.factions else False
        needs=npc.needs
        block=schedule_at(npc,self.seed,minute)
        scheduled_goal=preferred_goal(npc,self.seed,minute,block)
        routine=self._routine_bias(npc,minute,block,scheduled_goal)
        scores={
            "eat":npc.hunger*3+routine["eat"],
            "drink":npc.thirst*4+routine["drink"],
            "rest":npc.rest*2+routine["rest"]+(80 if npc.rest>=80 else 0),
            "work":((65+(25 if "ambitious" in npc.traits else 0)-npc.hunger)+routine["work"]) if (npc.workplace_id or npc.employment) and block.activity=="work" else 0,
            "socialize":needs.get("social",0)*2+(15 if "kind" in npc.traits else 0)+routine["socialize"],
            "guard":((50 if npc.occupation=="guard" else 0)+(35 if war else 0)+routine["guard"]) if block.activity=="guard" else 0,
            "heal":max((100-npc.hp)*4,needs.get("health",0)*3)+routine["heal"],
            "worship":(needs.get("faith",0)*2+routine["worship"]) if npc.occupation=="priest" or needs.get("faith",0)>55 or scheduled_goal=="worship" else 0,
            "learn":(needs.get("learning",0)*2+routine["learn"]) if npc.occupation=="scholar" or "curious" in npc.traits or npc.age<16 or scheduled_goal=="learn" else 0,
        }
        from .moodlets import company, bonus
        mood = tuple(company(npc,minute))
        if mood:
            scores["socialize"] += bonus(mood,"charm")
            if scores["work"] > 0:
                scores["work"] = max(1,scores["work"]+bonus(mood,"vigor"))
        # Unmet social needs can saturate when everyone else is busy. Do not
        # spend every subsequent shift looking for a conversation partner.
        # Meals, thirst, fatigue, health and urgent overrides keep full weight.
        if scheduled_goal in {"work","guard"} and scores[scheduled_goal] > 0:
            for leisure in ("socialize","worship","learn"):
                scores[leisure] //= 5
        if npc.hunger>=80:scores["eat"]+=90
        if npc.thirst>=75:scores["drink"]+=100
        if npc.hunger>=85 and npc.wealth<=1 and ("greedy" in npc.traits or town.food_stress>=70):
            scores["steal"]=npc.hunger*3+25
        urgent=self._urgent_goals(npc,town,minute)
        if npc_water.retry_later(npc,town,minute):
            scores["drink"]=0
        blocked = {m.get("subject") for m in npc.memories
                   if m.get("type") == "route_blocked" and 0 <= minute - m["minute"] < 45}
        eligible=(urgent - blocked) or (scores.keys() - blocked)
        best=max(eligible,key=lambda key:(scores[key],key));best_score=scores[best]
        # Hysteresis compares today's utility, never the historical peak. A
        # satisfied thirst/sleep goal must release the actor to their next need.
        current_score=scores.get(npc.goal,0)
        if npc.goal in eligible and current_score*110//100>=best_score:
            best=npc.goal;best_score=current_score
        npc.goal=best;npc.goal_score=best_score
        return best,best_score

    def generate_plan(self,npc:NPCState,town,minute:int,goal:str|None=None)->None:
        if self._inside(npc):return
        goal=npc.goal if goal is None else goal
        self._generate_plan(npc,town,minute,goal)
        for task in npc.tasks:task["schedule_goal"]=goal

    def _generate_plan(self,npc:NPCState,town,minute:int,goal:str)->None:
        if self._inside(npc):return
        center=WorldPos(int(town.x),int(town.y),0)
        if goal=="work":
            if npc.occupation == "innkeeper":
                from .inn_staff import commute
                npc.tasks = commute(self.interiors.sim, npc)
                return
            ensure_assignments=getattr(self.economy,"ensure_work_assignments",None)
            if npc.work_assignment_day!=int(minute)//1440 and callable(ensure_assignments):
                ensure_assignments(town,minute)
            if npc.employment and getattr(self.economy, "employment", None):
                shift = self.economy.employment.plan(npc, town, minute)
                npc.tasks = shift or [dict(kind="wait", reason="work", duration_minutes=20)]
                return
            if shift := dock_work.plan(self, npc, town):
                npc.tasks = shift
                return
            if not npc.assigned_process_id and npc.occupation not in {"guard","priest","scholar","merchant","healer","cook","herder"}:
                from worldseed.systems.market_work import plan_shift
                shift = plan_shift(self.households, npc, town, minute)
                if shift:
                    npc.tasks = shift
                    return
            if npc.occupation == "miner" and self.state.mine_pumps and self.mining:
                from . import mine_crews
                crew = mine_crews.plan(self, npc, town, minute)
                if crew:
                    npc.tasks = crew
                    return
            if self.mining is not None and self.mining.supports_physical_work(npc,town):
                physical_tasks=self.mining.plan_work(npc,town,minute)
                if physical_tasks:
                    npc.tasks=physical_tasks
                    return
                # A realized miner with a real workplace/cave authority must
                # wait for a viable vein/reservation rather than mint abstract ore.
                self._wait_for_work(npc,town)
                return
            if self.professions is not None and self.professions.supports_physical_work(npc,town):
                physical_tasks=self.professions.plan_work(npc,town,minute)
                if physical_tasks:
                    npc.tasks=physical_tasks
                    return
                if npc.routine_phase == "workshop_idle":
                    from worldseed.systems.market_work import plan_shift
                    shift = plan_shift(self.households, npc, town, minute)
                    if shift:
                        npc.tasks = shift
                        return
                self._wait_for_work(npc,town)
                return
            if self.activities is not None:
                physical_required=self.activities.supports_physical_work(npc,town)
                physical_tasks=self.activities.plan_work(npc,town,minute)
                if physical_tasks:
                    npc.tasks=physical_tasks
                    return
                if physical_required:
                    # A real nearby workplace exists but every compatible slot
                    # is reserved. Wait and retry on a later tick; never ghost
                    # through the reservation with abstract representative work.
                    self._wait_for_work(npc,town)
                    return
            target=self._binding_destination(npc.workplace_id,npc.work_room_id,town)
            npc.tasks=[{"kind":"move","x":target.x,"y":target.y},{"kind":"perform","action":"work"}]
        elif goal=="rest":
            target=self._binding_destination(npc.home_id,npc.home_room_id,town)
            entry=self._home_entry_task(npc)
            npc.tasks=[entry or {"kind":"move","x":target.x,"y":target.y},{"kind":"perform","action":"rest"}]
        elif goal=="eat":
            entry=self._home_entry_task(npc)
            if self.households is not None and self.households.manages_meals(npc):
                if household_meals.carried_food(self.households,npc):
                    npc.tasks=[entry] if entry else [{"kind":"perform","action":"eat"}]
                    return
                steps=household_meals.pantry_steps(self.households,npc,town)
                if steps:
                    if not steps[0].get("interior_storage_door_uid"):
                        steps.append(entry or {"kind":"perform","action":"eat"})
                    npc.tasks=steps
                    return
                price,iid=household_meals.market_food(self.households,town)
                h=self.state.households[npc.family_uid]
                if not iid or self.households.household_wealth(h)<price:
                    # Searching an empty market all shift prevents the very
                    # harvest or wage that would relieve this shortage.
                    if iid and household_meals.plan_distress_sale(self.households, npc, town, minute):
                        return
                    shift=schedule_at(npc,self.seed,minute)
                    if shift.is_work and (npc.workplace_id or npc.employment):
                        npc.goal=shift.activity
                        self._generate_plan(npc,town,minute,npc.goal)
                    else:
                        npc.tasks=[{"kind":"wait","reason":"food","duration_minutes":30}]
                    return
                target=self.households.commerce.market_position(town)
                npc.tasks=[{"kind":"move","x":target.x,"y":target.y,"z":target.z,"physical_path":True},
                           {"kind":"perform","action":"eat"}]
                return
            if entry is not None:
                # Eat in the actual furnished home, at the dining furniture.
                npc.tasks=[entry]
            else:
                target=self._service_destination(town,("market",))
                npc.tasks=[{"kind":"move","x":target.x,"y":target.y},{"kind":"perform","action":"eat"}]
        elif goal=="drink":
            trip=npc_water.plan_drink(self.professions,npc,town,minute)
            if trip is None:
                # Only unmaterialized settlements retain coarse domestic use.
                trip=[{"kind":"move","x":center.x,"y":center.y},{"kind":"perform","action":"drink"}]
            npc.tasks=trip
        elif goal=="guard":
            target,monument=self._guard_destination(npc,town,minute)
            if not monument:
                target = walking.stand_near(self, npc, target, minute)
            npc.tasks=[{"kind":"move","x":target.x,"y":target.y,"exact":True,"physical_path":True},{"kind":"perform","action":"territory_guard" if monument else "guard","monument_uid":monument.uid if monument else ""}]
        elif goal=="heal":
            target=self._service_destination(town,("clinic",))
            npc.tasks=[{"kind":"move","x":target.x,"y":target.y},{"kind":"perform","action":"heal"}]
        elif goal=="worship":
            target=self._service_destination(town,("shrine",))
            npc.tasks=[{"kind":"move","x":target.x,"y":target.y},{"kind":"perform","action":"worship"}]
        elif goal=="learn":
            target=self._service_destination(town,("archive","school"))
            target = walking.stand_near(self, npc, target, minute)
            npc.tasks=[{"kind":"move","x":target.x,"y":target.y,"exact":True},{"kind":"perform","action":"learn"}]
        elif goal=="steal":
            target=self._service_destination(town,("market",))
            npc.tasks=[{"kind":"move","x":target.x,"y":target.y},{"kind":"perform","action":"steal"}]
        elif goal=="socialize":
            other=self._social_partner(npc,minute,18)
            if other is not None:
                if npc.home_id and (other.uid == npc.spouse_uid or other.uid in npc.kinship
                                    or other.uid in npc.parents or other.uid in npc.children):
                    # Kin meet at the household. Keep that destination fixed
                    # while friends in the street can follow a moving partner.
                    target = self._binding_destination(npc.home_id,npc.home_room_id,town)
                    walk = {"kind":"move","x":target.x,"y":target.y}
                else:
                    walk = {"kind":"move","x":other.x,"y":other.y,"meet_uid":other.uid}
                npc.tasks=[walk, {"kind":"social","target":other.uid}]
            else:
                target=self._meeting_place(npc,town,minute)
                npc.tasks=[{"kind":"move","x":target.x,"y":target.y,"exact":True},
                           {"kind":"wait","reason":"company","duration_minutes":5}]
    def _wait_for_work(self,npc:NPCState,town)->None:
        # No viable resource/station/input means wait at the real workplace;
        # never replace the missing exact work with invented production.
        workplace=self._binding_destination(npc.workplace_id,npc.work_room_id,town)
        target=walking.stand_near(self, npc, workplace, self.state.clock_minute)
        walk={"kind":"move","x":target.x,"y":target.y}
        # Only a selected waiting spot needs exact arrival. If the apron
        # is full, approach the workplace without claiming its threshold.
        if target != workplace:
            walk["exact"]=True
        npc.tasks=[walk, {"kind":"wait","reason":"work","duration_minutes":15}]

    def _choose_goal_and_plan(self,npc:NPCState,town,minute:int)->None:
        goal,_score=self.select_utility_goal(npc,town,minute)
        self.generate_plan(npc,town,minute,goal)

    def execute_tick(self,npc:NPCState,town,minute:int,player_pos:WorldPos,*,visit=False)->None:
        if not npc.tasks or (self._inside(npc) and not visit) or party.reserved(self.state,npc.uid,minute):return
        if not visit and npc.tasks[0].get("kind") == "perform":
            npc_portals.resume_service(self, npc, town, minute)
        # A resident preparing to leave home is already at a surveyed
        # spawn. Do not send the whole household looking for a waiting
        # place at once. Live doorway pressure can still request step_aside.
        if (not visit and npc.tasks[0].get("kind") == "wait"
                and npc.tasks[0].get("reason") != "settle_in"):
            npc_portals.clear_waiter(self, npc, minute)
        task=npc.tasks[0]
        if task.get("kind")=="move":
            if task.get("meet_uid"):
                friend = self.state.npcs.get(task["meet_uid"])
                if not friend or self._inside(friend) or not friend.alive or (
                        friend.tasks and friend.goal != "socialize"):
                    npc.tasks.clear()
                    return
                if (task["x"],task["y"]) != (friend.x,friend.y):
                    task.pop("_route_failures",None)
                    task.pop("_yield_until",None)
                task.update(x=friend.x, y=friend.y, z=friend.z)
            npc.routine_phase="walking_to_"+str(npc.goal or "destination")
        elif self._timed_routine(task):
            if task.get("kind") == "social" and task.get("schedule_goal") == "socialize":
                friend = self.state.npcs.get(task["target"])
                if (not friend or self._inside(friend) or not friend.alive or friend.z != npc.z
                        or abs(npc.x-friend.x)+abs(npc.y-friend.y) > 1
                        or (friend.tasks and friend.goal != "socialize")):
                    npc.tasks.pop(0)
                    return
                npc.facing_dx, npc.facing_dy = friend.x-npc.x, friend.y-npc.y
            action="socialize" if task.get("kind")=="social" else str(task.get("action",task.get("reason","wait")))
            npc.routine_phase="waiting_for_work" if task.get("kind")=="wait" else action
            started, complete, ready = self._routine_clock(task, action, minute)
            task.setdefault("started_minute", started)
            task.setdefault("complete_minute", complete)
            if not ready:
                return
        self._execute_task(npc,town,minute,player_pos,allow_interior_activity=visit)

    def _routine_clock(self, task, action, minute):
        """Keep saved deadlines, including those from before a change to default durations."""
        duration = max(5, int(task.get("duration_minutes", self.ROUTINE_MINUTES.get(action, 15))))
        if task.get("kind") == "perform" and action in {"work", "eat", "heal", "learn", "steal", "guard", "territory_guard"}:
            duration = max(60, duration)
        started = int(task.get("started_minute", minute))
        complete = int(task.get("complete_minute", started + duration))
        return started, complete, int(minute) >= complete

    def execute_interior_activity(self,npc:NPCState,town,minute:int)->None:
        """Use the existing completion authority after continuous indoor arrival."""
        if npc.tasks and npc.tasks[0].get("kind")=="activity":
            self._execute_task(npc,town,minute,WorldPos(npc.x,npc.y,npc.z),allow_interior_activity=True)

    def execute_interior_storage(self,npc:NPCState,town,minute:int)->None:
        """Complete cargo transfers only after the interior mover reaches storage."""
        if npc.tasks and npc.tasks[0].get('kind')=='perform' and npc.tasks[0].get('storage_task'):
            self._execute_task(npc,town,minute,WorldPos(npc.x,npc.y,npc.z),allow_interior_activity=True)

    @_refresh_index_after_execution
    def _execute_task(self,npc:NPCState,town,minute:int,player_pos:WorldPos,*,allow_interior_activity:bool=False)->None:
        if not npc.tasks:return
        if npc.wounds and trauma.blackout(npc.wounds, minute):return
        if self._inside(npc) and not (allow_interior_activity and (npc.tasks[0].get("kind")=="activity"
                or npc.tasks[0].get('storage_task') or npc.tasks[0].get("visit_property"))):return
        if self.storage_access is not None and not self.storage_access.repair_indoor_route(npc):return
        task=npc.tasks[0]
        if task['kind']=='move':
            if task.get("_closed_until", -1) > minute:
                return
            npc_portals.plan_visit(self, npc, town, minute)
            if not npc.tasks or task is not npc.tasks[0] or task.get("_closed_until", -1) > minute:
                return
            # Persisted rest walks may still aim at the former tiled bedroom or
            # at a door moved by a bounded legacy access repair. Rebind only
            # the approach to the same authoritative home/door, not the NPC's
            # position, cargo or the household roster.
            home_walk = bool(task.get("interior_home_door_uid")) or (
                len(npc.tasks) > 1 and npc.tasks[1].get("kind") == "perform"
                and npc.tasks[1].get("action") == "rest")
            if home_walk and self.interiors is not None and self.property_security is not None and not task.get("_approach"):
                current = self._home_entry_task(npc)
                if current is not None:
                    previous = task.get("x"), task.get("y"), task.get("z", npc.z)
                    task.update(current)
                    if previous != (task["x"], task["y"], task["z"]):
                        task.pop("_local_path", None)
                        task.pop("_local_path_goal", None)
            # Legacy saves may contain a pending station walk aimed inside the
            # old tiled shell. Rebind the original reservation, not its goods.
            row=getattr(self.state,"activity_reservations",{}).get(str(task.get("reservation_uid","")))
            if task.get("water_use") and (not row or row.status not in {"reserved","active"}):
                # A delivery can be assigned while waiting at the well.
                # Drop only the expired water chain and its dependent work.
                npc.tasks[:] = [t for t in npc.tasks if t.get("delivery_uid") or t.get("shipment_uid")]
                return
            if task.get("water_use") and row and not task.get("_local_path"):
                npc_water.redirect_occupied_source(self, npc, row, task, minute)
            if self.interiors is not None and self.activities is not None and row is not None and row.target_kind=="fixture":
                if not row.metadata.get("space_id") and self.activities._indoor_target(npc,row.target_uid):
                    self.activities.bind_interior(row,npc)
                if row.metadata.get("space_id"):
                    task.update(x=row.use_x,y=row.use_y,z=row.use_z,exact=True,physical_path=True,
                                interior_work_door_uid=row.metadata["door_uid"],space_id=row.metadata["space_id"])
            start=WorldPos(npc.x,npc.y,npc.z)
            goal=npc_portals.approach(self,npc,task,minute)
            if goal is None:
                return
            portal = npc_portals.door_key(task)
            if portal and not task.get("_stage") and start.z == goal.z and abs(start.x-goal.x)+abs(start.y-goal.y) == 1:
                if self.movement_passable(npc, goal, minute):
                    # A queue is temporary. A cleared doorstep is immediately usable.
                    for key in ("_route_failures", "_yield_until", "_queue_tries"):
                        task.pop(key, None)
                elif walking.traffic(self.state, self, goal, 0, npc.uid)[0]:
                    if self.step_aside(goal, minute):
                        for key in ("_route_failures", "_yield_until", "_queue_tries"):
                            task.pop(key, None)
                    else:
                        self.yield_doorway(goal, minute)
            if task.get("_route_failures") and minute < task.get("_yield_until", -1):
                npc.routine_phase = "route_blocked"
                return
            if goal.z!=npc.z:
                # Vertical movement must use an explicit connector activity.
                self._route_failed(npc, task, minute)
                return
            exact=bool(task.get('exact',False))
            distance=abs(npc.x-goal.x)+abs(npc.y-goal.y)
            flexible = (exact and not portal and task.get("schedule_goal") in {"learn","socialize","guard","work"}
                        and len(npc.tasks) > 1 and not self._protected_plan(npc)
                        and (npc.tasks[1].get("kind") == "wait" or npc.tasks[1].get("action") in {"guard","learn"}))
            if flexible and distance == 1 and not self.movement_passable(npc, goal, minute):
                # A flexible waiting spot can change while walking. Do not
                # reinterpret exact doors, paid work or reserved stations.
                alternative = walking.stand_near(self, npc, goal, minute)
                if alternative != goal:
                    task.update(x=alternative.x, y=alternative.y)
                    task.pop("_local_path", None)
                    return
            continuous_outdoor=bool(
                self.continuous_motion_enabled
                and not (self.interiors is not None and self.interiors.player_presence() is not None)
                and self._tick_managed(npc,player_pos)
            )
            if exact:
                reached=(npc.x,npc.y)==(goal.x,goal.y)
                if reached and continuous_outdoor:
                    reached=abs(float(getattr(npc,'fx',0.5))-0.5)<0.08 and abs(float(getattr(npc,'fy',0.5))-0.5)<0.08
                    if not reached:
                        # A replan can interrupt the last half-step. A* would
                        # return [start], leaving the mover no waypoint at all.
                        task["_local_path"] = [[npc.x, npc.y]]
                        task["_local_path_goal"] = [npc.x, npc.y, npc.z]
                        return
            else:
                reached=distance<=1
            if reached:
                if task.get("_stage"):
                    return
                if task.get("interior_visit_door_uid") and self.interiors is not None:
                    if self.interiors.enter_visit_npc(npc, task["interior_visit_door_uid"], minute):
                        npc.tasks.pop(0)
                    else:
                        self._route_failed(npc, task, minute)
                    return
                if task.get('interior_storage_door_uid') and self.interiors is not None:
                    if self.interiors.enter_storage_npc(npc,task['interior_storage_door_uid']):npc.tasks.pop(0)
                    else:self._route_failed(npc, task, minute)
                    return
                if task.get("interior_work_door_uid") and self.interiors is not None:
                    if task.get("bar_shift") and npc.occupation == "innkeeper":
                        if self.interiors.enter_work_npc(npc, task["interior_work_door_uid"]):
                            npc.tasks.pop(0)
                        else:
                            self._route_failed(npc, task, minute)
                        return
                    reservation=self.state.activity_reservations.get(str(task.get("reservation_uid","")))
                    if reservation is None or reservation.status in {"completed","cancelled"}:
                        npc.tasks.pop(0);return
                    if self.interiors.enter_work_npc(npc,task["interior_work_door_uid"]):npc.tasks.pop(0)
                    else:self._route_failed(npc, task, minute)
                    return
                if task.get("interior_home_door_uid") and self.interiors is not None:
                    if self.interiors.enter_npc(npc,task["interior_home_door_uid"]):
                        if task.get('storage_task'):npc.tasks.pop(0)
                        else:npc.tasks.clear()
                    else:self._route_failed(npc, task, minute)
                    return
                npc.tasks.pop(0);return
            if self.world and (
                bool(task.get('physical_path',False))
                or (abs(npc.x-player_pos.x)<80 and abs(npc.y-player_pos.y)<60 and npc.z==player_pos.z)
            ):
                def passable(p):
                    return self.movement_passable(npc,p,minute)
                cache_goal=[goal.x,goal.y,goal.z]
                cached=list(task.get("_local_path",[])) if task.get("_local_path_goal")==cache_goal else []
                if cached:
                    # A live lock, fire, flood, animal or moved neighbor can
                    # invalidate the first step. Discard disjoint legacy paths too.
                    nx, ny = cached[0]
                    if abs(nx-start.x)+abs(ny-start.y) > 1 or not passable(WorldPos(nx,ny,npc.z)):
                        cached.clear()
                        task.pop("_local_path", None)
                        task.pop("_local_path_goal", None)
                if not cached:
                    if minute < task.get("_yield_until",-1):
                        return
                    task.pop("_yield_until",None)
                    # Two valid detours can mirror one another forever in a
                    # two-wide lane. Choose a single passing walker *before*
                    # either actor searches for an alternative path.
                    def can_enter(walker, p):
                        return self.movement_passable(walker, p, minute)
                    for other in self.nearby_npcs(start,1):
                        if other.uid == npc.uid or self._inside(other):
                            continue
                        detour = passing_steps(npc, other, can_enter)
                        if detour:
                            cached = [[p.x,p.y] for p in detour]
                            task["_yield_until"] = minute + len(detour) + 3
                            break
                        if passing_steps(other, npc, can_enter):
                            task["_yield_until"] = minute + 1
                            return
                    if not cached:
                        path = self._plan_walk(npc, start, goal, minute, exact)
                        cached=[[int(step.x),int(step.y)] for step in path[1:]]
                    if not cached:
                        if exact and distance == 1 and walking.traffic(self.state, self, goal, 0, npc.uid)[0]:
                            # Give a moving occupant a short head start, not
                            # half an hour of backoff on an otherwise valid trip.
                            if task.get("_queue_tries", 0) < 3:
                                task["_queue_tries"] = task.get("_queue_tries", 0) + 1
                                task["_yield_until"] = minute + 2
                                return
                        if flexible and not task.get("_stand_retry"):
                            # A crowd can fill the entire final approach before
                            # arrival. Try one open verge within the same area.
                            alternative = walking.stand_near(self,npc,goal,minute)
                            if alternative != goal:
                                task.update(x=alternative.x, y=alternative.y, _stand_retry=True)
                                return
                        self._route_failed(npc, task, minute)
                        return
                    task.pop("_route_failures", None)
                    task.pop("_queue_tries", None)
                    task["_local_path"]=cached
                    task["_local_path_goal"]=cache_goal
                if cached and continuous_outdoor:
                    # The simulation tick owns path choice; the graphical
                    # realtime phase owns only traversal of this cached path.
                    task["_local_path"]=cached
                    return
                if cached:
                    old_x,old_y=npc.x,npc.y
                    moved=0
                    # Freight may slow the walk but can never extend the normal
                    # three-cell tick, including when resuming a saved task.
                    haul_speed = task.get("haul_speed")
                    if task.get("cart_uid"):
                        haul_speed = dock_haul.travel_speed(self.state, task)
                        if not haul_speed:
                            return
                    while cached and moved<3:
                        if haul_speed is not None and moved >= max(1, 3 * haul_speed // 100):
                            break
                        nx,ny=int(cached[0][0]),int(cached[0][1])
                        step_pos=WorldPos(nx,ny,npc.z)
                        if abs(nx-npc.x)+abs(ny-npc.y) > 1 or not passable(step_pos):
                            cached.clear()
                            task.pop("_local_path",None);task.pop("_local_path_goal",None)
                            break
                        previous_x, previous_y = npc.x, npc.y
                        npc.x,npc.y=nx,ny;cached.pop(0);moved+=1
                        if task.get("cart_uid"):
                            dock_haul.follow(self.state, npc, task, previous_x, previous_y)
                    task["_local_path"]=cached
                    self._face_step(npc,old_x,old_y)
                    if (npc.x,npc.y)==(goal.x,goal.y):
                        if not portal:npc.tasks.pop(0)
                    elif not cached:
                        task.pop("_local_path",None);task.pop("_local_path_goal",None)
                # Never fall through to coarse movement while physically local.
                return
            # aggregate/remote travel is straight-line at coarse fidelity
            old_x,old_y=npc.x,npc.y
            nx=npc.x+(0 if npc.x==goal.x else (1 if goal.x>npc.x else -1))
            ny=npc.y+(0 if npc.y==goal.y else (1 if goal.y>npc.y else -1))
            candidate=WorldPos(nx,ny,npc.z)
            if not self.movement_passable(npc,candidate,minute):
                return
            if task.get("cart_uid") and not dock_haul.travel_speed(self.state, task):
                return
            npc.x,npc.y=nx,ny
            if task.get("cart_uid"):
                dock_haul.follow(self.state, npc, task, old_x, old_y)
            npc.fx=0.5;npc.fy=0.5
            self._face_step(npc,old_x,old_y)
            if (npc.x,npc.y)==(goal.x,goal.y) and not portal:npc.tasks.pop(0)
        elif task['kind']=='wait':
            npc.tasks.pop(0)
            return
        elif task['kind']=='mining_transition':
            if self.mining is None:
                npc.tasks.pop(0);return
            status=self.mining.transition(npc,task,minute)
            if status in {'completed','failed'}:npc.tasks.pop(0)
            return
        elif task['kind']=='activity':
            if self.activities is None:
                npc.tasks.pop(0)
                return
            status=self.activities.progress(task.get('reservation_uid',''),npc.uid,minute)
            row=self.state.activity_reservations.get(str(task.get('reservation_uid','')))
            if status=='not_at_target' and row is not None and row.metadata.get('space_id') and not self._inside(npc):
                npc.tasks.insert(0,{"kind":"move","x":row.use_x,"y":row.use_y,"z":row.use_z,"exact":True,"physical_path":True,"reservation_uid":row.uid,"interior_work_door_uid":row.metadata['door_uid'],"space_id":row.metadata['space_id'],"profession_task":bool(task.get('profession_task'))})
                return
            if status=='completed':
                npc.tasks.pop(0)
                if task.get('on_complete')=='work':
                    self._work(npc,town,minute)
                    npc.needs['purpose']=max(0,npc.needs.get('purpose',0)-20)
                elif task.get('on_complete')=='mining_extract' and self.mining is not None:
                    if self.mining.complete_extract(npc,task.get('trip_uid',''),minute):
                        npc_trauma.work_accident(self, npc, minute, task['on_complete'])
                    npc.needs['purpose']=max(0,npc.needs.get('purpose',0)-12)
                elif str(task.get('on_complete','')).startswith('profession_') and self.professions is not None:
                    if self.professions.complete_activity(npc,town,task,minute):
                        npc_trauma.work_accident(self, npc, minute, task['on_complete'])
                        npc.needs['purpose']=max(0,npc.needs.get('purpose',0)-14)
            elif status in {'failed','cancelled'}:
                npc.tasks.pop(0)
            return
        elif task['kind']=='perform':
            action=task['action'];npc.tasks.pop(0)
            if task.get("dock_ship"):
                dock_work.perform(self, npc, town, task, minute)
                return
            if action=='household_take_food' and self.households is not None:
                household_meals.take_food(self.households,npc,town,task,minute)
            elif action=='eat':
                if self.households is not None and self.households.manages_meals(npc):
                    if not household_meals.serve_carried(self.households,npc,minute):
                        household_meals.buy_meal(self.households,npc,town,minute)
                    return
                food=next((iid for iid in FOODS if town.stocks.get(iid,0)>0),None)
                if food:
                    from . import meal_quality
                    grade = meal_quality.next_grade(self.state, town.uid, food)
                    extra = meal_quality.bonus(grade) if grade is not None else 0
                    town.stocks[food]-=1;npc.hunger=max(0,npc.hunger-45-extra)
                    meal_quality.move(self.state, {food:1}, town.uid)
                    if self.economy is not None and npc.wealth>0:
                        price=min(npc.wealth,self.economy.trade_price(town.uid,food,buy=True))
                        npc.wealth-=price;town.wealth+=price
                        from worldseed.systems.household_economy import record_work_trade
                        record_work_trade(self.state,npc,minute,"meal_purchase",price,{food:1})
                        self.economy.record_transaction(
                            town.uid,"npc_purchase",npc.uid,town.uid,
                            copper_value=price,minute=minute,requested={food:1},
                        )
            elif action=='drink':
                npc_water.drink(self.professions,npc,town,task)
            elif action=='rest':npc.rest=max(0,npc.rest-55)
            elif action=='work':self._work(npc,town,minute);npc.needs['purpose']=max(0,npc.needs.get('purpose',0)-20)
            elif action=='market_shift':
                from worldseed.systems.market_work import complete_shift
                complete_shift(self.households, npc, town, task, minute)
            elif action=='hired_shift' and getattr(self.economy, "employment", None):
                self.economy.employment.complete(npc, town, task, minute)
            elif action=='guard':
                from .town_arrivals import finish_drill
                finish_drill(self,npc,minute)
                self._service_hour(npc,minute)
                npc.rest=min(100,npc.rest+5);npc.needs['safety']=max(0,npc.needs.get('safety',0)-20)
            elif action=='territory_guard' and self.territory is not None:
                strength=max(8,min(40,12+npc.hp//5+(8 if npc.occupation=='guard' else 0)))
                self.territory.record_presence(task.get('monument_uid',''),npc.faction_id,strength)
                self._service_hour(npc,minute)
                npc.rest=min(100,npc.rest+4);npc.needs['safety']=max(0,npc.needs.get('safety',0)-18)
            elif action=='heal':
                if not task.get("attended_by"):
                    medicine=next((iid for iid in ('core:herbal_tonic','core:medicinal_herb') if town.stocks.get(iid,0)>0),None)
                    if medicine:town.stocks[medicine]-=1;npc.hp=min(100,npc.hp+25)
                npc.needs['health']=max(0,100-npc.hp)
            elif action=='worship':npc.needs['faith']=max(0,npc.needs.get('faith',0)-45)
            elif action=='learn':npc.needs['learning']=max(0,npc.needs.get('learning',0)-40);npc.literacy=min(100,npc.literacy+1)
            elif action=='steal' and self.economy is not None:self.economy.npc_steal_food(npc,town,minute)
            elif action in {'household_pickup','household_dropoff'} and self.households is not None:
                transfer=self.households.pickup_delivery if action=='household_pickup' else self.households.dropoff_delivery
                if not transfer(task.get('delivery_uid',''),npc.uid,minute) and task.get('commerce_task'):
                    npc.tasks.insert(0,task)
            elif action in ("workplace_stow","workplace_unstrap","workplace_park") and self.workplace_logistics:
                from . import market_haul
                market_haul.transfer(self.workplace_logistics, npc, town, task)
            elif action=='workplace_pickup' and self.workplace_logistics is not None:self.workplace_logistics.pickup_shipment(task.get('shipment_uid',''),npc.uid,minute)
            elif action=='workplace_dropoff' and self.workplace_logistics is not None:self.workplace_logistics.dropoff_shipment(task.get('shipment_uid',''),npc.uid,minute)
            elif action in {"pump_fetch", "pump_service"}:
                from . import mine_crews
                mine_crews.perform(self, npc, town, task, minute)
            elif action=='mining_deposit' and self.mining is not None:self.mining.deposit(npc,town,task.get('trip_uid',''),task.get('container_uid',''),minute)
            elif action=='answer_door' and self.property_security is not None:self.property_security.complete_door_answer(task.get('door_uid',''),npc.uid,minute)
            elif action=='profession_withdraw' and self.professions is not None:self.professions.withdraw(npc,town,task,minute)
            elif action=='profession_deposit' and self.professions is not None:self.professions.deposit(npc,town,task,minute)
            elif action.startswith('commerce_') and self.commerce is not None:
                completed = self.commerce.execute(npc,town,task,minute)
                if not completed and action == 'commerce_buy' and self.activities is not None:
                    self.activities.cancel_actor(npc.uid, minute)
            elif action=='socialize':
                other=self._social_partner(npc,minute,1)
                if other:self._socialize(npc,other,minute)
        elif task['kind']=='social':
            npc.tasks.pop(0);other=self.state.npcs.get(task['target'])
            if other:self._socialize(npc,other,minute)
    def _assign_property(self,npc:NPCState,town)->None:
        # Exact IDs are assigned only when the authoritative physical plan is
        # active. Distant Tier-C NPCs remain aggregate instead of receiving
        # fabricated house/workplace identifiers.
        if self.settlement_population is not None:
            self.settlement_population.bind_settlement(town)
    def _service_hour(self,npc,minute):
        # A completed watch or service hour can earn a wage without minting
        # an industrial batch or holding an extra labor reservation.
        if (self.households is not None and npc.work_assignment_day==minute//1440
                and npc.occupation in {"guard","priest","scholar","merchant","healer","cook"}):
            npc.work_hours_today=min(24,npc.work_hours_today+1)

    def _work(self,npc:NPCState,town,minute:int=0)->None:
        # Production belongs to the aggregate labor reservation. The named NPC
        # is its physical representative and must not mint a second output.
        if self.economy is not None:
            if not self.economy.representative_work(npc,town,minute):
                self._service_hour(npc,minute)
    def _socialize(self,npc:NPCState,other:NPCState,minute:int)->None:
        if (npc.uid==other.uid or not other.alive or self._inside(npc) or self._inside(other)
                or npc.z!=other.z or abs(npc.x-other.x)+abs(npc.y-other.y)>1
                or (other.tasks and other.goal!="socialize") or self._protected_plan(other)):
            return
        # Two residents may both have walked over for the same conversation.
        # Use the existing bounded memory so a save/reload also preserves it.
        if any(m.get("type")=="social" and m.get("subject")==other.uid
               and minute-int(m.get("minute",0))<self.ROUTINE_MINUTES["socialize"]
               for m in npc.memories):
            return
        for actor,partner in ((npc,other),(other,npc)):
            rel=actor.relationships.setdefault(partner.uid,{"fear":0,"respect":0,"obligation":0})
            for key,delta in (("familiarity",2),("trust",1),("affection",1)):
                rel[key]=min(100,rel.get(key,0)+delta)
            actor.needs["social"]=max(0,actor.needs.get("social",0)-35)
            actor.memories.append({"minute":minute,"type":"social","subject":partner.uid,"salience":5,"valence":5})
            actor.memories=actor.memories[-40:]
        if npc.occupation == "unemployed" or other.occupation == "unemployed":
            from .workplace_hiring import interview
            interview(self, npc, other, minute)

"""Continuous sub-tile locomotion for outdoor graphical play.

Terrain, structures, interactions, path choice and persistence remain tile
based. Natural tree trunks additionally have simulation-owned circular solids
so an actor can traverse the open ground around a trunk inside the same tile.
"""

from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.systems.npc_portals import door_key
from worldseed.systems.state import pos_key
from worldseed.systems.foot_collision import sweep
from worldseed.systems.resources import ACTOR_FOOT_RADIUS, RESOURCE_FOOT_X, RESOURCE_FOOT_Y

WALK_SPEED = 1.8
SPRINT_SPEED = 3.6
MAX_FRAME_DT = 0.10
ARRIVAL_EPSILON = 0.06


def _clamp_fraction(value: float) -> float:
    return max(0.0, min(0.999, float(value)))


def _legacy_tree_steering(sim,npc,fx:float,fy:float,tx:float,ty:float)->tuple[float,float]:
    """Exit an old same-cell tree position without inventing a second route.

    Legacy NPC paths could place their centers on a tree tile. A southbound
    cached waypoint then points through the trunk below that center. Steer to
    a deterministic side inside the current cell until the original waypoint
    has a clear swept line. No steering state/history or new A* search is kept;
    normal tile crossing, locks and shared circle sweeps still decide motion.
    """
    resources=getattr(sim,"resources",None)
    radius_query=getattr(resources,"trunk_radius",None)
    if not callable(radius_query):return tx,ty
    if ty <= 0:
        return tx,ty
    # A southbound step can end just over the tile seam. Keep steering
    # around the same trunk until the sweep to the destination is clear.
    if fy + ty > RESOURCE_FOOT_Y:
        root_y = npc.y
    elif fy < .5 and abs(fy + ty - .5) < 1e-6:
        root_y = npc.y - 1
    else:
        return tx,ty
    radius=radius_query(WorldPos(npc.x,root_y,npc.z))
    if radius is None or npc.y-root_y+fy >= RESOURCE_FOOT_Y+radius+ACTOR_FOOT_RADIUS:
        return tx,ty
    wx=npc.x+fx;wy=npc.y+fy
    if resources.motion_fraction(wx,wy,wx+tx,wy+ty,npc.z)>=1.0:
        return tx,ty
    # Maintain clearance on both sides, including an adjacent solid prop.
    clearance=min(radius+ACTOR_FOOT_RADIUS+.08, .5-ACTOR_FOOT_RADIUS-.01)
    side=RESOURCE_FOOT_X+(clearance if fx>=RESOURCE_FOOT_X else -clearance)
    # Waypoint arrival tolerance exceeds the margin beside a broad trunk.
    if abs(side-fx) > .001:
        return side-fx,0.0
    return side-fx,root_y-npc.y+RESOURCE_FOOT_Y+clearance-fy


def update_player_free(sim, dt: float, dx: float, dy: float, sprint: bool) -> bool:
    """Integrate player motion without replacing authoritative tile crossing rules."""
    dt = max(0.0, min(MAX_FRAME_DT, float(dt)))
    if dt <= 0.0:
        return False
    state = sim.state
    fx = float(getattr(state, "player_fx", 0.5))
    fy = float(getattr(state, "player_fy", 0.5))
    old_fx, old_fy = fx, fy
    if dx == 0.0 and dy == 0.0:
        setattr(sim, "_free_move_blocked", None)
        return False
    mag = (dx * dx + dy * dy) ** 0.5
    if mag <= 0.0:
        return False
    dx /= mag
    dy /= mag
    speed = SPRINT_SPEED if sprint else WALK_SPEED
    if getattr(state, "player_hunting_stance", "") == "stalk":
        speed = WALK_SPEED * .66
    if getattr(state, "player_wounds", ()):
        from worldseed.systems.trauma import blackout, impairment
        if blackout(state.player_wounds, sim.clock.minute):
            return False
        speed *= (100 - impairment(state.player_wounds, "legs")) / 100
    state.player_facing_dx = 0 if abs(dx) <= 1e-6 else (1 if dx > 0.0 else -1)
    state.player_facing_dy = 0 if abs(dy) <= 1e-6 else (1 if dy > 0.0 else -1)
    tile = sim.player_pos
    start = tile
    from .snowpack import effort
    snow = effort(sim,tile)
    speed *= (100 - snow) / 100
    from .pack_load import current
    if load := current(sim):
        speed *= load.pace
    if getattr(state,"cargo",None) or getattr(state,"carts",None) or getattr(state,"carried_carcass",None):
        from .hauling import speed as hauling_speed
        speed *= hauling_speed(state, sim.registry)
    if getattr(state,"player_talent_tree",{}).get("athletics"):
        from .body_perks import stride
        speed *= stride(state,tile,snow,sprint,dx,dy)
    if not tile.z and getattr(getattr(sim, "world", None), "settlement_plan_version", 0) >= 14:
        sim.interiors.approach_door(tile, fx, fy, dx, dy)
    # Separate axes allow an input with a tangential component to slide around
    # a round base. Every accepted segment is swept before its tile crossing.
    move_x=dx*speed*dt;move_y=dy*speed*dt
    contact = getattr(sim, "_on_foot_contact", None)
    fx += move_x*sweep(sim,tile.x+fx,tile.y+fy,move_x,0.0,tile.z,on_contact=contact)
    tile_changed = False
    # Latch each axis separately. A held diagonal against two edges must
    # not alternate failed commands every frame. Retry on a new game tick.
    minute = getattr(getattr(sim, "clock", None), "minute", 0)
    blocked = {(p,x,y,t) for p,x,y,t in getattr(sim, "_free_move_blocked", None) or ()
               if p == tile and t == minute and (x*dx > 0 or y*dy > 0)}
    step_x = 1 if fx >= 1.0 else (-1 if fx < 0.0 else 0)
    if step_x:
        token = tile, step_x, 0, minute
        moved = False if token in blocked else bool(sim.try_free_movement_step(
            step_x,0,fx=fx-step_x,fy=fy))
        if moved:
            if getattr(sim, "interiors", None) and sim.interiors.player_presence():
                return True
            fx -= step_x
            tile = sim.player_pos
            tile_changed = True
            blocked.clear()
        else:
            fx = 0.999 if step_x > 0 else 0.0
            blocked.add(token)
    state.player_fx=_clamp_fraction(fx)
    state.player_fy=_clamp_fraction(fy)
    fy += move_y*sweep(sim,tile.x+fx,tile.y+fy,0.0,move_y,tile.z,on_contact=contact)
    step_y = 1 if fy >= 1.0 else (-1 if fy < 0.0 else 0)
    if step_y:
        token = tile, 0, step_y, minute
        moved = False if token in blocked else bool(sim.try_free_movement_step(
            0,step_y,fx=fx,fy=fy-step_y))
        if moved:
            if getattr(sim, "interiors", None) and sim.interiors.player_presence():
                return True
            fy -= step_y
            tile_changed = True
            blocked.clear()
        else:
            fy = 0.999 if step_y > 0 else 0.0
            blocked.add(token)
    sim._free_move_blocked = blocked
    state.player_fx = _clamp_fraction(fx)
    state.player_fy = _clamp_fraction(fy)
    # Crossing either axis goes through an ordinary single-cell command,
    # which can otherwise leave diagonally moving characters facing sideways.
    actual_x = sim.player_pos.x-start.x + state.player_fx-old_fx
    actual_y = sim.player_pos.y-start.y + state.player_fy-old_fy
    if abs(actual_x)>.001 or abs(actual_y)>.001:
        state.player_facing_dx = (actual_x>.001)-(actual_x<-.001)
        state.player_facing_dy = (actual_y>.001)-(actual_y<-.001)
    return bool(tile_changed or abs(state.player_fx-old_fx)>0.001 or abs(state.player_fy-old_fy)>0.001)


def _advance_npc_one_step(sim, npc, dt: float, speed: float, *, minute=None) -> bool:
    """Move one outdoor NPC toward the next simulation-selected local waypoint."""
    if minute is None:
        minute = sim.clock.minute
    if getattr(npc, "wounds", ()):
        from worldseed.systems.trauma import blackout, impairment
        if blackout(npc.wounds, minute):
            return False
        speed *= (100 - impairment(npc.wounds, "legs")) / 100
    tasks = npc.tasks
    if not tasks or tasks[0].get("kind") != "move":
        return False
    task = tasks[0]
    if task.get("cart_uid"):
        from .dock_haul import travel_speed
        pace = travel_speed(sim.state, task)
        if not pace:
            return False
        speed *= pace / 100
    elif task.get("haul_speed") is not None:
        speed *= task["haul_speed"] / 100
    # In an overland command pursuers use legal tactical steps. A cached
    # patrol path must not move them again between the same two ticks.
    if task.get("frontier_patrol") and getattr(sim,"_hex_travelling",False):
        return False
    path = task.get("_local_path")
    if not path:
        return False
    fx = float(getattr(npc, "fx", 0.5))
    fy = float(getattr(npc, "fy", 0.5))
    old_fx, old_fy = fx, fy
    nx, ny = int(path[0][0]), int(path[0][1])
    if abs(nx-npc.x) + abs(ny-npc.y) > 1:
        task.pop("_local_path", None)
        task.pop("_local_path_goal", None)
        return False
    tx = (nx-npc.x) + (0.5-fx)
    ty = (ny-npc.y) + (0.5-fy)
    dist = (tx*tx + ty*ty) ** 0.5
    if dist <= ARRIVAL_EPSILON:
        old_x, old_y = npc.x, npc.y
        npc.x, npc.y = nx, ny
        npc.fx, npc.fy = 0.5, 0.5
        path.pop(0)
        task["_local_path"] = path
        if (old_x,old_y)!=(nx,ny):
            if task.get("cart_uid"):
                from .dock_haul import follow
                follow(sim.state, npc, task, old_x, old_y)
            sim.npcs._face_step(npc, old_x, old_y)
        sim.npcs._index_npc(npc)
        if not path:
            goal=(int(task.get("x",npc.x)),int(task.get("y",npc.y)))
            portal=door_key(task)
            if (npc.x,npc.y)==goal and not portal:
                npc.tasks.pop(0)
            else:
                task.pop("_local_path",None);task.pop("_local_path_goal",None)
        return True
    tx,ty=_legacy_tree_steering(sim,npc,fx,fy,tx,ty)
    dist=(tx*tx+ty*ty)**.5
    step=min(float(speed)*dt,dist)
    move_x=(tx/dist)*step;move_y=(ty/dist)*step
    safe=sweep(sim,npc.x+fx,npc.y+fy,move_x,move_y,npc.z,player=False)
    fx += move_x*safe
    fy += move_y*safe
    if safe<1.0:
        task.pop("_local_path",None);task.pop("_local_path_goal",None)
    tile=WorldPos(npc.x,npc.y,npc.z)
    step_x=1 if fx>=1.0 else (-1 if fx<0.0 else 0)
    step_y=1 if fy>=1.0 else (-1 if fy<0.0 else 0)
    crossed=False
    if step_x or step_y:
        candidate=tile.moved(step_x,step_y)
        if sim.npcs.movement_passable(npc,candidate,minute):
            old_x,old_y=npc.x,npc.y
            fx -= step_x;fy -= step_y
            npc.x,npc.y=candidate.x,candidate.y
            if task.get("cart_uid"):
                from .dock_haul import follow
                follow(sim.state, npc, task, old_x, old_y)
            sim.npcs._face_step(npc,old_x,old_y)
            sim.npcs._index_npc(npc)
            crossed=True
        else:
            if step_x:fx=0.999 if step_x>0 else 0.0
            if step_y:fy=0.999 if step_y>0 else 0.0
            task.pop("_local_path",None);task.pop("_local_path_goal",None)
    npc.fx=_clamp_fraction(fx);npc.fy=_clamp_fraction(fy)
    actual_x = npc.x-tile.x + npc.fx-old_fx
    actual_y = npc.y-tile.y + npc.fy-old_fy
    if abs(actual_x)>.001 or abs(actual_y)>.001:
        npc.facing_dx = (actual_x>.001)-(actual_x<-.001)
        npc.facing_dy = (actual_y>.001)-(actual_y<-.001)
    return bool(crossed or abs(npc.fx-old_fx)>0.001 or abs(npc.fy-old_fy)>0.001)


def advance_timed_walks(sim, minute):
    """Replace the suspended outdoor frame pump for one simulation tick.

    Traverse only paths selected by the AI, with the same sweeps, arrival and
    door checks as normal walking. Never pump player input or run extra AI.
    """
    from math import ceil
    from worldseed.config import REALTIME_SECONDS_PER_GAME_MINUTE, SIMULATION_TICK_MINUTES
    if sim.interiors.player_presence() is not None:
        # Indoor play already runs both populations on the fixed tick.
        return
    walkers = sim.npcs.continuous_movement_npcs(sim.player_pos)
    seconds = REALTIME_SECONDS_PER_GAME_MINUTE * SIMULATION_TICK_MINUTES
    steps = max(1, ceil(seconds / MAX_FRAME_DT))
    for _ in range(steps):
        if not walkers:
            break
        walkers = tuple(npc for npc in walkers
                        if _advance_npc_one_step(sim, npc, seconds / steps, WALK_SPEED, minute=minute))


def update_npcs_free(sim, dt: float, *, redraw_cells: set[str] | None = None) -> bool:
    """Advance every local walker. Optionally report only visible changes."""
    dt=max(0.0,min(MAX_FRAME_DT,float(dt)))
    if dt<=0.0 or not getattr(sim.npcs,"continuous_motion_enabled",False):
        return False
    interiors=getattr(sim.state,"interior_actors",{})
    changed=False
    moved_light=False
    local_query=getattr(sim.npcs,"continuous_movement_npcs",None)
    # Production always uses the simulation-owned locator. The small controller
    # compatibility path keeps standalone locomotion callers without a player
    # or an NPCSystem working; it is not used by the game runtime.
    candidates=(local_query(sim.player_pos) if callable(local_query)
                else tuple(sim.state.npcs.values()))
    for npc in candidates:
        if not npc.alive or npc.uid in interiors:
            continue
        old = npc.x, npc.y, npc.z
        hauling = bool(npc.tasks and npc.tasks[0].get("cart_uid"))
        moved = _advance_npc_one_step(sim, npc, dt, WALK_SPEED)
        if not moved:
            continue
        if not moved_light and redraw_cells is not None and old != (npc.x, npc.y, npc.z):
            from .watch_duty import carries_torch
            moved_light = (carries_torch(npc, sim.clock.minute) and
                           (pos_key(*old) in redraw_cells or pos_key(npc.x,npc.y,npc.z) in redraw_cells))
        if changed:
            continue
        # Clear a walker leaving sight as well as admitting one entering it.
        # A trailing cart can still be visible when its hauler is hidden.
        if (redraw_cells is None or hauling or pos_key(*old) in redraw_cells
                or pos_key(npc.x, npc.y, npc.z) in redraw_cells):
            changed = True
    if moved_light:
        # Refresh once after all tile crossings, never for a bobbing wick or
        # a fractional step. This also retires a departing patrol's pool.
        sim._discover(sim.player_pos)
    return changed

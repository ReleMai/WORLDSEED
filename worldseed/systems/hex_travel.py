"""Commit a single map leg as bounded physical steps, never as a position warp."""
from __future__ import annotations
from dataclasses import dataclass

from worldseed.entities.components import Vitals
from worldseed.sim.commands import MoveCommand
from worldseed.world.hex_grid import Hex, containing
from . import hex_encounters, hex_path, trauma, walking
from .food import CRITICAL_RESERVE_MAX
from .state import pos_key
from .swimming import exposure

# Additional exertion is charged in started groups of actual successful steps.
# Time also runs the normal reserve, weather, wound and NPC simulation.
TILES_PER_MINUTE = 4
TILES_PER_FOOD = 16
TILES_PER_WATER = 8


@dataclass(frozen=True,slots=True)
class Leg:
    message: str
    stop: str
    steps: int = 0
    minutes: int = 0
    food: int = 0
    water: int = 0

    @property
    def local(self):
        return self.stop in ("gate","wall","danger","supplies","injury")


def _interruption(sim,vitals):
    if vitals.hp<=0 or trauma.blackout(sim.state.player_wounds,sim.clock.minute):
        return "injury","Travel interrupted by injury."
    if 100-max(vitals.hunger,vitals.thirst)<=CRITICAL_RESERVE_MAX:
        return "supplies","Food or water is critical. Replenish your reserves to travel."
    return None


def unavailable(sim):
    """A read-only preflight for the map. No setting or check advances time."""
    if sim.player_pos.z or sim.interiors.player_presence():
        return "Travel starts outdoors on the surface."
    if exposure(sim,sim.player_pos,prepared_only=True).mode=="swimming":
        return "Reach dry ground before travelling."
    if hex_path.gate_stop(sim,sim.player_pos):
        return "Pass the gate on foot."
    reason = _interruption(sim,sim.entities.get(sim.player_id,Vitals))
    return reason[1] if reason else ""


def run(sim,command,result):
    if (type(command.actor) is not int or command.actor!=sim.player_id
            or type(command.q) is not int or type(command.r) is not int):
        return Leg("Choose a neighboring hex.","invalid")
    target = Hex(command.q,command.r)
    if target.distance(containing(sim.player_pos))!=1:
        return Leg("Travel one neighboring hex at a time.","invalid")
    if sim.player_pos.z or sim.interiors.player_presence():
        return Leg("Travel starts outdoors on the surface.","invalid")
    if hex_path.gate_stop(sim,sim.player_pos):
        return Leg("Pass the gate on foot.","gate")
    if exposure(sim,sim.player_pos,prepared_only=True).mode=="swimming":
        return Leg("Reach dry ground before travelling.","invalid")
    previous = getattr(sim,"_hex_travelling",False)
    sim._hex_travelling = True
    try:
        return _traverse(sim,target,result)
    finally:
        sim._hex_travelling = previous


def _traverse(sim,target,result):
    vitals = sim.entities.get(sim.player_id,Vitals)
    start,food,water = sim.clock.minute,vitals.hunger,vitals.thirst
    steps = 0
    def finish(stop,message):
        minutes = sim.clock.minute-start
        eaten,drunk = max(0,vitals.hunger-food),max(0,vitals.thirst-water)
        if steps:
            message += f" · {minutes} min · Food −{eaten} · Water −{drunk}"
        return Leg(message,stop,steps,minutes,eaten,drunk)

    danger = "A hostile has closed the distance. Fight or withdraw."
    if halt:=_interruption(sim,vitals):
        return finish(*halt)
    if hex_encounters.intercepted(sim):
        return finish("danger",danger)

    visited = set()
    path = []
    approach = None
    while True:
        p = sim.player_pos
        fresh = not path
        if fresh and approach is None:
            plan,approach = hex_path.route(sim,target,avoid=visited)
            path = plan[1:]
        if approach and hex_path.distance(p,approach)<=1:
            kind,uid = hex_path.role(sim,approach)
            if kind=="town_gate" and not hex_path.owns_settlement(sim.state,uid):
                return finish("gate","At the settlement gate. Continue on foot.")
            if kind=="town_wall":
                return finish("wall","The wall bars the way. Find a gate.")
            if not path and p==approach:
                approach = None
                continue
        if steps>=hex_path.MAX_STEPS:
            return finish("blocked","The detour is too long. Choose a new heading.")
        if not path:
            if containing(p)==target:
                return finish("arrived",f"Overland · {steps} tiles · Stopped short of a blocked center.")
            return finish("blocked","No clear route. Try another heading or continue on foot.")
        step = path.pop(0)
        if (hex_path.distance(p,step)!=1 or step in visited
                or pos_key(step.x,step.y,0) not in sim.visible_tiles_set):
            return finish("blocked","You lose sight of the way. Try another heading.")
        if hex_path.gate_stop(sim,step):
            return finish("gate","At the settlement gate. Continue on foot.")
        occupied,_ = walking.traffic(sim.state,sim.npcs,p,1)
        if not hex_path.entry_cost(sim,step,occupied,False):
            # A previously unseen blocker or moving actor. One live replan
            # suffices because the command cannot advance time in this branch.
            if fresh:
                return finish("blocked","The route is blocked. Try another heading.")
            path.clear()
            approach = None
            continue
        if sim.dungeons.is_locked(step):
            return finish("blocked","The road is locked. Continue on foot.")
        sim._move(MoveCommand(sim.player_id,step.x-p.x,step.y-p.y),result)
        if sim.player_pos!=step:
            return finish("blocked","Travel interrupted. Continue on foot.")
        visited.add(p)
        sim.turn+=1
        if steps%TILES_PER_FOOD==0:
            vitals.hunger = min(100,vitals.hunger+1)
        if steps%TILES_PER_WATER==0:
            vitals.thirst = min(100,vitals.thirst+1)
        if steps%TILES_PER_MINUTE==0:
            sim._advance_time(1,timed=sim.npcs.continuous_motion_enabled)
        steps+=1
        sim._post_action(allow_hostile_attacks=False)
        if sim.player_pos!=step or sim.entities.get(sim.player_id,Vitals) is not vitals:
            return finish("injury","Your journey ended.")
        if halt:=_interruption(sim,vitals):
            return finish(*halt)
        if hex_encounters.intercepted(sim,advance=True):
            return finish("danger",danger)
        if not path and containing(step)==target and not approach:
            return finish("arrived",f"Overland · {steps} tiles")

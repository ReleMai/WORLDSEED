from __future__ import annotations

from math import hypot

from worldseed.core.coords import WorldPos
from worldseed.entities.components import Vitals
from worldseed.systems import arrows, combat_perks, fighting
from worldseed.systems.state import pos_key


def visible_animals(sim, center, reach=0):
    """Return one living, currently admitted exterior target per local cell."""
    visible = getattr(sim,'visible_tiles_set',None)
    if not visible or 'player' in sim.state.interior_actors or center.z!=sim.player_pos.z:
        return {}
    rows = sim.state.creatures.near_rect(center.x-reach,center.y-reach,
                                         center.x+reach,center.y+reach,center.z)
    animals = {}
    for animal in rows:
        if animal.hp<=0 or pos_key(animal.x,animal.y,animal.z) not in visible:
            continue
        pos = WorldPos(animal.x,animal.y,animal.z)
        if abs(pos.x-center.x)+abs(pos.y-center.y)>reach:
            continue
        roof = sim.building.roof_at(pos)
        physical = sim.settlement_physicalization
        if (roof and roof.condition>0) or physical.shell_at(pos) is not None:
            continue
        cell = physical.cell_at(pos)
        if cell and (cell.room_id or cell.roof_piece_id):
            continue
        # Cell-targeted melee and shield commands take the lowest-HP
        # occupant, retaining insertion order for a tie.
        if (pos not in animals or animal.hp < animals[pos].hp) and sim.world.prepared_tile_at(pos) is not None:
            animals[pos]=animal
    return animals


def target_still_visible(sim, origin, cursor, selected):
    """Recheck after input, which can advance time, move actors or close sight."""
    current = visible_animals(sim,cursor).get(cursor)
    return (sim.player_pos==origin and current is not None and selected is not None
            and current.uid==selected.uid)


def difficulty_label(chance: int) -> str:
    chance=max(0,min(100,int(chance)))
    if chance>=80:return "easy"
    if chance>=65:return "favorable"
    if chance>=50:return "fair"
    if chance>=35:return "hard"
    return "very hard"


def _direction(origin: WorldPos, cursor: WorldPos) -> tuple[float,float]:
    dx=cursor.x-origin.x;dy=cursor.y-origin.y
    length=hypot(dx,dy)
    if length<=0.001:return (1.0,0.0)
    return (dx/length,dy/length)


def _inside_directional_sector(dx:int,dy:int,fx:float,fy:float) -> bool:
    # Broad hunting cone: the cursor rotates the sector while the weapon range
    # remains the hard physical boundary. The widening edge remains readable on
    # a square tile grid without pretending every cell is equally easy.
    dot=dx*fx+dy*fy
    if dot<=0:return False
    lateral=abs(dx*fy-dy*fx)
    return lateral<=0.75+dot*0.58


def ranged_overlay(sim, weapon, cursor:WorldPos, zone:str="center") -> dict:
    weapon=arrows.loaded(sim.state, weapon)
    origin=sim.player_pos
    fx,fy=_direction(origin,cursor)
    perception=sim.player_attribute("perception")
    hunting=sim.player_skill("hunting")+fighting.training_bonus(sim,weapon,True,"Normal")
    vitals=sim.entities.get(sim.player_id,Vitals)
    cells=[]
    creatures=visible_animals(sim,origin,weapon.range)
    visible=getattr(sim,'visible_tiles_set',sim.discovered_tiles_set)
    for dy in range(-weapon.range,weapon.range+1):
        for dx in range(-weapon.range,weapon.range+1):
            distance=abs(dx)+abs(dy)
            if distance<1 or distance>weapon.range or not _inside_directional_sector(dx,dy,fx,fy):continue
            pos=origin.moved(dx,dy)
            if pos_key(pos.x,pos.y,pos.z) not in visible:continue
            target=creatures.get(pos)
            behavior=target.behavior if target else "calm"
            aim_quality=sim.state.player_aim_quality if target and sim.state.player_aim_target==target.uid and sim.state.player_aim_zone==zone else 0
            flight=sim.projectiles.preview(origin,pos)
            blocked=flight.blocked_at is not None
            mods=combat_perks.direct(sim.state,target,weapon,"shot",distance,vitals.stamina)
            penalty=combat_perks.cover_penalty(mods,flight.cover_penalty)
            chance=0 if blocked else max(2,sim.combat.ranged_hit_chance(
                weapon,distance,perception,hunting,zone,aim_quality,vitals.stamina,behavior,mods=mods
            )-penalty)
            cells.append({
                "x":pos.x,"y":pos.y,"z":pos.z,"chance":chance,
                "difficulty":"blocked" if blocked else difficulty_label(chance),
                "blocked":blocked,"cover_penalty":penalty,
                "cover_notes":list(flight.cover_notes),
            })
    selected=next((c for c in cells if (c["x"],c["y"],c["z"])==(cursor.x,cursor.y,cursor.z)),None)
    return {
        "mode":"ranged","weapon_id":weapon.id,"weapon_name":weapon.name,
        "origin":(origin.x,origin.y,origin.z),"cursor":(cursor.x,cursor.y,cursor.z),
        "max_range":weapon.range,"zone":zone,"cells":cells,
        "cursor_difficulty":selected["difficulty"] if selected else "outside sector",
    }


def melee_overlay(sim, weapon, cursor:WorldPos, attack_mode:str="standard") -> dict:
    origin=sim.player_pos
    reach=max(1,weapon.reach if weapon else 1)
    agility=sim.player_attribute("agility")
    melee=sim.player_skill("melee")
    vitals=sim.entities.get(sim.player_id,Vitals)
    cells=[]
    creatures=visible_animals(sim,origin,reach)
    visible=getattr(sim,'visible_tiles_set',sim.discovered_tiles_set)
    for dy in range(-reach,reach+1):
        for dx in range(-reach,reach+1):
            distance=abs(dx)+abs(dy)
            if distance<1 or distance>reach:continue
            pos=origin.moved(dx,dy)
            if pos_key(pos.x,pos.y,pos.z) not in visible:continue
            target=creatures.get(pos)
            behavior=target.behavior if target else "calm"
            blocked=distance>1 and not sim._visible_from(origin,pos)
            mods=combat_perks.direct(sim.state,target,weapon,attack_mode,distance,vitals.stamina)
            chance=0 if blocked else sim.combat.melee_hit_chance(weapon,distance,agility,melee,vitals.stamina,behavior,attack_mode,mods=mods)
            cells.append({
                "x":pos.x,"y":pos.y,"z":pos.z,"chance":chance,
                "cost":sim.combat.melee_stamina_cost(weapon,attack_mode,mods=mods),
                "difficulty":"blocked" if blocked else difficulty_label(chance),"blocked":blocked,
            })
    selected=next((c for c in cells if (c["x"],c["y"],c["z"])==(cursor.x,cursor.y,cursor.z)),None)
    return {
        "mode":"melee","weapon_id":weapon.id if weapon else "unarmed",
        "weapon_name":weapon.name if weapon else "Unarmed",
        "origin":(origin.x,origin.y,origin.z),"cursor":(cursor.x,cursor.y,cursor.z),
        "max_range":reach,"attack_mode":attack_mode,"cells":cells,
        "cursor_cost":selected["cost"] if selected else sim.combat.melee_stamina_cost(weapon,attack_mode),
        "cursor_difficulty":selected["difficulty"] if selected else "out of reach",
    }

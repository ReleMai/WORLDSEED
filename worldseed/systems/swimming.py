"""Bounded player swimming rules; terrain and bridges remain world authorities."""
from __future__ import annotations
from dataclasses import dataclass
from worldseed.systems.walking import crossing_mode

@dataclass(frozen=True)
class WaterExposure:
    mode: str = 'dry'
    depth: str = ''
    salinity: str = ''

def exposure(sim, pos, *, prepared_only=False):
    """Rendering may observe a resident cell but must never prepare a chunk."""
    physical=getattr(sim,"settlement_physicalization",None)
    mode = crossing_mode(physical, getattr(sim, "route_planner", None), pos,
                         getattr(getattr(sim, "clock", None), "minute", 0))
    if mode == "bridge":
        return WaterExposure()
    if mode == "ford":
        return WaterExposure("wading", "ford", "fresh")
    structure=sim.building.structure_at(pos)
    if structure:
        definition=sim.registry.structures[structure.structure_id]
        if definition.passable and 'bridge' in definition.tags:return WaterExposure()
    tile = sim.world.prepared_tile_at(pos) if prepared_only else sim.world.tile_at(pos)
    if tile is None:
        return WaterExposure()
    terrain=tile.terrain
    tags=set(terrain.tags)
    fluid=sim.environment.fluid_at(pos)
    if fluid and fluid.fluid=='water' and fluid.amount>=120:
        return WaterExposure('swimming' if fluid.amount>=220 else 'wading','floodwater','fresh')
    if 'water' not in tags:return WaterExposure()
    salt='salt' if 'saltwater' in tags else 'brackish' if 'brackish' in tags else 'fresh' if 'water_source' in tags else 'unknown'
    return WaterExposure('wading' if 'shallow' in tags else 'swimming',
                         'shallows' if 'shallow' in tags else 'swimming depth',salt)

def stroke_cost(sim, pos, dx, dy, water=None):
    skill=max(0,min(10,sim.player_skill('swimming')))
    endurance=max(1,min(20,sim.player_attribute('endurance')))
    from worldseed.entities.components import Inventory
    inv=sim.entities.get(sim.player_id,Inventory)
    mass=sum(sim.registry.items[i].mass_g*n for i,n in inv.items.items() if i in sim.registry.items)
    from .talents import power
    state=getattr(sim,"state",None)
    flow="still"
    load=max(0,mass-1000*power(state,"swimming","mass"))
    cost=10 + min(12,load//5000) - skill//2 - endurance//3
    current=sim.world.current_at(pos,prepared_only=True)
    if current and current.flowing:
        alignment=dx*current.dx+dy*current.dy
        flow="up" if alignment<0 else "down" if alignment>0 else "across"
        cost+=current.speed//22 if alignment<0 else -(current.speed//40) if alignment>0 else current.speed//45
    terrain=sim.world.tile_at(pos).terrain
    if 'rapids' in terrain.tags: cost+=4
    if getattr(state,"player_talent_tree",{}).get("swimming"):
        from .body_perks import stroke_savings
        saved=stroke_savings(state,terrain,mass,flow,dx,dy,water or exposure(sim,pos))
        if saved: return max(2,max(3,cost)*(100-saved)//100)
    return max(3,cost)

def practice(sim):
    from . import progression
    progression.award(sim, 1, 'swimming')
    level = sim.state.player_skills.get('swimming', 0)
    if level>=10:return
    sim.state.player_swimming_xp += 1
    threshold=20+level*10
    if sim.state.player_swimming_xp>=threshold:
        sim.state.player_swimming_xp-=threshold
        sim.state.player_skills['swimming']=level+1
        sim._message(f'Swimming improves to {level+1}. Your strokes become more efficient.')

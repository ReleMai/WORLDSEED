"""A ceremony uses only the player's own room or the local outdoor plan."""
from worldseed.entities.components import Vitals
from .state import pos_key


def minutes(sim,duration):
    from worldseed.config import MINUTES_PER_ACTION
    from .skills import bonus
    return max(MINUTES_PER_ACTION,duration*(100-2*bonus(sim,"arcana"))//100)


def terms(sim,ritual):
    duration,required = sim.magic.ritual_terms(ritual)
    return minutes(sim,duration),required


def context(sim,pos):
    plan = sim.interiors.current_plan()
    if plan:
        from .interiors import segment_clear
        player = sim.interiors.player_presence()
        people = (sim.state.npcs[uid] for uid,actor in sim.interiors.actors_in_space(plan.uid)
                  if uid in sim.state.npcs and abs(actor.x-player.x)+abs(actor.y-player.y)<=6000
                  and segment_clear(plan,(player.x,player.y),(actor.x,actor.y),radius=1))
        near = plan.function=="shrine"
    else:
        people = (npc for npc in sim.npcs.nearby_npcs(pos,6)
                  if npc.z==pos.z and abs(npc.x-pos.x)+abs(npc.y-pos.y)<=6
                  and npc.uid not in sim.state.interior_actors)
        near = any(_shrine(sim,pos.moved(dx,dy)) for dx in range(-2,3)
                   for dy in range(-2,3) if abs(dx)+abs(dy)<=2)
    return near,1+sum(npc.alive and npc.occupation=="priest" and npc.hp>0
                      and sim.state.combat_recovery.get(npc.uid,0)<=sim.clock.minute for npc in people)


def _shrine(sim,p):
    shell = sim.settlement_physicalization.shell_at(p)
    if shell and shell.function=="shrine":
        return True
    cell = sim.settlement_physicalization.cell_at(p)
    if cell and "core:wayside_shrine_piece" in (cell.fixture_piece_id,cell.structure_piece_id):
        return True
    fixture = sim.building.structure_at(p)
    definition = fixture and sim.registry.structures.get(fixture.structure_id)
    return bool(definition and "shrine" in definition.tags)


def apply(sim,effects,pos):
    kind = effects["ritual_effect"]
    strength = max(1,effects["potency"])
    if kind in ("truth_rite","revelation","ancestor_rite"):
        sim._magic_reveal(effects)
    elif kind in ("fertility_blessing","rain_call","wild_blessing"):
        # A local blessing affects existing plots without changing weather authority.
        for x in range(pos.x-6,pos.x+7):
            for y in range(pos.y-6,pos.y+7):
                plot = sim.state.crops.get(pos_key(x,y,pos.z))
                if plot:
                    if kind=="rain_call":
                        plot.moisture = min(100,plot.moisture+4*strength)
                    else:
                        plot.health = min(100,plot.health+3*strength)
    elif kind in ("forge_blessing","battle_ward","hearth_ward"):
        vitals = sim.entities.get(sim.player_id,Vitals)
        vitals.stamina = min(100,vitals.stamina+2*strength)
        vitals.pain = max(0,vitals.pain-strength)

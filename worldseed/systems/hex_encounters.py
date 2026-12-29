"""Read-only current map contacts, and contact resolution during a travel leg."""
from __future__ import annotations
from dataclasses import dataclass

from . import assault_response, encounter, party
from .caravan_trade import CaravanView, visible_caravans
from .hex_path import distance

SIGHT = 16  # Upper bound on current surface vision, not an extra discovery radius.
BUFFER = 5


@dataclass(frozen=True,slots=True)
class Contact:
    kind: str
    uid: str
    x: int
    y: int
    label: str
    hostile: bool = False
    species: str = ""
    caravan: CaravanView | None = None


def _frontier(sim):
    for npc in sim.npcs.nearby_npcs(sim.player_pos,SIGHT):
        if npc.uid.startswith(("bandit:","office:")) and encounter.visible(sim,npc):
            from .outlaws import hostile
            yield npc,hostile(sim,npc)


def contacts(sim):
    """Never infer a present actor from the atlas's remembered observations."""
    p = sim.player_pos
    if p.z or sim.interiors.player_presence():
        return ()
    rows = []
    for c in sim.state.creatures.near_rect(p.x-SIGHT,p.y-SIGHT,p.x+SIGHT,p.y+SIGHT,0):
        if encounter.visible(sim,c):
            rows.append(Contact("creature",c.uid,c.x,c.y,encounter.label(sim,c),
                                encounter.hostile(sim,c),c.species_id))
    for train in visible_caravans(sim):
        rows.append(Contact("caravan",train.uid,train.x,train.y,"Caravan",caravan=train))
    named = {n.uid:hostile for n,hostile in _frontier(sim) if hostile or n.uid.startswith("bandit:")}
    named.update((uid,True) for uid in assault_response.opponents(sim.state))
    for uid,hostile in named.items():
        npc = sim.state.npcs.get(uid)
        if npc and encounter.visible(sim,npc):
            label = "Bandit" if uid.startswith("bandit:") else encounter.label(sim,npc)
            rows.append(Contact("npc",uid,npc.x,npc.y,label,hostile))
    return tuple(sorted(rows,key=lambda row:(distance(row,p),row.kind,row.uid)))


def current(sim,contact):
    """A stale pointer target cannot open an unseen or replaced actor."""
    return next((row for row in contacts(sim) if row==contact),None)


def intercepted(sim,*,advance=False):
    """A turn in sight lets a genuine pursuer close without a free attack."""
    if (foe:=encounter.named_foe(sim)) and encounter.visible(sim,foe):
        return True
    p = sim.player_pos
    for uid in sim._combat_actor_ids:
        c = sim.state.creatures.get(uid)
        if c and distance(c,p)<=BUFFER and encounter.hostile(sim,c) and encounter.visible(sim,c):
            return True
    bandits = sorted((n for n,hostile in _frontier(sim) if hostile),key=lambda n:(distance(n,p),n.uid))
    if not bandits:
        return False
    witnesses = sim.stealth.witnesses(p,sim.clock.minute) if sim.state.player_stealth_mode else None
    for npc in bandits:
        if witnesses is not None and npc.uid not in witnesses:
            continue
        if advance:
            # Use the same indexed, prepared-ground movement as an armed escort.
            for _ in range(1+int(sim.turn%3==0)):
                if distance(npc,p)<=BUFFER or not party.advance(sim,npc,p):
                    break
        if distance(npc,p)<=BUFFER and encounter.visible(sim,npc):
            sim.state.tactical_foe = npc.uid
            sim.state.tactical_support.clear()
            return True
    return False

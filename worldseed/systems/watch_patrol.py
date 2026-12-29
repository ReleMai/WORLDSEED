"""Bounded to the active NPC tick. Eyes on the street, messages and last sightings."""
from worldseed.core.coords import WorldPos
from . import encounter, justice, livery, party, remains


def _route_report(sim,npc,row,minute):
    guards=(g for g in sim.npcs.nearby_npcs(WorldPos(npc.x,npc.y,npc.z),party.TRAIL_DISTANCE)
            if g.occupation in justice.WATCH and g.settlement_id==npc.settlement_id
            and party._ready(sim.state,g,minute))
    guard=min(guards,key=lambda g:(party._distance(npc,g),g.uid),default=None)
    if not guard:
        if party._distance(npc,sim.player_pos)<12:
            npc.goal="flee"
            party.advance(sim,npc,sim.player_pos,retreat=True)
        return True
    if party._distance(npc,guard)<=1:
        row["runners"].pop(npc.uid,None)
        row["alarm"]=minute+30
        if encounter.visible(sim,guard):
            sim._message("A witness reaches the watch. The guards spread the alarm.")
    else:
        party.advance(sim,npc,WorldPos(guard.x,guard.y,guard.z))
    return True


def _body(sim,npc,row,minute):
    x,y,z=npc.x,npc.y,npc.z
    for dead,grave in remains.bodies(sim,x-5,y-5,x+5,y+5,z):
        if dead.uid in row.get("bodies",{}):
            continue
        point=WorldPos(grave.x,grave.y,z)
        if sim.stealth.visible_from(WorldPos(x,y,z),point,{}):
            justice._remember(row,"bodies",dead.uid,minute)
            justice._report(sim,npc,row,minute)
            # Finding a body is not proof of who killed the person.
            if encounter.visible(sim,npc):
                sim._message("“A body! Get the watch!”")
            return


def patrol(sim,npc,minute):
    sid=npc.settlement_id
    state=sim.state
    if (not sid or sid not in state.settlements or npc.z or npc.age<16
            or npc.uid.startswith("bandit:") or getattr(sim,"_hex_travelling",False)):
        return False
    town=state.settlements[sid]
    d=state.frontier.get(sid,{})
    if npc.uid in d.get("captives",{}):
        return False
    if (not d.get("member") and not state.watch and not state.player_bounties
            and not state.graves and not state.player_crime_heat and not state.player_stolen_goods):
        return False
    row=state.watch.get(sid,{})
    if state.graves:
        _body(sim,npc,row,minute)
        if row:
            state.watch[sid]=row
    if row.get("runners",{}).get(npc.uid,0)>minute and _route_report(sim,npc,row,minute):
        return True
    if row.get("speaker")==npc.uid:
        if encounter.visible(sim,npc) and party._distance(npc,sim.player_pos)<=10:
            return True
        row["speaker"]=""
    guard=npc.occupation in justice.WATCH
    wanted=justice.debt(sim,npc) if state.player_bounties else 0
    board=getattr(sim.settlement_physicalization,"bounty_points",{}).get(sid)
    if wanted and board and party._distance(npc,board)<=3:
        justice._remember(state.watch.setdefault(sid,{}),"readers",npc.uid,minute+720)
        row=state.watch[sid]
    distance=party._distance(npc,sim.player_pos)
    guard=guard or row.get("defenders",{}).get(npc.uid,0)>minute
    chasing=guard and row.get("chase",0)>minute
    if distance<=10 and encounter.visible(sim,npc):
        wearing=justice.worn(state)
        owner=next((r for r in wearing if r["owner"]==npc.uid),None)
        if sim.state.player_stealth_mode and npc.uid not in sim.stealth.witnesses(sim.player_pos,minute):
            distance=99
        if owner and not chasing and distance<=5 and row.get("reprieve",0)<=minute:
            justice._challenge(sim,sid,npc,owner["item_id"],owner["owner"])
            return True
        suspicious=justice.notoriety(state,sid)>=20 or d.get("member")
        reader=row.get("readers",{}).get(npc.uid,0)>minute
        if not guard and reader and wanted and distance<=6 and row.get("noticed",0)<=minute:
            row.update(noticed=minute+30,search=minute+20,x=sim.player_pos.x,y=sim.player_pos.y)
            justice._report(sim,npc,row,minute)
            sim._message("“I saw your likeness by the prison! Guards!”")
            return True
        if guard and (wanted or suspicious or chasing):
            masked=livery.disguise(sim)==town.faction_id and bool(town.faction_id)
            radius=(3 if reader else 1) if masked and not chasing else (10 if reader or row.get("alarm",0)>minute else 7)
            if distance<=radius:
                if row.get("reprieve",0)>minute and not chasing:
                    return False
                row=state.watch.setdefault(sid,{})
                row.update(search=minute+15,x=sim.player_pos.x,y=sim.player_pos.y)
                if distance<=3 and not state.tactical_foe and row.get("reprieve",0)<=minute:
                    if chasing:
                        state.tactical_foe=npc.uid
                        state.tactical_support.clear()
                        sim._message("The watch catches you and draws steel.")
                    else:
                        justice._challenge(sim,sid,npc)
                    return True
                if distance>1:
                    npc.goal="pursue"
                    party.advance(sim,npc,sim.player_pos)
                return True
    if guard and row.get("search",0)>minute and "x" in row:
        npc.goal="search"
        party.advance(sim,npc,WorldPos(row["x"],row["y"],0))
        return True
    return False

def indoor(interiors,npc,actor,plan,minute):
    """Inside, use the floor plan. An eyewitness walks to the exit before reporting outside."""
    from .interiors import segment_clear
    sim=interiors.sim
    state=sim.state
    sid=npc.settlement_id
    if (not sid or sid not in state.settlements or npc.age<16 or npc.uid.startswith("bandit:")
            or actor.action=="resting" or npc.uid in state.frontier.get(sid,{}).get("captives",{})):
        return False
    row=state.watch.get(sid,{})
    start=actor.x,actor.y
    if state.graves:
        for dead,grave in remains.floor_bodies(sim,plan):
            if dead.uid in row.get("bodies",{}):
                continue
            x,y=remains.coordinates(grave)
            if ((x-actor.x)**2+(y-actor.y)**2<=5000**2
                    and segment_clear(plan,start,(x,y),radius=1)):
                row=state.watch.setdefault(sid,{})
                justice._remember(row,"bodies",dead.uid,minute)
                justice._report(sim,npc,row,minute)
                if remains.visible_floor(sim,actor):
                    sim._message("“A body! Get the watch!”")
                break
    if row.get("runners",{}).get(npc.uid,0)>minute:
        if not interiors._household_floor_step(npc,actor,plan,0):
            interiors._workplace_tick(npc,actor,plan,minute,leaving=True)
        return True
    from .bodyguard import intercept
    if intercept(interiors,npc,actor,plan,interiors.player_presence(),minute,row):
        return True
    if row.get("reprieve",0)>minute or row.get("speaker"):
        return False
    player=interiors.player_presence()
    if (not player or actor.space_id!=player.space_id
            or (actor.x-player.x)**2+(actor.y-player.y)**2>1400**2):
        return False
    claim=next((lot for lot in justice.worn(state) if lot["owner"]==npc.uid),None)
    guard=npc.occupation in justice.WATCH and (justice.debt(sim,npc) or justice.notoriety(state,sid)>=20
                                             or state.frontier.get(sid,{}).get("member"))
    if (claim or guard) and remains.indoor_reach(sim,actor):
        if state.player_stealth_mode and npc.uid not in sim.stealth.witnesses(sim.player_pos,minute):
            return False
        if claim:
            justice._challenge(sim,sid,npc,claim["item_id"],npc.uid)
        elif not (colors:=livery.disguise(sim)) or colors!=state.settlements[sid].faction_id:
            justice._challenge(sim,sid,npc)
        else:
            return False
        return True
    return False

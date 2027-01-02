"""Local identification, reports and pursuit. Debts live in player_bounties."""
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from . import assault_response, stolen_goods
from .outlaws import COIN
from .state import SecurityIncidentState

WATCH = {"guard", "warden", "general", "scout"}


def valid(raw):
    rows = raw.get("watch", {})
    if not isinstance(rows, dict):
        return False
    for sid, record in rows.items():
        if sid not in raw.get("settlements", {}) or not isinstance(record, dict):
            return False
        if any(type(record.get(k,0)) is not int or record.get(k,0)<0
               for k in ("search","reprieve","regional","chase","noticed","alarm")):
            return False
        if any(not isinstance(record.get(k,""),str) for k in ("speaker","owner","item","reason","inspection")):
            return False
        if any(type(record.get(k,0)) is not int for k in ("x","y")):
            return False
        for k in ("readers","bodies","runners","defenders"):
            group = record.get(k,{})
            if (not isinstance(group,dict) or len(group)>48 or
                    any(not isinstance(u,str) or type(t) is not int or t<0 for u,t in group.items())):
                return False
    return True


def _remember(row, key, uid, minute):
    rows=row.setdefault(key,{})
    rows[uid]=minute
    if len(rows)>48:
        del rows[min(rows,key=lambda u:(rows[u],u))]


def jurisdictions(state, sid):
    town=state.settlements.get(sid)
    if not town:
        return
    yield sid
    for other in state.player_bounties:
        row=state.watch.get(other,{})
        place=state.settlements.get(other)
        if (other!=sid and place and row.get("regional") and
                (town.region_x,town.region_y)==(place.region_x,place.region_y)):
            yield other


def debt(sim,npc):
    return sum(sim.state.player_bounties.get(t,0) for t in jurisdictions(sim.state,npc.settlement_id))


def clear(sim, sid):
    state=sim.state
    for town in tuple(jurisdictions(state,sid)):
        state.player_bounties.pop(town,None)
        # A negotiated settlement also closes outstanding assault reports.
        for case in state.security_incidents.values():
            if case.actor_uid=="player" and case.settlement_id==town and case.witnessed:
                case.resolved=True
        state.player_crime_heat.pop(town,None)
        if town in state.frontier:
            state.frontier[town].update(heat=0,parley="")
        row = state.watch.setdefault(town,{})
        row.pop("inspection",None)
        row.update(regional=0,search=0,chase=0,speaker="",reprieve=sim.clock.minute+60)
    for uid in assault_response.opponents(state):
        actor=state.npcs.get(uid)
        if actor and actor.settlement_id==sid and actor.occupation in WATCH:
            assault_response.disengage(state,uid)


def pay(sim,npc):
    cost=debt(sim,npc)
    if npc.occupation not in WATCH or not cost or not npc.alive:
        return "There is no warrant to settle here."
    if not sim.entities.get(sim.player_id,Inventory).remove(COIN,cost):
        return f"You need {cost} copper to clear this warrant."
    sim.state.settlements[npc.settlement_id].wealth+=cost
    clear(sim,npc.settlement_id)
    return f"The watch withdraws your warrant. You paid {cost} copper."


def _charge(sim,sid,kind,cost,witness):
    s=sim.state
    town=s.settlements[sid]
    r=s.watch.setdefault(sid,{})
    severity=min(100,cost//3)
    statute="assault" if kind=="execution" else "theft"
    cost=max(1,severity*max(20,town.law.get(statute,30))//10)
    uid=s.uid("security")
    s.security_incidents[uid]=SecurityIncidentState(uid,sid,"","player",kind,sim.clock.minute,
                                                   severity,True,[witness],resolved=True)
    s.player_bounties[sid]=s.player_bounties.get(sid,0)+cost
    s.player_crime_heat[sid]=min(100,s.player_crime_heat.get(sid,0)+severity)
    r.update(regional=int(kind=="execution" or r.get("regional",0)),
             search=sim.clock.minute+24,reprieve=0,x=sim.player_pos.x,y=sim.player_pos.y,reason=kind)
    scope="Regional" if r["regional"] else "Town"
    where=f" at {town.name}" if sid in s.discovered_settlements else ""
    offense="a killing" if kind=="execution" else kind
    sim._message(f"{scope} warrant{where} for {offense}. Bounty now {s.player_bounties[sid]} copper.")


def _report(sim,npc,row,minute):
    if npc.occupation in WATCH:
        row["alarm"]=minute+30
        return
    _remember(row,"runners",npc.uid,minute+30)
    npc.goal="report crime"


def intervene(sim,npc,row,minute,*,engage=True):
    from .listening import speak
    watch=npc.occupation in WATCH
    strong=(npc.age>=18 and npc.hp>=55 and npc.equipment.get("hand")
            and npc.skills.get("melee",0)>=max(3,sim.player_skill("melee")))
    if watch or strong:
        row.get("runners",{}).pop(npc.uid,None)
        _remember(row,"defenders",npc.uid,minute+24)
        row["alarm"]=minute+30
        npc.goal="pursue"
        speak(sim,npc,"Stop them! To arms!",tone="shout",emoji="anger")
        if engage and npc.uid not in sim.state.interior_actors and npc.uid not in assault_response.opponents(sim.state):
            if not sim.state.tactical_foe:
                sim.state.tactical_foe=npc.uid
            elif len(sim.state.tactical_support)<assault_response.MAX_SUPPORT:
                sim.state.tactical_support.append(npc.uid)
    else:
        assault_response.disengage(sim.state,npc.uid)
        _report(sim,npc,row,minute)
        speak(sim,npc,"Murder! Get the watch!" if row.get("regional") else "Guards! Help!",tone="shout",emoji="fear")


def killing(sim,victim):
    if victim.uid.startswith("bandit:"):
        return
    witnesses=sorted(assault_response._witnesses(sim,victim),key=lambda v:(v[1],v[0].uid))
    for npc,_ in witnesses:
        if npc.uid in sim.state.player_party or npc.uid.startswith("bandit:"):
            continue
        sid=victim.settlement_id or npc.settlement_id
        if sid not in sim.state.settlements:
            continue
        _charge(sim,sid,"execution",150,npc.uid)
        row=sim.state.watch[sid]
        _remember(row,"bodies",victim.uid,sim.clock.minute)
        row.update(speaker="",item="",owner="",chase=sim.clock.minute+24,alarm=sim.clock.minute+30)
        if sid in sim.state.frontier:
            sim.state.frontier[sid]["parley"]=""
        for actor,_ in witnesses:
            if actor.uid in sim.state.player_party or actor.uid.startswith("bandit:"):
                continue
            intervene(sim,actor,row,sim.clock.minute)
        sim._message("A witness cries out for the watch.")
        return


def _challenge(sim,sid,npc,item="",owner=""):
    row=sim.state.watch.setdefault(sid,{})
    if item and (row.get("regional") or row.get("chase",0)>sim.clock.minute):
        if row.get("runners",{}).get(npc.uid,0)<=sim.clock.minute and npc.uid not in assault_response.opponents(sim.state):
            intervene(sim,npc,row,sim.clock.minute)
        return
    previous=sim.state.npcs.get(row.get("speaker"))
    if previous and previous.alive:
        return
    row.pop("inspection",None)
    row.update(speaker=npc.uid,item=item,owner=owner)
    if sid in sim.state.frontier:
        sim.state.frontier[sid]["parley"]=""
    sim._message("“Give that back or I’ll call the watch!”" if item else
                 "“Stop! I recognize you. Answer to the watch.”")


def theft(sim,item_id,owner="",settlement="",*,witness_uids=None):
    """No charge is filed on sight. The owner can recover the goods quietly."""
    s=sim.state
    # The market or property command already resolved sight. An empty list
    # means nobody noticed. Only unassessed actions like looting need a query.
    if witness_uids is None:
        witness_uids=sim.stealth.witnesses(sim.player_pos,sim.clock.minute)
    for u in sorted(witness_uids,key=lambda u:(u!=owner,u)):
        n=s.npcs.get(u)
        if (not n or not n.alive or u in s.player_party or u.startswith("bandit:") and u!=owner
                or s.combat_recovery.get(u,0)>sim.clock.minute):
            continue
        sid=settlement or n.settlement_id or n.backstory.get("district")
        if sid in s.settlements:
            from .moodlets import remember
            if hasattr(s,"mood_until"):
                remember(s,"theft",sim.clock.minute)
            _challenge(sim,sid,n,item_id,owner)
            return True
    return False


def worn(state):
    items=set(state.player_equipment.values())
    return [r for r in stolen_goods.records(state) if r["item_id"] in items]


def notoriety(state,sid):
    return min(100,state.player_crime_heat.get(sid,0)+
               max(0,state.frontier.get(sid,{}).get("heat",0))+
               8*len({r["item_id"] for r in worn(state)}))


def _settle_claim(state,sid,item,witness,outcome):
    for record in reversed(getattr(state,"theft_records",{}).values()):
        if (record.settlement_id==sid and record.item_id==item and record.thief_uid=="player"
                and witness in record.witness_uids and not record.resolved):
            record.resolved=True
            record.outcome=outcome
            return


def decision(sim,sid,action):
    from . import custody
    state=sim.state
    row=state.watch.get(sid,{})
    n=state.npcs.get(row.get("speaker"))
    valid_actions=("return","fight","run") if row.get("item") else ("pay","submit","fight","run","lie")
    if row.get("inspection"):
        valid_actions = ("search","fight","run")
    if action not in valid_actions:
        return "Unknown response."
    if not n or not n.alive or state.combat_recovery.get(n.uid,0)>sim.clock.minute:
        row.pop("speaker",None)
        row.pop("inspection",None)
        return "The accuser has left."
    item=row.get("item")
    if row.get("inspection"):
        from . import prison_watch
        plan = prison_watch.prison(sim,n)
        expected = row.pop("inspection")
        if not plan or expected != plan.uid:
            row["speaker"] = ""
            return "The guard can no longer search you here."
        if action == "search":
            return prison_watch.search(sim,n,row)
    if action=="pay" and not item:
        reply=pay(sim,n)
        if not debt(sim,n):
            row["speaker"]=""
        return reply
    if action=="return" and item:
        if not stolen_goods.return_claim(sim,item,row["owner"]):
            return "You no longer carry that item. You can flee or resist."
        _settle_claim(state,sid,item,n.uid,"returned")
        row.update(speaker="",item="",reprieve=sim.clock.minute+5)
        return "The goods are returned. No charge is filed."
    if action=="submit" and not item:
        d=state.frontier.get(sid)
        if d and custody.hold(sim,d,"prison","player"):
            clear(sim,sid)
            d["sentence"]=sim.clock.minute+120
            return "You surrender to the watch. Serve two hours in the cells."
        return "There is no free cell here. Pay the fine or leave."
    minute=sim.clock.minute
    row.update(speaker="",item="")
    if item:
        _settle_claim(state,sid,item,n.uid,"reported")
        _charge(sim,sid,"theft",30,n.uid)
        _report(sim,n,row,minute)
    elif action=="lie":
        chance=max(5,min(90,30+sim.player_skill("lying")*5+
                   (state.player_attributes.get("charisma",5)-5)*4-notoriety(state,sid)//3))
        if hash_u64(sim.seed,"watch-bluff",sid,n.uid,minute//60)%100<chance:
            row.update(reprieve=minute+90,search=0,chase=0)
            return "“Wrong traveler, then. Go.”" + (" The warrant remains." if debt(sim,n) else "")
        action="fight"
    row.update(search=minute+24,chase=minute+24,x=sim.player_pos.x,y=sim.player_pos.y,reprieve=minute+3)
    if action=="fight":
        if n.uid in state.interior_actors:
            from .encounter import indoor_strike
            return indoor_strike(sim,n)
        state.tactical_foe=n.uid
        state.tactical_support.clear()
        if item:
            assault_response.report(sim,n,"assault")
        return "The watch moves to arrest you by force." if not item else "You draw on your accuser."
    if action=="run":
        row.update(alarm=minute+30)
        intervene(sim,n,row,minute,engage=False)
    return "The alarm sounds. Break sight and leave the area to lose pursuit."

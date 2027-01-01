"""Personal pages use recorded encounters and warrants, never live positions."""
from worldseed.systems import conversation, justice, language, livery


def standing(state,npc,history,date):
    if npc.uid not in state.introduced_npcs:
        return ()
    rel = npc.relationships.get("player",{})
    lines = [f"Reputation   ·   {conversation.attitude(npc)}",
             f"Trust {rel.get('trust',0):+d}    Respect {rel.get('respect',0):+d}    "
             f"Affection {rel.get('affection',0):+d}    Fear {rel.get('fear',0)}"]
    encounters = [m["minute"] for m in npc.memories if m.get("subject")=="player"
                  and m.get("type") in ("introduction","conversation") and "minute" in m]
    if history:
        encounters.append(history[0]["minute"])
    if encounters:
        lines.append("Last spoke   ·   "+date(max(encounters)))
    lines.append("Speaks   ·   "+language.name(state,language.spoken(state,npc)))
    faction = state.factions.get(npc.faction_id)
    if faction and faction.uid in state.discovered_factions:
        lines.append(f"{faction.name}   ·   Standing {state.player_faction_reputation.get(faction.uid,0):+d}")
    return lines


def warrants(sim,add):
    state = sim.state
    known = set(state.discovered_settlements)
    now = state.clock_minute
    debts = state.player_bounties
    disguise = livery.disguise(sim)
    coat = state.factions.get(disguise) if disguise in state.discovered_factions else None
    uniform = "Wearing the colors of "+coat.name if coat else "Unidentified livery" if disguise else ""
    # Unvisited jurisdictions can levy a fine. Show the outstanding amount
    # without introducing the authorities, their towns or their positions.
    towns = [state.settlements[sid] for sid in known if sid in state.settlements]
    towns.sort(key=lambda t:(-debts.get(t.uid,0),t.name,t.uid))
    for town in towns:
        sid = town.uid
        cost = sum(debts.get(place,0) for place in justice.jurisdictions(state,sid))
        record = state.watch.get(sid,{})
        status = f"Wanted   ·   {cost} copper" if cost else "No warrant"
        scope = "Regional" if record.get("regional") or cost>debts.get(sid,0) else "Local"
        reason = record.get("reason","").replace("_"," ")
        active = next((f"{label}   ·   {record[key]-now} min remaining"
                       for key,label in (("chase","In pursuit"),("search","Searching"))
                       if record.get(key,0)>now),"")
        add("Notoriety","watch:"+sid,town.name,status,
            f"Notoriety   ·   {justice.notoriety(state,sid)} / 100",
            scope+" warrant"+(" for "+reason if reason else "") if cost else "",
            active,uniform,
            "Speak to a guard or warden to pay the bounty." if cost else "")
    other = sum(amount for sid,amount in debts.items() if sid not in known)
    if other:
        add("Notoriety","watch:unknown","Unidentified jurisdiction",f"Wanted   ·   {other} copper",
            "An outstanding bounty was reported outside the settlements in your journal.",uniform)
    elif not towns:
        add("Notoriety","watch:clear","No outstanding bounty","No warrant",
            "Visit a settlement to see your local reputation with the watch.",uniform)


def languages(state,entry_type):
    """Each language has its own index row and separately paginated vocabulary."""
    codes = set(state.player_languages)|set(state.player_vocabulary)
    for code in sorted(codes,key=lambda c:(language.name(state,c),c)):
        level = language.level(state,code)
        vocabulary = sorted(set(state.player_vocabulary.get(code,())))
        grade = "Fluent" if level>=language.FLUENT else "Learning"
        lines = [f"{len(vocabulary)} recorded words   ·   Literacy {state.player_literacy}%"]
        if vocabulary:
            lines.extend(f"{language.word(state,code,key)}   ·   {language.gloss(key)}" for key in vocabulary)
        else:
            lines.append("Finish a book or ask a speaker to teach you a word.")
        yield entry_type("language:"+code,language.name(state,code),f"{grade}   ·   {level}%","\n".join(lines))

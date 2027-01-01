"""Simulation reactions to observed sneaking. No witness means no response."""


def recently_spotted(npc, minute):
    return any(m.get("type") == "noticed_sneaking" and 0 <= minute-m["minute"] < 15
               for m in reversed(npc.memories))


def notice(sim, *, moved=False):
    """Face the player and remember the encounter without displacing real work."""
    state = sim.state
    if not getattr(state, "player_stealth_mode", False) or state.player_hunting_stance != "stalk":
        return
    if moved:
        # Both environments train on accepted steps. A stationary check as
        # the clock advances never grants extra ranks.
        from .skills import practice
        practice(sim, "stealth")
    minute = sim.clock.minute
    target = state.interior_actors.get("player") or sim.player_pos
    reactions = []
    challenged = False
    for uid in sim.stealth.witnesses(sim.player_pos,minute):
        npc = state.npcs[uid]
        if uid in state.player_party:
            continue
        origin = state.interior_actors.get(uid) or npc
        dx,dy = target.x-origin.x,target.y-origin.y
        if dx or dy:
            npc.facing_dx = (dx > 0) - (dx < 0)
            npc.facing_dy = (dy > 0) - (dy < 0)
        if not challenged and uid in state.interior_actors:
            from .prison_watch import challenge
            challenged = challenge(sim,npc)
        if recently_spotted(npc,minute):
            continue
        npc.memories.append(dict(type="noticed_sneaking",subject="player",minute=minute,
                                 salience=3,valence=-1))
        npc.memories = npc.memories[-40:]
        reactions.append(npc)
        if (npc.occupation in {"guard","warden","scout"} and npc.settlement_id in getattr(state,"settlements",{})
                and uid not in state.interior_actors and "player" not in state.interior_actors):
            # Follow the last witnessed position for a short check. Sneaking
            # alone does not create a debt, an arrest or a permanent location fix.
            row = state.watch.setdefault(npc.settlement_id,{})
            if row.get("search",0) <= minute:
                row.update(search=minute+5,x=sim.player_pos.x,y=sim.player_pos.y)
    if reactions and not challenged:
        # Never reveal a stranger's identity or print one line per observer.
        if any(n.occupation == "guard" for n in reactions):
            sim._message('A guard turns to watch you. “Why are you sneaking around?”')
        else:
            sim._message('Someone turns to watch you. “I can see you there.”')

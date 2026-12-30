"""Reach prepared market halls and street booths without planning a district."""


def market_distance(sim, town):
    """Same physical reach for browsing and settlement buy, sell and barter."""
    pos = sim.player_pos
    if pos.z or "player" in getattr(sim.state, "interior_actors", {}):
        return None
    physical = getattr(sim, "settlement_physicalization", None)
    skeleton = getattr(physical, "skeleton_for", lambda _: None)(town.uid)
    if skeleton:
        distances = []
        planned = False
        for site in skeleton.structures:
            if site.function != "market":
                continue
            planned = True
            if site.destroyed:
                continue
            if getattr(site, "building_form", "") == "street_stall":
                # The road tile is outside the surveyed six-cell lease.
                for x, y in site.footprint:
                    distance = abs(x-pos.x) + abs(y-pos.y)
                    if distance <= 2:
                        distances.append(distance)
                continue
            point = physical.destination_for(site.uid)
            if point:
                distance = abs(point.x-pos.x) + abs(point.y-pos.y)
                if point.z == pos.z and distance <= 4:
                    distances.append(distance)
        if planned:
            return min(distances, default=None)
    else:
        lookup = getattr(physical, "destination_for_function", None)
        point = lookup(town.uid, ("market",)) if lookup else None
        if point:
            distance = abs(point.x-pos.x) + abs(point.y-pos.y)
            return distance if point.z == pos.z and distance <= 4 else None
    # Preserve the old settlement-center trading area on maps without a hall.
    distance = abs(town.x-pos.x) + abs(town.y-pos.y)
    return distance if distance <= 10 else None


def stall_keeper(sim, town, site):
    """Only a present keeper may sell inventoried goods across this counter."""
    from .conversation import speaker
    if not town or site.destroyed or getattr(site, "building_form", "") != "street_stall":
        return None
    owner = town.property_owners.get(site.uid)
    npc = sim.state.npcs.get(owner)
    if (npc and npc.occupation == "merchant" and npc.workplace_id == site.uid
            and npc.settlement_id == town.uid and (npc.x, npc.y) in site.footprint
            and npc.uid in sim.state.introduced_npcs and speaker(sim, npc.uid) is npc):
        return npc


def can_settle(sim, town):
    # Older command clients conduct a municipal trade at the exact town
    # center. Keep that entry point without treating it as every booth's gate.
    pos = sim.player_pos
    if (pos.x,pos.y,pos.z) == (town.x,town.y,0) and "player" not in getattr(sim.state,"interior_actors",{}):
        return True
    return market_distance(sim,town) is not None

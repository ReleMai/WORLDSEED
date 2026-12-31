"""A farmer may grant the player one ripe plant for a share of the harvest."""
from worldseed.core.coords import WorldPos
from . import land_titles, stolen_goods
from .state import pos_key


def _responsible(sim, town, parcel, owner, farmer):
    if (not farmer or not farmer.alive or farmer.occupation != "farmer"
            or farmer.settlement_id != town.uid):
        return False
    if owner != town.uid:
        return owner == farmer.uid
    # Village fields can be entrusted only by the farmer assigned to this crop.
    proc = sim.registry.settlement_processes.get(farmer.assigned_process_id)
    crop = sim.registry.crops.get(parcel.crop_id)
    return bool(proc and crop and proc.id.startswith("core:field_") and proc.priority_good == crop.harvest_item
                and farmer.work_assignment_day == sim.clock.minute//1440)


def _job(sim, farmer):
    if getattr(farmer, "occupation", "") != "farmer":
        return None
    physical = getattr(sim, "settlement_physicalization", None)
    if not getattr(physical, "skeleton_for", None):
        return None
    town = sim.state.settlements.get(farmer.settlement_id)
    if not town:
        return None
    best = None
    for parcel in land_titles._fields(physical.skeleton_for(town.uid)):
        owner = land_titles._owner(town, parcel)
        if not _responsible(sim, town, parcel, owner, farmer):
            continue
        for x, y in parcel.cells:
            plot = sim.state.crops.get(pos_key(x,y,0))
            if (not plot or not plot.mature or plot.player_sown
                    or physical.field_at(WorldPos(x,y,0)) is not parcel):
                continue
            if plot.harvest_until > sim.clock.minute:
                if plot.harvest_issuer == farmer.uid:
                    return plot
                continue
            key = (abs(farmer.x-x) + abs(farmer.y-y), x, y)
            if not best or key < best[0]:
                best = key, plot
    return best[1] if best else None


def offer(sim, farmer):
    plot = _job(sim, farmer)
    return f"Harvest {sim.registry.crops[plot.crop_id].name} at {plot.x}, {plot.y}" if plot else ""


def accept(sim, farmer):
    plot = _job(sim, farmer)
    if not plot:
        return "That row has already been gathered or is spoken for."
    if plot.harvest_until <= sim.clock.minute:
        plot.harvest_issuer = farmer.uid
        plot.harvest_until = min(sim.clock.minute + 360, (sim.clock.minute // 1440 + 1) * 1440)
    return (f"Gather the {sim.registry.crops[plot.crop_id].name} at {plot.x}, {plot.y}. "
            "Just that plot. Sow one returned seed here if in season. Keep the rest as pay. "
            f"You have {plot.harvest_until-sim.clock.minute} minutes left.")


def permission(sim, plot):
    """Only a fresh order on this plant, its planter, its owner or local field staff."""
    if plot.player_sown or not getattr(sim, "settlement_physicalization", None):
        return "planter", None, "", ""
    p = WorldPos(plot.x, plot.y, plot.z)
    town, owner = land_titles._claim_at(sim, p)
    if not town or owner == "player":
        return "own", None, "", ""
    physical = sim.settlement_physicalization
    field = physical.field_at(p)
    issuer = sim.state.npcs.get(plot.harvest_issuer)
    if plot.harvest_until > sim.clock.minute and _responsible(sim, town, field, owner, issuer):
        return "order", town, owner, field.uid
    job = getattr(sim.state, "player_employment", {})
    if (job.get("town") == town.uid and job.get("specialty") == "field hand"
            and job.get("site") and town.population > 0):
        site = physical.structure_by_id(job["site"])
        prop = sim.state.properties.get(job["site"])
        farmer = sim.state.npcs.get(owner)
        if (site and site.function == "barn" and not site.destroyed and site.condition > 20
                and prop and prop.condition > 20 and prop.settlement_id == town.uid
                and (owner == town.uid or (farmer and farmer.alive and farmer.occupation == "farmer"
                                          and farmer.workplace_id == site.uid))):
            return "staff", town, owner, field.uid
    return "theft", town, owner, field.uid


def notice(sim, plot):
    status = permission(sim, plot)[0]
    return {"theft": "Theft - ask the farmer for a harvest job",
            "staff": "Field hand - harvest for the farm",
            "order": "Harvest job - keep the produce"}.get(status, "")


def report(sim, town, owner, parcel_id, crop, amount, seeds, holder):
    minute = sim.clock.minute
    witnesses = sim.stealth.witnesses(sim.player_pos, minute)
    sim.economy.record_theft(town.uid, "player", owner, crop.harvest_item, amount, minute,
        witnessed=bool(witnesses), property_id=parcel_id, source_kind="field", witness_uids=witnesses)
    for item, qty, where in ((crop.harvest_item, amount, holder), (crop.seed_item, seeds, "player")):
        stolen_goods.mark(sim.state, item, qty, owner=owner, settlement=town.uid, faction=town.faction_id,
                          source="field", origin=parcel_id, minute=minute, holder=where)
    from .justice import theft
    seen = theft(sim, crop.harvest_item, owner, town.uid, witness_uids=witnesses)
    return "Crop theft witnessed." if seen else "Crop theft. No witness is apparent."

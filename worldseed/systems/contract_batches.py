"""An artisan's shift can replace one anonymous crew batch, once, at a real fixture."""
from .settlement_population import SettlementPopulationBinder
from .workshops import STATION_PIECE_ALIASES, supports_work_role


def _fixture(economy, site, proc, minute):
    plan = economy.workplace_logistics.physicalization.skeleton_for(economy.state.player_employment["town"])
    if not plan or site.function not in SettlementPopulationBinder.WORK_FUNCTIONS.get(proc.occupation, ()):
        return None
    recipe = economy.registry.recipes.get(proc.recipe_id)
    station = proc.station or (recipe.station if recipe else "")
    for piece in plan.pieces:
        if piece.structure_plan_id != site.uid:
            continue
        definition = economy.registry.settlement_pieces.get(piece.piece_id)
        if not definition or not supports_work_role(definition, proc.occupation):
            continue
        if station and STATION_PIECE_ALIASES.get(piece.piece_id) != station:
            continue
        if minute is not None and any(row.target_uid == piece.uid and row.status in {"reserved", "active"}
                                      and row.expires_minute > minute
                                      for row in economy.state.activity_reservations.values()):
            continue
        return piece.uid


def reserve(economy, town, day, assignments, staff):
    """Called after residents are bound, before any anonymous batch runs."""
    job = economy.state.player_employment
    if (job.get("specialty") != "artisan" or job["town"] != town.uid or job["order_day"] >= day
            or town.wealth < job["base"] or job["hired"] // 1440 >= day):
        return
    logistics = economy.workplace_logistics
    if not logistics or not logistics.physicalization:
        return
    site = logistics.physicalization.structure_by_id(job["site"])
    store = logistics._storage_for_property(job["site"])
    if not site or site.destroyed or site.condition <= 20 or not store:
        return
    operator = min((n for group in staff.values() for n in group
                    if n.alive and n.workplace_id == site.uid and not n.migration_uid),
                   key=lambda n: n.uid, default=None)
    if not operator:
        return
    for index, (proc, workers) in enumerate(assignments):
        if proc.named_only or proc.id in economy._supplied_labor_workers or not proc.outputs:
            continue
        booking = logistics._reservation(town.uid, proc.id, day)
        unit = max(1, proc.workers)
        if not booking or workers < unit * (1 + len(booking.representative_uids)):
            continue
        recipe = economy.registry.recipes.get(proc.recipe_id)
        if (not proc.inputs and not (recipe and recipe.input_tags)
                or not economy._recipe_prerequisites(town, proc)
                or not _fixture(economy, site, proc, None)):
            continue
        # Use a local, already stocked buffer. If no resident staged materials,
        # the order can only claim a batch supported by the normal input buffer.
        costs = logistics._batch_costs(proc, store.items)
        if not costs:
            combined = dict(town.stocks)
            for item, qty in store.items.items():
                combined[item] = combined.get(item, 0) + qty
            if not logistics._batch_costs(proc, combined):
                continue
            ledger = logistics._row(town, proc, operator, store)
            logistics._replenish_inputs(town, proc, operator, store, ledger, day*1440)
            if not logistics._batch_costs(proc, store.items):
                continue
        booking.workers -= unit
        booking.active = booking.workers > 0
        assignments[index] = (proc, workers-unit)
        job.update(order_day=day, process=proc.id, finished=False)
        return


def available(sim, town, site, minute):
    job = sim.state.player_employment
    if job["order_day"] != minute // 1440 or job["finished"]:
        return
    logistics = sim.workplace_logistics
    proc = sim.registry.settlement_processes.get(job["process"])
    store = logistics._storage_for_property(site.uid)
    if (not store or not proc or not sim.economy._recipe_prerequisites(town, proc)
            or not _fixture(sim.economy, site, proc, minute)):
        return
    costs = logistics._batch_costs(proc, store.items)
    if not costs:
        return
    outputs = logistics._output_total(proc, 1, sim.economy._production_bonus(town, proc))
    mass, volume = logistics._load(store)
    for items, sign in ((costs, -1), (outputs, 1)):
        for iid, qty in items.items():
            item = sim.registry.items[iid]
            mass += item.mass_g*qty*sign
            volume += item.volume_ml*qty*sign
    if mass <= store.capacity_mass_g and volume <= store.capacity_volume_ml:
        return proc, store, costs, outputs


def finish(sim, town, board, batch):
    proc, store, costs, outputs = batch
    logistics = sim.workplace_logistics
    lead = board.foreman
    job = sim.state.player_employment
    if (not lead or job["finished"] or job["order_day"] != sim.clock.minute // 1440
            or proc.id != job["process"] or store.property_id != job["site"]
            or logistics._batch_costs(proc, store.items) != costs):
        return False
    row = logistics._row(town, proc, lead, store)
    from . import ore_quality
    owner = "container:" + store.uid
    feed = logistics._consume_batch_inputs(store, proc)
    for iid, amount in outputs.items():
        store.items[iid] = store.items.get(iid, 0) + amount
        ore_quality.workshop_output(logistics, owner, iid, amount, feed, sim.clock.minute)
        row.retained_outputs_total[iid] = row.retained_outputs_total.get(iid, 0) + amount
    row.last_run_minute = sim.clock.minute
    row.physical_batches_total += 1
    logistics._ledger(row, sim.clock.minute, "player_production", process=proc.id, outputs=outputs)
    job["finished"] = True
    logistics._plan_market_shipments(town, proc, row, store, sim.clock.minute)
    return True

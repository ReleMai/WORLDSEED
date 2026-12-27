"""Run one connected generated economy in consecutive, restartable observation windows."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.audit_village_life import app, copy_world, daily_livelihoods, Position, StartSelection, WorldPos
from worldseed.sim.timing import should_replay_active_ticks
from worldseed.systems import household_meals, npc_metabolism

SEED = b'trade-test'
SITES = ((2, -4), (1, -3), (2, -3))


def warm_observer(sim, pos):
    # The audit observer moves without walking through intervening chunks.
    # Warm the same local radius as a save load so banks are observable.
    radius = app.LOAD_WARM_CHUNK_RADIUS
    bounds = app._pregen_bounds(pos, radius)
    sim.world.generator.hydrology.prepare_world_bounds(*bounds, persist=True)
    sim.world.prepare_coastal_mouths(bounds)
    sim.world.warm_region(pos, radius)
    sim.resources.pre_generate(pos, radius, persist=True)


def activate(sim, pos):
    sim.entities.get(sim.player_id, Position).value = pos
    sim._ensure_nearby_world(pos, force=True)
    ids = tuple(sim.settlement_physicalization.active_settlement_ids)
    if len(ids) != 1:
        raise ValueError(f'Cannot activate {pos} ({ids})')
    town = sim.state.settlements[ids[0]]
    print(town.name, pos, town.population, Counter(n.occupation for n in sim.state.npcs.values()
                                                   if n.settlement_id == town.uid), flush=True)
    return town


def prepare(output):
    output.mkdir(parents=True, exist_ok=False)
    sites = [app.VillageTarget(x, y, 0) for x, y in SITES]
    selection = StartSelection(output / 'village.db', True, 'Three Roads', SEED.hex(), 'Observer', 'village')
    # Prepare hydrology for every site before caching any strategic neighbors.
    with (patch.object(app, '_village_targets', return_value=(sites[0],)),
          patch.object(app, 'INITIAL_PREGEN_CHUNK_RADIUS', 2),
          patch.object(app, '_pregen_bounds', return_value=(0, -3072, 2559, -513))):
        ctx = app._load_context(selection)
    try:
        sim = ctx.sim
        world = sim.world
        for site in sites:
            if site != sites[0]:
                pos = app._village_gateway_spawn(world, SEED, ctx.registry, site)
                world.pre_generate(pos, 2, persist=True)
                sim.resources.pre_generate(pos, 2, persist=True)
            else:
                pos = sim.player_pos
            activate(sim, pos)
        sim.economy._ensure_routes(sim.clock.minute)
        routes = [(r.origin, r.destination) for r in sim.state.trade_routes.values()]
        print(routes)
        sites = {f"settlement:{a}:{b}" for a, b in SITES}
        if not all((a, b) in routes for a in sites for b in sites if a != b):
            raise ValueError("The generated three-town network changed")
        verify(ctx)
    finally:
        ctx.db.close()


def verify(ctx):
    app._save(ctx, backup=False)
    issues = ctx.db.verify()
    if issues:
        raise ValueError(issues[:5])


COUNTERS = ("active_hours", "kcal_eaten", "kcal_spent", "water_drunk", "deficient_hours", "thirsty_hours")
STEP = 15
PRICING = "staple-substitution-v1"


def check(sim):
    state = sim.state
    inventories = [*(t.stocks for t in state.settlements.values()),
                   *(n.inventory for n in state.npcs.values()),
                   *(c.items for c in state.containers.values()),
                   *(c.goods for c in state.caravans.values())]
    balances = [*(n.wealth for n in state.npcs.values()), *(t.wealth for t in state.settlements.values()),
                *(f.treasury for f in state.factions.values()), *(c.wealth for c in state.migration_cohorts.values())]
    if min(balances, default=0) < 0 or any(q < 0 for stock in inventories for q in stock.values()):
        raise ValueError(f"Negative stock or cash at {sim.clock.minute}")
    for npc in state.npcs.values():
        if not npc_metabolism.valid(npc.metabolism):
            raise ValueError(f"Invalid body {npc.uid} at {sim.clock.minute}")


def snapshot(sim, towns):
    result = {}
    for town in towns:
        people = [n for n in sim.state.npcs.values() if n.settlement_id == town.uid]
        local = daily_livelihoods(sim, town, people)
        workers = local.pop("workers")
        market = local.pop("market_food")
        local.update(food_units=sum(market.values()), food_kcal=sum(q * sim.registry.items[i].calories
                     for i, q in market.items()), basket=npc_metabolism.daily_food_cost(sim.households, town),
                     town_cash=town.wealth, people_cash=sum(n['cash'] for n in workers.values() if n['alive']),
                     named_alive=sum(n['alive'] for n in workers.values()),
                     hungry=sum(n['alive'] and n['hunger'] >= 80 for n in workers.values()),
                     employed=sum(n.alive and bool(n.employment) for n in people))
        result[town.name] = local
    return result


def observe_day(sim, towns, day):
    start = sim.clock.minute
    target = towns[(day // 3) % len(towns)]
    pos = WorldPos(target.x, target.y)
    if tuple(sim.settlement_physicalization.active_settlement_ids) != (target.uid,) or sim.player_pos != pos:
        warm_observer(sim, pos)
        if activate(sim, pos).uid != target.uid:
            raise ValueError("Unintended observer location")
    state = sim.state
    initial = {n.uid: dict(n.metabolism) for n in state.npcs.values() if n.alive}
    transactions, copper, meals, food, events, production = (Counter() for _ in range(6))
    activity = Counter()
    record = sim.economy.record_transaction
    historical = sim.history.record
    serve = household_meals._serve
    finish = sim.professions.complete_activity

    def account(*args, **kwargs):
        row = record(*args, **kwargs)
        transactions[row.kind] += 1
        copper[row.kind] += row.copper_value
        return row

    def note(*args, **kwargs):
        event = historical(*args, **kwargs)
        events[event.event_type] += 1
        if event.event_type == "trade":
            caravan = state.caravans[event.subjects[0]]
            activity["trade_copper"] += caravan.wealth + caravan.toll_paid
            activity["trade_units"] += sum(caravan.goods.values())
        return event

    def feed(system, npc, minute, meal, source):
        serve(system, npc, minute, meal, source)
        meals[source] += 1
        food.update(meal)
        activity["meal_kcal"] += npc.metabolism["last_kcal"]

    def complete(npc, workplace, task, minute):
        ok = finish(npc, workplace, task, minute)
        if ok:
            production[task.get("process_id") or task.get("farm_action") or task.get("on_complete") or "other"] += 1
        return ok

    with (patch.object(sim.economy, "record_transaction", account),
          patch.object(sim.history, "record", note),
          patch.object(household_meals, "_serve", feed),
          patch.object(sim.professions, "complete_activity", complete)):
        for i in range(1440 // STEP):
            sim._advance_time(STEP)
            if (i + 1) * STEP % 60 == 0:
                check(sim)
                for npc in state.npcs.values():
                    body = npc.metabolism
                    if npc.alive and body and body["last_hour"] == sim.clock.minute // 60:
                        activity["slow_hours"] += int(npc_metabolism.work_penalty(npc) > 0)
                        activity["hungry_hours"] += int(npc.hunger >= 80)
    deaths = sorted(uid for uid in initial if uid not in state.npcs or not state.npcs[uid].alive)
    for npc in state.npcs.values():
        if not npc.metabolism:
            continue
        before = initial.get(npc.uid, {})
        for key in COUNTERS:
            activity[key] += npc.metabolism[key] - before.get(key, 0)
        if npc.metabolism["active_hours"] > before.get("active_hours", 0):
            activity["fed_residents"] += int(npc.metabolism["kcal_eaten"] > before.get("kcal_eaten", 0))
            activity["active_residents"] += 1
    if activity["kcal_eaten"] != activity["meal_kcal"] or sim.clock.minute != start + 1440:
        raise ValueError(f"Failed meal/clock reconciliation at {sim.clock.minute}")
    return dict(day=day + 1, observer=target.name, start=start, end=sim.clock.minute, towns=snapshot(sim, towns),
                payments=copper, transactions=transactions, meals=meals, food=food, events=events,
                production=production, activity=activity, named_losses=deaths,
                moving=dict(Counter(c.reason for c in state.migration_cohorts.values() if c.status == "traveling")))


def study(source, output, count, *, extended=False):
    if not should_replay_active_ticks(STEP):
        raise ValueError("Requires fixed local tick replay")
    previous = source.with_name("report.json")
    prior = json.loads(previous.read_text(encoding="utf8")) if previous.is_file() else None
    if prior and (prior.get('warm_chunks') != app.LOAD_WARM_CHUNK_RADIUS or prior.get('step') != STEP):
        raise ValueError("Cannot mix different observer settings in the same run")
    # Reports created before the burn-linked calibration used fixed hunger.
    # A saved world can continue across versions, a matched audit cannot.
    hunger_kcal = getattr(npc_metabolism, "HUNGER_KCAL", None)
    if prior and prior.get("hunger_kcal") != hunger_kcal:
        raise ValueError("Start a fresh report for a different appetite model")
    if prior and prior.get("pricing") != PRICING:
        raise ValueError("Start a fresh report for a different food pricing model")
    ctx = copy_world(source, output)
    try:
        sim = ctx.sim
        if sim.seed != SEED:
            raise ValueError("Use a connected study checkpoint")
        sim.set_free_movement_enabled(False)
        towns = [sim.state.settlements[f"settlement:{a}:{b}"] for a, b in SITES]
        check(sim)
        start = sim.clock.minute
        days = prior["days"] if prior else []
        if days and days[-1]["end"] != start:
            raise ValueError("Discontinuous clock")
        report = prior or dict(seed=SEED.hex(), start=start, step=STEP, warm_chunks=app.LOAD_WARM_CHUNK_RADIUS,
                               hunger_kcal=hunger_kcal, pricing=PRICING,
                               sites={t.uid:[t.name, t.x, t.y] for t in towns},
                               initial=snapshot(sim, towns), days=days, verified_minutes=[])
        for step in range(1, count + 1):
            began = time.monotonic()
            row = observe_day(sim, towns, len(days))
            days.append(row)
            print(row["day"], row["observer"], row["activity"], row["payments"],
                  round(time.monotonic() - began, 2), "s", flush=True)
            if step == count or (extended and step % 3 == 0):
                verify(ctx)
                report["verified_minutes"].append(sim.clock.minute)
                pending = output / "report.pending"
                pending.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf8")
                pending.replace(output / "report.json")
                print("Verified checkpoint", len(days), sim.clock.minute, flush=True)
    finally:
        ctx.db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--prepare", action="store_true", help="Generate the linked start")
    inputs.add_argument("--source", type=Path, help="Prior village.db and adjacent report.json")
    parser.add_argument("--output", type=Path, required=True, help="New directory")
    parser.add_argument("--days", type=int, default=3, help="Days to advance, normally 1-7")
    parser.add_argument("--extended", action="store_true",
                        help="Allow up to 36 days, saving and verifying every three days")
    args = parser.parse_args()
    limit = 36 if args.extended else 7
    if not 1 <= args.days <= limit:
        parser.error(f"Choose 1-{limit} days")
    if args.prepare:
        prepare(args.output)
    else:
        study(args.source, args.output, args.days, extended=args.extended)


if __name__ == "__main__":
    main()

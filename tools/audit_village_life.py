"""Observe one generated village on a SQLite backup, leaving the source untouched.

Run in bounded weekly segments. The output village.db can start the next week.
Only successful production calls and committed physical/market ledger entries
count as evidence. Schedules and queued tasks alone cannot pass as output.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Position
from worldseed.persistence.database import WorldDatabase
from worldseed.systems.free_movement import update_npcs_free
from worldseed.ui.startup import StartSelection


def copy_world(source: Path, output: Path):
    source = source.resolve(strict=True)
    output.mkdir(parents=True, exist_ok=False)
    target = output / 'village.db'
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as reader:
        with closing(sqlite3.connect(target)) as writer:
            reader.backup(writer)
    db = WorldDatabase.open(target)
    try:
        timestamp = db.load_sim_state()['last_offline_wall_time']
    finally:
        db.close()
    # The pause between runs is not a simulated absence.
    with patch('time.time', return_value=timestamp):
        return app._load_context(StartSelection(target, False))


def balances(sim, town):
    result = {}
    for home in sim.state.households.values():
        if home.settlement_id != town.uid:
            continue
        result[home.uid] = dict(cash=sim.households.household_wealth(home),
                                income=home.total_income, spending=home.total_spent,
                                days_short=home.days_short, food_shortage=home.food_shortage,
                                hardship=home.hardship_score, unmet=dict(home.unmet_needs))
    return result


def daily_livelihoods(sim, town, workers):
    """Separate meals actually served from orders, cargo and food on the shelf."""
    end = sim.clock.minute
    eaten = Counter(row['member'] for h in sim.state.households.values()
                    if h.settlement_id == town.uid for row in h.ledger
                    if row['kind'] == 'meal' and end-1440 < row['minute'] <= end)
    staples = {iid: town.stocks[iid] for iid in sim.households.foods if town.stocks.get(iid, 0) > 0}
    price = min((sim.economy.trade_price(town.uid, iid, buy=True) for iid in staples), default=None)
    return dict(staple_price=price, market_food=staples,
                workers={n.uid:dict(family=n.family_uid, occupation=n.occupation, cash=n.wealth,
                                    meals=eaten[n.uid], hunger=n.hunger, alive=n.alive)
                         for n in workers})


def observe(sim, town, days):
    state = sim.state
    start = sim.clock.minute
    workers = [n for n in state.npcs.values() if n.settlement_id == town.uid]
    report = dict(village=town.name, settlement=town.uid, start=start,
                  residents={n.uid:n.occupation for n in workers}, days=[],
                  initial=balances(sim,town), events=[])
    # Collect before history compaction. Records from the source save are
    # excluded even when they share the current minute with the first event.
    seen = set(state.physical_goods_transfers) | set(state.market_transactions)
    delivered = {d.uid for d in state.household_deliveries.values() if d.status=='delivered'}
    complete = sim.professions.complete_activity

    def observe_completion(npc, workplace, task, minute):
        before = Counter(npc.inventory)
        ok = complete(npc, workplace, task, minute)
        if ok and workplace.uid == town.uid:
            after = Counter(npc.inventory)
            activity = state.activity_reservations.get(task.get('reservation_uid'))
            # Replacement cost and quoted revenue at completion, separate
            # from cash transactions that may happen on another day.
            quotes = {}
            if task.get('on_complete') == 'profession_process':
                def value(cargo, buy):
                    return sum(q * sim.economy.trade_price(town.uid, iid, buy=buy)
                               for iid,q in cargo.items())
                quotes = dict(input_cost=value(before-after, True), output_value=value(after-before, False))
            report['events'].append(dict(minute=minute, actor=npc.uid, kind='production', **quotes,
                process=task.get('process_id',''), action=task.get('farm_action') or task.get('on_complete'),
                phase=activity.phase if activity else '', target=activity.target_uid if activity else '',
                water_use=task.get('water_use',''),
                consumed=before-after, received=after-before))
        return ok

    def collect():
        for row in state.physical_goods_transfers.values():
            if row.settlement_id == town.uid and row.uid not in seen:
                seen.add(row.uid)
                report['events'].append(dict(minute=row.minute, actor=row.actor_uid, kind=row.direction,
                    store=row.container_uid, source=row.source_kind, items=dict(row.items)))
        for row in state.market_transactions.values():
            if row.settlement_id == town.uid and row.uid not in seen:
                seen.add(row.uid)
                report['events'].append(dict(minute=row.minute, actor=row.actor_uid, kind=row.kind,
                    counterparty=row.counterparty_uid, copper=row.copper_value, offered=dict(row.offered), requested=dict(row.requested)))
        for row in state.household_deliveries.values():
            if row.settlement_id == town.uid and row.uid not in delivered and row.status=='delivered':
                delivered.add(row.uid)
                report['events'].append(dict(minute=row.delivered_minute, actor=row.carrier_uid,
                    kind='delivery', store=row.destination_uid, items={row.item_id:row.quantity}))
        stocks = [town.stocks, *(n.inventory for n in workers),
                  *(c.items for c in state.containers.values() if c.settlement_id == town.uid)]
        if town.wealth < 0 or any(q < 0 for stock in stocks for q in stock.values()) or any(n.wealth < 0 for n in workers):
            raise ValueError(f'Negative inventory or resident cash at {sim.clock.minute}')

    sim.set_free_movement_enabled(True)
    started = time.monotonic()
    with patch.object(sim.professions, 'complete_activity', observe_completion):
        for day in range(days):
            first = len(report['events'])
            for index in range(1440):
                for _ in range(6):
                    update_npcs_free(sim, 1/12)
                sim._advance_time(1)
                if index % 60 == 59:
                    collect()
            daily = Counter(row['kind'] for row in report['events'][first:])
            report['days'].append(dict(minute=sim.clock.minute, events=daily,
                                       households=balances(sim,town), market_cash=town.wealth,
                                       **daily_livelihoods(sim, town, workers)))
            print(town.name, day+1, dict(daily), round(time.monotonic()-started,1), flush=True)
    report['events'].sort(key=lambda row:row['minute'])
    report['counts'] = Counter(e['kind'] for e in report['events'])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, required=True, help='new directory')
    parser.add_argument('--days', type=int, choices=range(1,8), default=7)
    parser.add_argument('--at', type=int, nargs=2, metavar=('X','Y'), help='activate this area first')
    args = parser.parse_args()
    ctx = copy_world(args.source, args.output)
    try:
        sim = ctx.sim
        if sim.interiors.player_presence() is not None:
            parser.error('Use an outdoor save.')
        if args.at:
            sim._ensure_nearby_world(WorldPos(*args.at))
        active = tuple(sim.settlement_physicalization.active_settlement_ids)
        if len(active) != 1:
            parser.error('Expected one active town. Supply an outdoor village save or --at X Y.')
        town = sim.state.settlements[active[0]]
        sim.entities.get(sim.player_id,Position).value = WorldPos(town.x,town.y)
        report = observe(sim,town,args.days)
        app._save(ctx,backup=False)
        issues = ctx.db.verify()
        if issues:
            raise ValueError(issues[:5])
        (args.output/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True),encoding='utf8')
        print('Verified', town.name, dict(report['counts']))
    finally:
        ctx.db.close()


if __name__ == '__main__':
    main()

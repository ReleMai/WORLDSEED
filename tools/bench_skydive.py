"""Run with python -m tools.bench_skydive [optional path to a save]."""
from contextlib import nullcontext
from pathlib import Path
import json
import sqlite3
import statistics
import sys
import tempfile
from time import perf_counter_ns as clock

from tools.blood_terrain.worker import terrain_worker
from tools.blood_terrain.skydive import town_batches
from worldseed.systems import beast_alarm, trade_interiors, market_counter, field_orders, watch_duty


def kernels(worker):
    slots = [(i*64,100,1550,1000,i%6*60,i*19) for i in range(256)]
    field = [(i%32,i//32) for i in range(512)]
    basket = [(i,17+i,200) for i in range(1,9)]

    def batch():
        return (trade_interiors.placement_scores(slots),field_orders.rank(20,18,field),
                market_counter.line_limits(basket),
                beast_alarm.decisions([(d, hp, n, v) for d in (1, 2, 8) for hp in (1, 24, 25, 100)
                                       for n in (0, 32, 60, 100) for v in (38, 57, 100)]),
                [watch_duty.phase(m,d,d+2) for d in range(4) for m in range(1440,2880)])

    expected = batch()
    with town_batches(worker,verify=True) as check:
        assert expected == batch() and check["verified"]==8
    report = dict(verification=check)
    for native in (False,True):
        with (town_batches(worker) if native else nullcontext({})) as stats:
            times = []
            assert batch()==expected
            for _ in range(25):
                before=clock()
                result=batch()
                times.append(clock()-before)
                assert expected==result
            report['blood_us' if native else 'python_us']=round(statistics.median(times)/1000,1)
            if native:
                assert not stats['errors'] and not stats['fallback']
    return report


def replay(worker,source):
    from tools.blood_terrain.play import live_simulation
    from tools.market_fixture import load_market
    from worldseed.sim.realtime import RealtimeSimulationDriver
    from copy import deepcopy
    report={}
    checkpoints = {}
    with tempfile.TemporaryDirectory() as tmp:
        for mode in ('python','blood','verified'):
            path=Path(tmp)/(mode+'.db')
            src=sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)
            dst=sqlite3.connect(path)
            try:
                src.backup(dst)
            finally:
                src.close()
                dst.close()
            ctx=load_market(path)
            try:
                sim=ctx.sim
                driver=RealtimeSimulationDriver(sim)
                with (nullcontext({}) if mode=='python' else live_simulation(
                        sim,verify=mode=='verified',client=worker)) as stats:
                    samples=[]
                    for speed in (1,2,3):
                        driver.play(speed,now=0)
                        driver.reset_baseline(0)
                        start=sim.clock.minute
                        positions={n.uid:(n.x,n.y) for n in sim.state.npcs.values()}
                        before=clock()
                        for step in range(1,49):
                            driver.pump(now=step/8)
                        cost=(clock()-before)/1e6
                        moved=sum(positions.get(n.uid)!=(n.x,n.y) for n in sim.state.npcs.values())
                        samples.append(dict(pace=driver.multiplier,minutes=sim.clock.minute-start,
                                            elapsed_ms=round(cost,2),moved=moved))
                        state = sim.state.to_dict()
                        # The loads have different wall-clock timestamps. Compare
                        # everything else before a later pace can hide divergence.
                        state.pop("last_offline_wall_time", None)
                        if mode == "python":
                            checkpoints[speed] = deepcopy(state)
                        elif state != checkpoints[speed]:
                            before_state = checkpoints[speed]
                            diff = sorted(k for k in state.keys() | before_state.keys()
                                          if k not in state or k not in before_state or state[k] != before_state[k])
                            raise AssertionError((mode, driver.multiplier, diff))
                    report[mode]=dict(samples=samples,town=stats.get("town"))
            finally:
                ctx.db.close()
    report['equal_state']=True
    return report


if __name__ == '__main__':
    with terrain_worker(require_full=True) as worker:
        print(json.dumps(kernels(worker)),flush=True)
        if len(sys.argv)>1:
            print(json.dumps(replay(worker,Path(sys.argv[1]))))

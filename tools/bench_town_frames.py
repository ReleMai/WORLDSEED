"""Time real hidden 1080p GPU swaps on a disposable backup of a town save."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import statistics
import tempfile
import time
from unittest.mock import patch


class Finished(Exception):
    pass


def run(ctx, seconds, walk):
    import pygame as pg
    from tools.blood_terrain.play import live_simulation
    from worldseed import app
    from worldseed.ui.gpu_terminal import GpuTerminal

    sim = ctx.sim
    terminal = GpuTerminal()
    create = pg.display.set_mode

    def hidden(size, flags=0, *args, **kwargs):
        return create(size, flags | pg.HIDDEN, *args, **kwargs)

    with patch.object(pg.display, "set_mode", side_effect=hidden):
        terminal.enter()
    pg.event.clear()
    terminal._focused = True
    draw = terminal._composite
    samples = []
    phase = start = minute = changes = 0
    last = position = None

    def present(**kwargs):
        nonlocal phase, start, last, minute, changes, position
        draw(**kwargs)
        now = time.perf_counter()
        terminal._focused = True
        if not terminal._snapshot or not terminal._realtime_callback:
            return
        driver = terminal._realtime_callback.__self__
        if last is None:
            last = start = now
            return
        samples.append((now-last)*1000)
        last = now
        if sim.player_pos != position:
            changes += 1
            position = sim.player_pos
        if walk and phase:
            key = pg.K_a if int((now-start)/1.25) % 2 else pg.K_d
            if terminal._active_movement_key != key:
                terminal._held_movement.clear()
                terminal._held_movement[key] = pg.time.get_ticks()
                terminal._active_movement_key = key
        if phase == 0 and len(samples) < 32:
            return
        if phase:
            if now-start < seconds:
                return
            times = sorted(samples)
            print(json.dumps(dict(size=terminal.screen.get_size(), speed=driver.multiplier, walk=walk,
                changes=changes, minutes=sim.clock.minute-minute, frames=len(times),
                fps=round(len(times)/(now-start),2), median=round(statistics.median(times),2),
                p95=round(times[int(len(times)*.95)],2), p99=round(times[int(len(times)*.99)],2),
                worst=round(times[-1],2), over_budget=sum(t>1000/60 for t in times))),flush=True)
            # Walking intentionally returns the simulation to normal pace.
            if walk or phase == 3:
                raise Finished
        phase += 1
        driver.play(phase)
        driver.reset_baseline()
        start = last = time.perf_counter()
        minute, changes = sim.clock.minute, 0
        samples.clear()

    try:
        with live_simulation(sim), patch.object(terminal, "_composite", new=present):
            try:
                app.run_game(ctx, terminal)
            except Finished:
                pass
            else:
                raise RuntimeError("Session closed before all paces were measured")
        app._save(ctx, backup=False)
        print("Checkpoint", ctx.db.verify())
    finally:
        terminal.restore()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("save", type=Path)
    parser.add_argument("--seconds", type=float, default=20)
    parser.add_argument("--walk", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 120:
        parser.error("Use 1 to 120 seconds per pace.")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(WORLDSEED_GPU_SIZE="1920x1080", SDL_AUDIODRIVER="dummy",
                          WORLDSEED_GPU_REPORT=str(Path(tmp)/"report.json"))
        from tools.market_fixture import load_market
        path = Path(tmp)/"trial.db"
        with closing(sqlite3.connect(args.save.resolve().as_uri()+"?mode=ro",uri=True)) as src:
            with closing(sqlite3.connect(path)) as dest:
                src.backup(dest)
        ctx = load_market(path)
        try:
            run(ctx, args.seconds, args.walk)
        finally:
            ctx.db.close()


if __name__ == "__main__":
    main()

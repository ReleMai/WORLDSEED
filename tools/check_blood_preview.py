"""Exercise threaded preview creation, commands, a real checkpoint and Python reload."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir, ExitStack
import gc
import logging
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def exercise(seed, hybrid):
    from tools.bench_blood_settlements import _projection
    from tools.blood_terrain.play import live_simulation
    from tools.blood_terrain.preview import preview_startup
    from tools.market_trace import authority, position
    from tools.play_blood_preview import _first_world
    from worldseed import app
    from worldseed.sim.commands import MoveCommand, WaitCommand
    from worldseed.ui.arrival_loading import Progress
    from worldseed.world.generator import WorldGenerator

    with _first_world(seed):
        selection = app._choose_world(None)
    if not selection.path.is_relative_to(Path.cwd() / "saves"):
        raise AssertionError("test save must be inside the disposable runtime")
    backend = "blood" if hybrid else "python"
    with ExitStack() as stack:
        with ExitStack() as startup:
            if hybrid:
                status = startup.enter_context(preview_startup(retain=True))
            # Match the GPU loader's thread and SQLite handoff.
            with ThreadPoolExecutor(max_workers=1) as pool:
                started = perf_counter()
                ctx = pool.submit(app._load_context, selection, Progress()).result()
                elapsed = perf_counter() - started
            stack.callback(ctx.db.close)
            if hybrid and status.backend != "blood":
                raise AssertionError(f"preview did not use Blood: {status.reason}")
            if hybrid:
                client = status.take(ctx.sim, stack)
                if client is None:
                    raise AssertionError("missing worker handoff")
        sim = ctx.sim
        gen = ctx.world.generator
        if type(gen) is not WorldGenerator or hasattr(gen, "sample_batch") or hasattr(gen, "grid"):
            raise AssertionError("temporary startup adapter survived creation")
        result = {"initial": authority(sim), "projection": _projection(sim.settlement_physicalization)}
        for table in ("generated_hydrology_domains", "generated_surface_chunks_v2",
                      "generated_resource_chunks", "generated_regional_plans",
                      "generated_settlement_plans", "generated_route_plans",
                      "generated_local_paths", "physical_plan_deltas", "tile_deltas"):
            result[table] = sorted(tuple(row) for row in ctx.db.connection.execute(f"SELECT * FROM {table}"))
        # Later terrain reads must work with no startup hooks.
        result["later_grid"] = gen.hydrology._sample_grid(3, 3, -843, 274, 16)
        if hybrid:
            started = perf_counter()
            live = stack.enter_context(live_simulation(sim, verify=True, client=client))
            print(f"Worker handoff and live setup {(perf_counter()-started)*1000:.2f} ms")
        app._save(ctx, backup=False)
        origin = sim.player_pos
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            sim.execute(MoveCommand(ctx.player_id, dx, dy))
            if sim.player_pos != origin:
                break
        else:
            raise AssertionError("could not leave the spawn cell")
        result["move"] = authority(sim)
        before = sim.clock.minute
        sim.execute(WaitCommand(ctx.player_id, 10))
        if sim.clock.minute <= before:
            raise AssertionError("wait did not advance time")
        result["wait"] = authority(sim)
        if hybrid and not live["activity"]["verified"]:
            raise AssertionError("wait did not check NPC activation")
        checkpoint = position(sim), sim.turn, sim.clock.minute
        app._save(ctx, backup=False)

    subprocess.run([sys.executable, str(ROOT / "tools/verify_save.py"), str(selection.path)],
                   check=True, timeout=30)
    # This load deliberately runs outside preview_startup, using the stock game.
    resumed = app._load_context(app.StartSelection(selection.path, False))
    try:
        sim = resumed.sim
        if checkpoint != (position(sim), sim.turn, sim.clock.minute):
            raise AssertionError("checkpoint position, turn or clock changed")
        result["resume"] = authority(sim)
        result["resumed_projection"] = _projection(sim.settlement_physicalization)
        sim.execute(WaitCommand(resumed.player_id, 1))
        result["continued"] = authority(sim)
    finally:
        resumed.db.close()
    print(f"{backend} {elapsed:.3f}s through creation, moved from {origin}, resumed {checkpoint}", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default="worldseed")
    args = parser.parse_args()
    # Import the game only after selecting an isolated save and log directory.
    with TemporaryDirectory() as directory, chdir(directory), ExitStack() as cleanup:
        # Session diagnostics use RotatingFileHandler. Windows will not
        # release the disposable directory until those files are closed.
        cleanup.callback(logging.shutdown)
        reference = exercise(args.seed, False)
        gc.collect()
        actual = exercise(args.seed, True)
        changed = [name for name in reference if reference[name] != actual[name]]
        if changed:
            raise AssertionError(f"preview differences in {changed}")
        print("Exact match at creation, movement, wait, Python reload and continued play.")


if __name__ == "__main__":
    main()

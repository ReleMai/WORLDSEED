"""Play WORLDSEED with Blood wilderness creation, NPC decisions, schedules, resource searches and movement."""
from __future__ import annotations

import argparse
from contextlib import chdir, ExitStack
from pathlib import Path
import sys
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".blood-preview"
sys.path.insert(0, str(ROOT))


def _first_world(seed):
    from worldseed import app
    from worldseed.ui.new_world import Draft

    menu = app._choose_world
    first = True

    def choose(term):
        nonlocal first
        if first:
            first = False
            return Draft(world="Blood Preview", seed=seed).selection()
        return menu(term)

    return patch.object(app, "_choose_world", choose)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--seed", help="Start a new Pathfinder in the wilderness, then use the normal menus.")
    modes.add_argument("--continue-save", metavar="NAME.db", help="Resume an isolated preview save.")
    modes.add_argument("--smoke-main", action="store_true", help="Show the title for a bounded GPU check.")
    parser.add_argument("--frames", type=int, help="Frame count for --smoke-main.")
    parser.add_argument("--size", metavar="WIDTHxHEIGHT", help="Override window size.")
    args = parser.parse_args(argv)
    if args.seed is not None and not 1 <= len(args.seed) <= 64:
        parser.error("--seed requires 1 to 64 characters")
    if args.continue_save is not None:
        name = Path(args.continue_save)
        if name.name != args.continue_save or name.suffix.lower() != ".db":
            parser.error("--continue-save expects a preview save filename such as Blood_Preview.db")
    if args.frames is not None and (not args.smoke_main or not 1 <= args.frames <= 600):
        parser.error("--frames requires --smoke-main and a value from 1 to 600")
    gpu = ["--smoke-main"] if args.smoke_main else []
    for name, value in (("--continue-save", args.continue_save), ("--size", args.size), ("--frames", args.frames)):
        if value is not None:
            gpu.extend((name, str(value)))

    # Config, the title screen and display preferences bind the save path at
    # import time. Select the preview directory before importing any game code.
    if (RUNTIME / "saves").resolve() != RUNTIME / "saves":
        raise RuntimeError("The preview save directory must stay inside the preview runtime.")
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with chdir(RUNTIME), ExitStack() as scope:
        import run_worldseed_gpu
        from tools.blood_terrain.play import preview_gameplay
        from tools.blood_terrain.preview import preview_startup
        from worldseed.ui import startup

        if startup.DEFAULT_SAVE_DIR != Path.cwd() / "saves":
            raise RuntimeError("Start tools/play_blood_preview.py in a fresh process to isolate saves.")
        print(f"WORLDSEED Blood preview saves in {startup.DEFAULT_SAVE_DIR}", flush=True)
        def announce(line):
            print(line, flush=True)

        creation = scope.enter_context(preview_startup(report=announce, retain=True))
        scope.enter_context(preview_gameplay(report=announce, startup=creation))
        if args.seed:
            scope.enter_context(_first_world(args.seed))
        return run_worldseed_gpu.main(gpu)


if __name__ == "__main__":
    raise SystemExit(main())

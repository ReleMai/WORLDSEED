"""Check exact 1080p market frames against a saved run on the same GPU.

Each run starts with a fresh headless Python control. Capture reads the final
RGB back buffer including the HUD before each swap, so no timings are reported.
Use --base with the same closed market checkpoint for both checkouts.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, nullcontext
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SIZE = (1920, 1080)


@contextmanager
def capture_frames(term, fps):
    from worldseed.ui import gpu_terminal

    pg = term._native_pg
    screen = term._gl.screen
    if tuple(term._output_size) != SIZE or tuple(screen.size) != SIZE:
        raise RuntimeError(f"Expected 1920x1080 drawable, got {screen.size}")
    frames = []
    flip = pg.display.flip

    def swap():
        data = screen.read(viewport=(0, 0, *SIZE), components=3, alignment=1)
        if len(data) != SIZE[0] * SIZE[1] * 3:
            raise RuntimeError("Incomplete GL back buffer")
        frames.append(sha256(data).hexdigest())
        flip()

    # Only the UI clock is scripted. The real-time driver keeps the trace's
    # normal simulation timestamps and the game sees its original world clock.
    clock = SimpleNamespace(monotonic=lambda: (len(frames) + 1) / fps)
    with (patch.object(gpu_terminal, "time", clock),
          patch.object(term, "_started", 0.0),
          patch.object(pg.time, "get_ticks", lambda: round(clock.monotonic() * 1000)),
          patch.object(pg.mouse, "get_pos", lambda: (-1, -1)),
          patch.object(pg.key, "get_mods", lambda: 0),
          patch.object(pg.display, "flip", swap)):
        yield frames


def _replay(sim, frames, term=None):
    from tools.market_trace import trace

    update = sim.update_free_movement
    visible = sha256()

    def move(*args, **kwargs):
        result = update(*args, **kwargs)
        visible.update(repr(sorted(sim.visible_tiles_set)).encode())
        return result

    with patch.object(sim, "update_free_movement", move):
        report = trace(sim, 0, frames, terminal=term, observe=term is not None)
    report["visible_tiles_sha256"] = visible.hexdigest()
    return report


def record(base=None, frames=75, blood=False, *, checkout=ROOT):
    """Run one headless and one GPU replay on independent disposable copies."""
    checkout = Path(checkout).resolve()
    if not (checkout / "tools" / "bench_market.py").is_file():
        raise ValueError(f"Missing market tools under {checkout}")
    sys.path.insert(0, str(checkout))
    from tools import bench_market
    from tools.market_trace import FPS
    from worldseed import app

    if not all(Path(module.__file__).resolve().is_relative_to(checkout) for module in (bench_market, app)):
        raise RuntimeError("Run each checkout in its own Python process")
    with TemporaryDirectory(prefix="ws-render-check-") as folder:
        folder = Path(folder)
        if base is None:
            base = folder / "market.db"
            bench_market._prepare(base)
        base = Path(base).resolve(strict=True)
        with bench_market._copy(base, False) as (sim, _):
            control = _replay(sim, frames)
        with bench_market._copy(base, False) as (sim, _):
            live = nullcontext({})
            if blood:
                from tools.blood_terrain.play import live_simulation
                live = live_simulation(sim, verify=True)
            with (live as stats, bench_market._display("1920x1080", folder) as term,
                  capture_frames(term, FPS) as pixels):
                gpu = _replay(sim, frames, term)
        if any(stage.get("errors") for stage in stats.values()):
            raise RuntimeError("Blood worker reported errors")
        if blood and (not stats["view"]["batches"] or stats["view"]["verified"] != stats["view"]["batches"]):
            raise AssertionError("Incomplete native vertex comparison")
        changed = [key for key in control if control[key] != gpu[key]]
        if changed:
            raise AssertionError(f"GPU replay differs from headless Python in {changed}")
        motion = gpu["movement"]
        if not motion["advanced_minutes"] or not motion["tile_crossings"]:
            raise AssertionError(f"Missing simulation tick or tile crossing in {motion}")
        if len(pixels) != frames or len(set(pixels)) < 2 or not gpu["visible_counts_sha256"]:
            raise AssertionError("Expected exactly one changing outdoor frame per movement step")
        return dict(backend="blood" if blood else "python", display=gpu["display"],
                    replay=control, movement=motion, fps=FPS, visible_counts_sha256=gpu["visible_counts_sha256"],
                    rgb_sha256=pixels, batches={name: stage.get("batches", 0) for name, stage in stats.items()})


def compare(expected, actual):
    for key in ("display", "replay", "movement", "fps", "visible_counts_sha256"):
        if expected[key] != actual[key]:
            raise AssertionError(f"Reference mismatch in {key}")
    old, new = expected["rgb_sha256"], actual["rgb_sha256"]
    if len(old) != len(new):
        raise AssertionError(f"Expected {len(old)} frames, captured {len(new)}")
    differences = [i for i, (a, b) in enumerate(zip(old, new), start=1) if a != b]
    if differences:
        raise AssertionError(f"{len(differences)} different frames, first at frame {differences[0]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, help="existing closed market checkpoint, copied for each replay")
    parser.add_argument("--checkout", type=Path, default=ROOT, help="tree supplying game, assets and market tools")
    parser.add_argument("--frames", type=int, choices=(45, 75), default=75)
    parser.add_argument("--blood", action="store_true", help="use the live Blood adapters with verification")
    parser.add_argument("--output", type=Path, help="write frame hashes to a new JSON file")
    parser.add_argument("--compare", type=Path, help="fail if an earlier recording differs")
    args = parser.parse_args()
    if not args.compare and not args.output:
        parser.error("provide --output or --compare")
    if args.output and (args.output.suffix.lower() != ".json" or args.output.exists()):
        parser.error("--output must be a new .json file")
    reference = json.loads(args.compare.read_text("utf-8")) if args.compare else None
    report = record(args.base, args.frames, args.blood, checkout=args.checkout)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2, allow_nan=False)
            output.write("\n")
    if args.compare:
        compare(reference, report)
    verb = "Matched" if args.compare else "Recorded"
    print(f"{verb} {args.frames} 1080p frames with {report['backend']}, "
          f"{report['movement']['advanced_minutes']} minute(s), {report['movement']['tile_crossings']} crossings.")


if __name__ == "__main__":
    main()

# Blood pathfinding and 1080p rendering

For the following update, see [simulation coverage and frame times](BLOOD_SYSTEMS.md). The measurements here describe the previous preview.

The market replay reached **84.0 FPS average** on an RTX 4060 Ti. **52 of 1,440 frames missed 16.67 ms**, including one large stall at the same NPC tick in each run. The next priority is the first burst of job assignments, indoor preparation and logging plans.

Launch [RUN_WORLDSEED_BLOOD_PREVIEW.bat](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) with a rebuilt DLL. Look for **Blood gameplay** on entering the world. Wilderness starts exercise accelerated generation. A capital start uses Python generation and can exercise Blood in a populated market. Preview saves and settings are isolated under `.blood-preview/`. The regular launcher gets the same renderer improvements and keeps Python simulation. See the [full inventory](BLOOD_INVENTORY.md) for eligibility, implementation boundaries, migration priorities and expansion ideas.

## Gameplay

Measurements used Windows, an i7-14700K, RTX 4060 Ti, Python 3.14.2 and Blood 0.0.27 in release mode. The other GPU-intensive game was closed before this comparison. Both reference configurations used the actual tree at `28fc89172c7e881456b2ed765c41d5e799cb6b45` and its original renderer. The earlier Blood configuration used its own DLL.

The [benchmark](../../tools/bench_blood_frames.py) rotated three builds through three rounds, in a fresh process and on a separate copy of the same market checkpoint each time. The market started with 88 NPCs, 69 active. Each replay rendered 10 warmup and 480 measured frames, moving horizontally and reversing every half second. It crossed 17 tiles, ran five game minutes, requested 85 local paths and generated one chunk. A separate 60-minute wait followed. All runs used a 1920×1080 viewport at 36 effective pixels per tile with normal motion and no requested vsync.

The input script runs at 60 Hz regardless of frame cost. FPS is the reciprocal of measured mean wall time including input, simulation, presentation and display swap. Loading and worker startup are excluded. This measures throughput on a particular route. It cannot establish a sustained rate in every scene or on another computer.

| Median of three runs | Original Python | Earlier Blood | Updated Blood |
|---|---:|---:|---:|
| FPS | 55.05 | 56.09 | **83.99** |
| Mean frame | 18.17 ms | 17.83 ms | **11.91 ms** |
| p95 | 20.13 ms | 20.51 ms | **15.92 ms** |
| p99 | 32.33 ms | 31.54 ms | 26.82 ms |
| Worst frame per run | 560.50 ms | 433.40 ms | 432.34 ms |
| Mean simulation | 2.26 ms | 1.84 ms | 1.74 ms |
| Mean presentation | 15.81 ms | 15.98 ms | 10.14 ms |
| Mean scene capture | 2.21 ms | 2.24 ms | 1.59 ms |
| Mean command preparation | 6.51 ms | 6.55 ms | 3.22 ms |
| Mean world draw | 1.92 ms | 1.94 ms | 1.60 ms |
| One-hour wait | 1,871 ms | 1,543 ms | 1,298 ms |

Using the unrounded times, mean frame time fell **34.5%** from original Python and **33.2%** from earlier Blood. The three preview runs missed 19, 17 and 16 frame deadlines. Across the three runs Python missed 498 of 1,440 and earlier Blood missed 471. The updated preview's worst individual frame was **456.4 ms**. Its p95 was below budget in all three runs. The wait improved by **30.6%** over Python and **15.9%** over earlier Blood.

## Separating simulation from rendering

A second series of three paired 1080p runs used the updated renderer on both sides. With Python simulation it delivered **82.86 FPS** (12.068 ms) and with Blood it delivered **87.00 FPS** (11.495 ms). Blood reduced mean total frame time 4.8% in this comparison, mean simulation from 2.23 to 1.71 ms and the median worst frame from 543 to 415 ms. The p95 values were nearly identical at 13.96 and 13.93 ms. The wait fell from 1,870 to 1,277 ms. The 60 Hz trajectory, display, visible counts and states matched the original three-way run. Compare builds within each series because graphics and background load vary over time.

A separate simulation-only replay sampled movement at 30 Hz, with the same eight scripted seconds and a one-hour wait. It has different movement increments and a different state digest from the 60 Hz trace. All comparisons are within one frequency.

| Headless median of three | Original Python | Earlier Blood | Updated Blood |
|---|---:|---:|---:|
| Mean movement frame | 3.571 ms | 2.732 ms | 2.669 ms |
| p99 | 27.36 ms | 19.06 ms | 18.00 ms |
| Worst frame | 531.19 ms | 397.20 ms | 403.32 ms |
| One-hour wait | 1,805 ms | 1,460 ms | 1,233 ms |

The headless mean fell 25.3% from Python and 2.3% from earlier Blood. Its worst frame rose 1.5% from earlier Blood. The substantial visible improvement largely came from the shared renderer. The simulation benefits most during longer advances.

## Where time goes

- In the timed 1080p trace, frame 79 was slowest every time. The median new NPC tick on that frame took 409 ms, including about 64 ms of local path searches and 49 ms generating one chunk. These are nested measurements.
- A separate instrumented 130-frame replay including warmup reached the same final state before and after. It showed repeated validation of sprite commands. The number of sprite initializations fell from 59,887 to 16,113. In these instrumented traces facade backings fell from 6.29 to 1.23 ms per frame, sight-mask application from 5.46 to 0.38 ms and HUD upload preparation and drawing from 2.35 to 0.71 ms. Profiling overhead inflates these numbers. The unprofiled frame comparison above is the performance measure.
- In the new profile, 60 NPC goal/plan selections took 790 ms cumulatively. One logging plan took 301 ms, 46 interior preparations took 269 ms and an assignment pass took 209 ms. These calls can overlap. Next, batch the repeated supply and station checks and reuse prepared interior geometry where legal. Preserve the order of reservations, locks, stock transfers and job effects. Recheck frame 79 before increasing the active population.
- In separate one-hour call profiles at 30 Hz, 159 outdoor walks fell from 2.635 s in the earlier preview to 1.841 s. All 84,138 live cost checks still ran. They accounted for 1.699 s of the new total. The 1,383 indoor moves fell from 699 ms to 292 ms including the Blood adapter. Python calls to `position_clear` fell from 28,809 to 2,576.

## Implementation and authority

- [Blood outdoor routing](../../tools/blood_terrain/outdoor.blood) now handles A* corrections. [Python](../../tools/blood_terrain/outdoor.py) seeds the 81×81 window from prepared terrain, traffic and a 48-chunk estimate cache. It rechecks ordered probes against live locks, weather, occupancy, bridges and hazards. After a changed expansion, Blood replays the search with updated prices and skips the verified prefix. Unsupported queries, a 64-pass limit or a worker failure can use Python without repeating observed reads. Clearance and layout caches are keyed by revision and limited to 8,192 entries each. No permission is cached for an actor.
- In the 60 Hz replay and wait, the old preview handed 219 of 249 searches back to Python for correction. The new one completed all 249 in Blood. Nine needed another pass and all 92,068 ordered cost queries matched. The denser map increases outdoor protocol traffic from 444,314 to 2,133,558 bytes for this trace. These counts include protocol fields and exclude operating system framing. Measure that tradeoff again before increasing the search radius.
- [Blood indoor movement](../../tools/blood_terrain/interior_paths.blood) adds `ws_indoor_move_v1`. Each axis uses the original clamping, negative floor division and substeps against walls, furnishings and floor voids. The [adapter](../../tools/blood_terrain/interior_paths.py) checks the endpoint before writing actor coordinates. Python owns waypoints, portals and unsupported layouts. Rebuild old DLLs for the new symbol.
- [Scene capture](../../worldseed/presentation/live_gpu_scene.py) reuses two viewports of coordinate keys and [immutable civic props](../../worldseed/presentation/gpu_objects.py) have a 1,024-entry limit. [Projection](../../worldseed/presentation/gpu_scene_bridge.py) separates live and remembered street joins. [Building backings](../../worldseed/presentation/gpu_buildings.py) reuse validated materials and recheck authorization, viewport bounds and the current sight mask. [OpenGL preparation](../../worldseed/presentation/gl_worldspace.py) reuses binding keys and identical adjacent clips. The [HUD](../../worldseed/presentation/gl_ui_surface.py) compares exact RGBA bands, copies changed strips and refreshes fully after invalidation. All of this remains Python/OpenGL.
- No new save fields, version changes, RNG namespaces, commands, menus or visibility rules. Rendering consumes prepared data only. No changes to unvisited simulation, stock ownership or task cadence.

## World generation

The [three-seed benchmark](../../tools/bench_blood_engine.py) ran two timed pairs in opposite orders and a separate verification start per seed. The timer covers worker startup and returning the new game context. Compilation, menus, GPU setup and the extra verification run are excluded.

| Wilderness seed | Python median | Blood median | Time saved |
|---|---:|---:|---:|
| `worldseed` | 25.888 s | 5.896 s | 77.2% |
| `spawn-parity` | 18.077 s | 5.074 s | 71.9% |
| `benchmark-seed` | 13.559 s | 4.369 s | 67.8% |
| Sum of medians | **57.524 s** | **15.338 s** | **73.3%** |

That works out to 19.17 versus 5.11 seconds per seed on average, or 3.75× throughput across this sample. All 15 starts matched the Python reference for their seed, including spawn, state, positions, physical projection, placement calls and generated and delta table hashes. The three records also matched the previously recorded [engine runs](BLOOD_ENGINE.md). The [previous preview](BLOOD_SIMULATION.md) measured 15.072 seconds across these seeds in a different session. The current 15.338 seconds is slightly higher. There is no evidence that this gameplay change sped up creation further.

## Exact comparisons

The replay checks the save projection with the nondeterministic offline wall timestamp excluded, clock, turn, position, player inventory and vitals, current visibility, world revision and dirty tiles. It also compares the trajectory, movement and path counts, generated chunks, database row changes, backlog and state after the wait. Rendered runs include display settings and per-frame visible counts. The 30 Hz and 60 Hz checks each compared 65 local ticks, one hourly NPC update and the complete surface, resource, physical plan delta and tile delta tables. Verification time was excluded from measurements.

- The [1080p pixel check](../../tools/check_blood_render.py) matched all **75 of 75** final RGB buffers, including the HUD, against the original Python renderer with the same scripted visual clock. These frames cover one minute and five tile crossings. Each capture also matched its own headless Python control, including the visible tile sequence. This is a separate 30 Hz capture from the timed 60 Hz replay.
- Two fresh market copies advanced from minute 480 through 1,920 in 24 one-hour calls to `sim._advance_time(60)`. Python and verification mode matched at each hour including midnight, with no [invariant](../../tools/soak_matrix.py) errors. The worker verified 1,440 activation queries, 3,512 goal choices, 1,861 indoor routes, 16,847 indoor actor movements, 2,680 outdoor routes and the order of 1,474,459 outdoor probes. Ten outdoor searches needed a native correction, with a maximum of five passes. No worker errors or unsupported-case fallbacks occurred in this run.
- The [threaded preview check](../../tools/check_blood_preview.py) matched creation, movement, a ten-minute wait, a Python reload and continued play. Both disposable saves passed verification. The preview reused the creation worker, with a measured 0.41 ms handoff and hook setup in that check.
- A separate 1080p launcher smoke test created a wilderness world, displayed gameplay with a live worker, closed to a checkpoint and displayed the same location after resuming. Both exits released the worker. This checked session lifetime. The market replay exercised the simulation kernels.

### Development validation

- Blood check, all 47 Blood tests and the release DLL build passed. The build tool reused cached results for unchanged native cases.
- Python compilation, 148 hybrid tests with local libraries and 239 simulation and integration tests passed. With the DLLs hidden, 98 passed and 50 native-only cases skipped. The rendering group passed 158 tests and skipped six optional EGL checks on Windows. Native Windows OpenGL was exercised separately.
- [Outdoor tests](../../tests/test_blood_outdoor.py) cover ordered reads, changed costs, actor keys, live structures, wrong cost slots and worker failure during a correction. [Indoor tests](../../tests/test_blood_indoor_movement.py) cover obstacles, negative steps and invalid responses. [Capture](../../tests/test_scene_capture_reuse.py), [projection](../../tests/test_projection_reuse.py) and [HUD](../../tests/test_hud_uploads.py) tests cover sight changes, neighborhood edits, camera movement, memory boundaries and texture invalidation.
- A one-seed, 120-day stock Python smoke soak reported no invariant errors. The three new renderer modules join an existing Linux GPU check. The hybrid checks already discover the new movement tests. No additional CI jobs or release runs are required for this development comparison. Full release hardening and long soaks remain separate.

## Reproduce

Use the [Windows build steps](BLOOD_TERRAIN.md#reproduce-on-windows) on the current checkout. The DLL tested here has SHA-256 `edc33da47f00b9eb20ffe3dc6ae6e57482751b60cf41f56fc8b594b6e7d8b982`. Keep the library, saves and reports local. To compare with the prior renderer, use a trusted snapshot of `28fc891` at `.task-work/paired-base` with its own matching DLL built there. Omit `--reference .task-work/paired-base` for a two-way comparison on the updated renderer. Use fresh output paths in an empty working directory under `logs` for each experiment.

```powershell
foreach ($seed in 'worldseed','spawn-parity','benchmark-seed') {
    python -u tools/run_ci_check.py --name "world-$seed" --timeout 385 -- python -u tools/bench_blood_engine.py --seed $seed --paired --rounds 2 --verify --output "logs/world-$seed.json"
    if ($LASTEXITCODE) { throw 'World creation failed' }
}
New-Item -ItemType Directory -Path logs/path-check -ErrorAction Stop
python -u tools/run_ci_check.py --name fixture --timeout 120 -- python -c "from pathlib import Path; from tools.bench_market import _prepare; _prepare(Path('logs/path-check/base.db').resolve())"
if ($LASTEXITCODE) { throw 'Market setup failed' }
python -u tools/run_ci_check.py --name frames --timeout 390 -- python -u tools/bench_blood_frames.py --reference .task-work/paired-base --base logs/path-check/base.db --hz 60 --rounds 3 --verify --output logs/path-check/frames.json
python -u tools/run_ci_check.py --name simulation --timeout 200 -- python -u tools/bench_blood_frames.py --reference .task-work/paired-base --base logs/path-check/base.db --hz 30 --rounds 3 --display simulation --verify --output logs/path-check/sim.json
python -u tools/run_ci_check.py --name original --timeout 65 -- python -u tools/check_blood_render.py --checkout .task-work/paired-base --base logs/path-check/base.db --output logs/path-check/reference.json
if ($LASTEXITCODE) { throw 'Reference capture failed' }
python -u tools/run_ci_check.py --name pixels --timeout 65 -- python -u tools/check_blood_render.py --base logs/path-check/base.db --blood --compare logs/path-check/reference.json --output logs/path-check/current.json
python -u tools/run_ci_check.py --name save --timeout 150 -- python -u tools/check_blood_preview.py --seed worldseed
```

Run pixel comparisons on the same driver, screen configuration and GPU. Frame capture reads the back buffer before swap and deliberately excludes timing. Cross-device pixel equality is untested. Use [the gameplay profiling commands](BLOOD_SIMULATION.md#reproduce) for headless call profiles. The older `previous` mode inside `bench_blood_play.py` represents an earlier subset of systems. Use the separate source snapshot and `bench_blood_frames.py` for the comparisons above.

# Blood NPC execution and frame deadlines

The [Windows preview](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) combines compiled Blood routines with Python game state. The regular launcher runs Python. See the [system inventory](BLOOD_INVENTORY.md) for each entry point and the [previous market measurements](BLOOD_SYSTEMS.md) for the baseline at `8030046`.

## What moved in this update

1. **NPC execution.** [Blood](../../tools/blood_terrain/execution.blood) follows four indoor waypoints per resident, with a one-tile budget, exact integer square root, signed floor division and sliding collision. One worker keeps at most 128 floor records of 256 rectangles each. One request handles up to 512 residents. [Decisions](../../tools/blood_terrain/decisions.blood) now combine goal scoring with routine deadlines for up to 4,096 actors per tick. The adapter passes the current fixed tick even inside an hour-long wait. Existing saved completions win.
2. **Simultaneous outdoor routes and collision.** [Grouped A*](../../tools/blood_terrain/outdoor_group.py) predicts up to 24 short outstanding trips. A route is usable only for its exact start, destination and stopping radius. The live search checks every first visit in order. Changed costs trigger correction after the current expansion, before a different cell could be expanded. New tasks, queued actors and long trips can use individual Blood searches. [Spatial batches](../../tools/blood_terrain/spatial.blood) prepare dry and wet movement costs on up to nine resident surface chunks per call. At most 24 chunks stay cached. Door permissions, live blockers, damage, depletion, crossings and cache order remain live.
3. **Worker traffic.** The worker receives changed floor geometry and small numeric movement records. Python applies results only at the original actor's turn after checking current position, route and geometry. A changed floor or task discards the forecast. New routes take the existing single-move path. Production checks reject malformed deadlines and motion through thin walls. In comparison mode the original Python walker runs on a detached actor. No live NPC is advanced twice.
4. **Entry and first shift.** The DLL worker no longer imports the Python world generator on startup. Prepared logging camps share a terrain survey, nearby channel tests skip distant segments, and furnishing, storage and job assignment reuse local calculations. The shared worldspace adapter can reuse up to eight immutable visibility windows. The key includes exact sight, discovery, bounds and elevation. Mutable visibility sources are read each time.
5. **Population checks.** The new [crowd benchmark](../../tools/bench_blood_crowds.py) stages deterministic nine-cell trips on disposable copies. The town population stays fixed. More individuals are simulated locally. Untimed comparisons check every fixed tick, frame of exterior motion, ordered cost probe and outdoor route before measuring fresh runs.

Python owns the ledger, position commits, activity reservations, goods transfers, portal transitions, RNG, clock and saves. No release package, new controls, migration, persistent field, content ID, random namespace or generation version. The new export is `ws_execution_v1`. Rebuild the whole worker DLL together with the Python adapters. Ineligible games retain the Python path.

## Generation

Windows 11, Intel Core i7-14700K, GeForce RTX 4060 Ti, Python 3.14.2 and Blood 0.0.27 x86-64 release. Two alternating full wilderness starts per arm and seed, then an untimed verification start. These times include worker startup and exclude post-load preparations for interactive play.

| Seed | Python | Hybrid | Time saved |
|---|---:|---:|---:|
| `worldseed` | 26.05 s | 5.85 s | 77.6% |
| `spawn-parity` | 18.27 s | 5.08 s | 72.2% |
| `benchmark-seed` | 13.56 s | 4.39 s | 67.7% |
| Sum of unrounded medians | 57.87 s | 15.31 s | 73.5% |

The previous preview totaled 15.39 s. This difference is small relative to run variation. All three outputs matched Python and the previous recordings, including spawn, save projection, generated and delta rows, projected cells and chunk trace. The first two timed pairs preceded the final grouped outdoor search build. Their generation code was unchanged and both seeds were verified again against the final DLL.

## Market replay

The three-way comparison ran in fresh processes on copies of the same market save with 88 NPCs, 69 in Tier A. Each arm ran three times, rotating the order, with ten warmup frames and 480 measured frames of 60 Hz input at 1920×1080. The Python and previous preview arms used `8030046` and its corresponding library for the latter. The new arm used the updated checkout. Timing includes simulation, command preparation, drawing and display swap. The input clock is scripted, with no dropped work or frame cap. Loading, worker setup, the separate one-hour wait and verification are timed separately. The table uses medians except where totals are specified.

| Measure | Python | Previous preview | Current preview |
|---|---:|---:|---:|
| Average FPS | 82.42 | 90.84 | 95.46 |
| Mean frame, ms | 12.13 | 11.01 | 10.48 |
| p95, ms | 14.74 | 14.35 | 14.24 |
| p99, ms | 29.12 | 24.97 | 22.97 |
| Worst frame, ms | 528.25 | 153.56 | 123.47 |
| First NPC tick, ms | 505.09 | 129.66 | 100.37 |
| Median later NPC tick, ms | 24.47 | 11.99 | 10.07 |
| Mean simulation, ms | 2.21 | 1.14 | 1.04 |
| Mean presentation, ms | 9.90 | 9.85 | 9.42 |
| Mean frame crossing a game minute, ms | 140.28 | 53.04 | 45.06 |
| Mean ordinary frame, ms | 10.78 | 10.57 | 10.11 |
| Frames over 16.67 ms out of 1,440 | 41 | 46 | 36 |
| Of those, frames crossing a game minute | 15 | 15 | 15 |
| Frames over 33.3 ms | 12 | 7 | 3 |
| Frames over 50 ms | 6 | 3 | 3 |
| One-hour wait, ms | 1,910.60 | 899.65 | 675.30 |
| Worker and preparation, ms | n/a | 509.33 | 422.29 |

Compared with the previous preview, the median first NPC tick fell 22.6%, the median worst frame fell 19.6% and the one-hour wait fell 24.9%. Entry saved 87 ms, a 17.1% improvement. The slowest individual frame of all three new runs was 123.83 ms. The original 409 ms stall did not recur on this standard market script. All 15 short-run minute boundaries were still late. These measurements include the shared Python optimizations and crossing costs between processes. They do not isolate the speed of the Blood language.

A separate simulation-only comparison used 240 frames of 30 Hz input, three rotating rounds and no renderer. Mean step cost fell from 3.42 ms in Python and 1.47 ms in the previous preview to 1.33 ms here. The median worst step fell from 502.87 ms and 133.68 ms to 103.82 ms respectively. The input frequency changes step lengths. Do not compare individual trajectories between 30 Hz and 60 Hz.

## Longer check at 1080p

One current Python and hybrid pair used 3,600 measured frames of 60 Hz input, 121 tile crossings, 40 game minutes, 175 outdoor paths and 37,988 candidate cost probes. The script represents one minute of input. The renderer ran uncapped.

| Measure | Python | Current preview |
|---|---:|---:|
| Average FPS | 93.24 | 96.56 |
| Mean frame, ms | 10.73 | 10.36 |
| p95, ms | 14.27 | 13.51 |
| p99, ms | 23.89 | 19.48 |
| Worst frame, ms | 483.98 | 121.95 |
| First NPC tick, ms | 461.26 | 98.77 |
| Median later NPC tick, ms | 20.21 | 6.81 |
| Mean simulation, ms | 1.06 | 0.70 |
| Mean presentation, ms | 9.65 | 9.64 |
| Mean frame crossing a game minute, ms | 44.36 | 22.94 |
| Mean ordinary frame, ms | 10.35 | 10.21 |
| Frames over 16.67 ms out of 3,600 | 98 | 85 |
| Of those, frames crossing a game minute | 40 | 31 |
| Frames over 33.3 ms | 20 | 2 |
| Frames over 50 ms | 3 | 1 |

**60 FPS was not sustained.** The hybrid preview missed 85 of 3,600 deadlines (2.36%). Nine of the 40 minute-boundary frames were on time, up from zero in the [previous run](BLOOD_SYSTEMS.md#longer-1080p-run). Another 54 late frames occurred outside minute boundaries. Tile-crossing frames averaged 16.76 ms with p95 of 18.54 ms. That overlaps other categories. It does not attribute all 54 misses to movement.

- At frame 79, 98.77 ms went to the first NPC tick, including 21.90 ms of path search. Presentation took 19.80 ms, including 9.34 ms of GPU command preparation. The first group needed 60 goals, 45 walks, 42 interior preparations, 10 profession plans and one town-wide labor reservation pass in the instrumented checkpoint. Profiling also identified workshop access, the logging search and household inventory placement. Timed runs exclude call profiling.
- The slowest later minute at frame 2,689 took 34.08 ms, including 20.41 ms for NPCs and 10.89 ms for presentation. Moving the remaining A* time of 3.56 ms off this frame alone would leave it well above budget.
- During movement, 38 indoor groups applied 833 routes and handled 899 individual displacements. Only four outdoor searches used grouped results. Most short trips are created during the tick and many goals depend on earlier actors. Sixty-hertz motion, reservations and earlier actions still have to be respected. The speed gain cannot be credited entirely to batched A*.

## Crowd stress at 1080p

Each density has one measured pair of 120 frames with ten warmup frames and a 30 Hz input clock. The rates come from measured wall time with rendering. These are short stress samples, particularly sensitive to first-shift cost. Peak movers means the largest number of outdoor NPCs whose interpolated positions changed within a measured frame. Residents who are indoors, idle or outside the viewport need not be moving or visible. The synthetic trips provide a repeatable load. They do not establish a safe population cap.

| Tier A | Peak movers | A* calls | Python FPS | Hybrid FPS | Hybrid ordinary, ms | Slowest NPC tick, ms | Worst hybrid frame, ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| 69 | 42 | 60 | 65.73 | 88.91 | 10.22 | 93.52 | 112.44 |
| 133 | 106 | 145 | 51.51 | 67.98 | 13.20 | 127.04 | 157.72 |
| 197 | 170 | 227 | 46.97 | 59.47 | 14.57 | 194.37 | 229.21 |
| 325 | 298 | 399 | 35.68 | 49.12 | 16.36 | 343.33 | 378.51 |
| 453 | 419 | 545 | 29.17 | 42.77 | 17.84 | 483.33 | 521.75 |

With 64 extra walkers the preview averaged 67.98 FPS, with p95 at 19.77 ms. The next sample, 128 extra walkers, fell to 59.47 FPS. With 384 added, 383 moved and one did not change position during the script. The visible count digest matched for each pair. The busiest test reached 419 simultaneous outdoor movers. Its worst frame was 521.75 ms, including 483.33 ms for the NPC tick. That tick contained 263.86 ms of local path search. Its 545 searches over the whole run used 111,983 ordered probes. Only 43 searches consumed a group prediction. Even frames without a game-minute boundary averaged 17.84 ms at this density.

Large simultaneous departures can still produce stalls above 409 ms. The original market shift and this artificial crowd are different workloads. Additional exact actors also cost time between ticks. Measure interpolation, collision queries and presentation before raising the active radius.

## Exactness and safety

The comparison scope is the following set of replays and tests. Unobserved seeds, rare events, mods and all possible player actions have no general proof of parity.

- The timed market arms matched initial and final authority, movement, visible counts, trajectory, paths and probe counts, generated chunks, row changes and the state after a separate one-hour wait. The authority digest includes the clock, player inventory, vitals, current sight, pending tile edits and save projection. It excludes the wall-time stamp assigned at open. Untimed replays matched 70 tick, decision and database checkpoints in each short configuration and 105 in the longer one.
- The full-day replays used Python hash seeds 42 and 370 and included midnight. The initial state, 24 hourly digests and four generated or delta tables matched Python and the previous build. At minute 1,920 the final digest was `d2a340d22384fe0a435e1c0491e4f5420a035ea499183a89ebe452ea3108aa48`. Verification used 1,266 grouped indoor calls and 1,247 single moves for 16,847 displacements. The previous version used 16,847 individual calls. There were 59 floor uploads and 7,811 reuses. At execution, 157 changed routes were discarded and checked live. Blood grouped 3,028 of 3,512 goal selections. The two runs consumed 43,268 and 43,267 prepared routine deadlines respectively. The difference in reuse count is unexplained. All recorded state and table digests agreed. All 2,680 outdoor searches matched, including 1,474,459 ordered probes. No worker errors or reported Python fallback in that trace.
- A first full-day comparison had identical state but poor prediction reuse. Bulk waits advance the clock to the endpoint before dispatching intermediate tick minutes. Passing the actual tick minute and restricting outdoor forecasts to short, unqueued routes cut estimated path packet traffic from 118.44 MB to 24.00 MB for that day. The old ungrouped preview used 23.86 MB. The big reduction in worker requests came from indoor execution and goal selection.
- A fixed-phase GPU check matched 75 full 1080p RGB captures and checked native vertex bytes against Python on this driver. Performance runs did not read back pixels. A disposable GPU preview created, rendered, saved and reopened a world with one worker. The separate Python reload and save integrity checks passed. No player saves were used.
- The compiler checked the package and passed 76 Blood tests, including cached passes. Python compilation, 230 Blood integration and protocol cases with the DLL, a DLL-free pass with native-only cases skipped, 330 simulation and interior regressions, 36 worldspace and scene tests, and a one-seed 120-day stock Python smoke soak passed. The new cases include redirected targets, waiting across tick boundaries, changed furniture, stale routes, repeated corners, negative steps, invalid budgets, invalid deadlines, blocked movement, floor eviction and crowd staging. This is a development gate. Full release, long-duration and cross-platform testing remain open.

## Where to stop converting

**Build new content within the existing active population now.** A good first project would deepen the existing blacksmith supply chain. Blood can evaluate scarce ore, fuel, labor and workshop time together and propose a ranked set of orders. The game can reserve existing goods and stations, move real inventory and record the result once. Compare quantities, payments, workers and replay order against a small Python reference. Additional weather-driven yields, migration and trade alternatives can follow at hourly or daily cadence.

**Keep population limits unchanged for now.** Before raising them, test the same density across several markets, new and resumed games, rain, a shift, an hour boundary and midnight. Set a strict 16.67 ms wall-time deadline at 1080p and inspect every miss alongside p99, the slowest minute, ordinary frames and total throughput. A proposed internal split is 5 ms simulation, 10 ms presentation and 1.67 ms margin. This proposed budget still needs testing.

The next substantial port would keep one ordered group of local jobs, route requests and reservation outcomes in the worker. Start with the first shift. The hard part is reconciling conflicts, interrupted work, storage access and earlier actions affecting later ones. Feed it versioned numeric inputs and return a checked list of effects for one authoritative commit. Prove equivalence on contention, interruptions, legacy saves and complete days. Keep GPU command preparation and tile-crossing spikes in the same budget.

A complete port would also need replacements for the Python object model, scheduling and RNG orchestration, other origins, mods, SQLite serialization and migrations, commands, UI, input, audio, graphics integration, diagnostics and packaging. This build demonstrates bounded numerical simulation in Blood on Windows. It does not establish a standalone game runtime or cross-platform support. The hybrid boundary is useful as long as larger native operations save time after transfer and validation.

## Reproduce

Follow the [Windows build instructions](BLOOD_TERRAIN.md#reproduce-on-windows). The final release DLL used here had SHA-256 `ba7f82a7a21632a7fc1b0d9e1080320079a447d53d70d6bcb624c4d7f7e03c79`. Use a trusted checkout of `8030046` with its own DLL at `.task-work/shift-base` for the previous preview. Omit the reference option for a current Python/preview pair. Use a fresh output directory.

```powershell
$folder = (New-Item -ItemType Directory -Path logs/shift-check -ErrorAction Stop).FullName
foreach ($seed in 'worldseed','spawn-parity','benchmark-seed') {
    python -u tools/run_ci_check.py --name "world-$seed" --timeout 385 -- python -u tools/bench_blood_engine.py --seed $seed --paired --rounds 2 --verify --output "$folder/$seed.json"
    if ($LASTEXITCODE) { throw 'World creation failed' }
}
python -u tools/run_ci_check.py --name fixture --timeout 120 -- python -c "from pathlib import Path; from tools.bench_market import _prepare; _prepare(Path('logs/shift-check/base.db').resolve())"
if ($LASTEXITCODE) { throw 'Market setup failed' }
python -u tools/run_ci_check.py --name frames --timeout 390 -- python -u tools/bench_blood_frames.py --base "$folder/base.db" --reference .task-work/shift-base --hz 60 --rounds 3 --verify --output "$folder/frames.json"
python -u tools/run_ci_check.py --name headless --timeout 390 -- python -u tools/bench_blood_frames.py --base "$folder/base.db" --reference .task-work/shift-base --display simulation --hz 30 --rounds 3 --verify --output "$folder/headless.json"
python -u tools/run_ci_check.py --name long --timeout 390 -- python -u tools/bench_blood_frames.py --base "$folder/base.db" --seconds 60 --rounds 1 --verify --output "$folder/long.json"
python -u tools/run_ci_check.py --name crowd --timeout 290 -- python -u tools/bench_blood_crowds.py --base "$folder/base.db" --counts 0 64 128 256 384 --frames 120 --rounds 1 --gpu 1920x1080 --output "$folder/crowd.json"
python -u tools/run_ci_check.py --name day --timeout 210 -- python -u tools/check_blood_day.py --base "$folder/base.db" --output "$folder/day.json"
python -u tools/run_ci_check.py --name original --timeout 65 -- python -u tools/check_blood_render.py --checkout .task-work/shift-base --base "$folder/base.db" --output "$folder/reference.json"
python -u tools/run_ci_check.py --name pixels --timeout 65 -- python -u tools/check_blood_render.py --blood --base "$folder/base.db" --compare "$folder/reference.json" --output "$folder/current.json"
python -u tools/run_ci_check.py --name save --timeout 150 -- python -u tools/check_blood_preview.py --seed worldseed
```

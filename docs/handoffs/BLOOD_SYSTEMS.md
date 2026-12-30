# Blood simulation coverage and frame times

**The 409 ms NPC spike is much smaller, but the game still misses some 60 FPS deadlines.** The three-run 1080p comparison measured 92.95 FPS and a 125.89 ms first NPC tick. The longer replay missed 88 of 3,600 frame deadlines.

Windows development preview on top of `278c8ce`. Run [RUN_WORLDSEED_BLOOD_PREVIEW.bat](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) with the current DLL. A wilderness start exercises hybrid creation. A capital start is useful for testing crowds. The [inventory](BLOOD_INVENTORY.md) identifies all 27 exports and the code that owns each decision. The normal player launcher still runs Python.

## What changed

- [Labor](../../tools/blood_terrain/labor.py) sends job offers, materials, representative assignments, crews and prices to Blood. The preview can prepare one local town's material checks on entry. It compares the town, day, inventory, skills, equipment, budgets and contents of home and workshop storage again before use.
- [Spatial queries](../../tools/blood_terrain/spatial.py) derive local collision and clearance masks from 18×18 cells, with a border for gate and apron decisions. The cache keeps at most 96 resulting 16×16 layouts. Dirty buildings, hazards, actor-specific doors, crossings, homesteads and indoor fixtures still require live checks. Unknown surface chunks stay unknown.
- [Room preparation](../../tools/blood_terrain/preparation.py) stages up to 48 local building layouts. It checks plan contents, door ownership, storage and occupancy before reusing one. [Approach routes](../../tools/blood_terrain/interior_paths.py) require identical endpoints, dimensions, actor radius and collision geometry. No inventory transfer or job reservation is committed during setup.
- [Forestry](../../tools/blood_terrain/forestry.py) projects terrain around up to two active logging camps with prepared drainage. The regular world loader decides whether stored terrain, deltas or generated base chunks apply. Claims, harvest and regrowth remain live.
- [Nature](../../tools/blood_terrain/nature.blood) covers 16 operations including connected drainage, regional planning, sparse routes, weather, crops, fire, fluids, ecology, wildlife and discovery geometry. [Society](../../tools/blood_terrain/society.blood) covers 22 operations including combat, metabolism, population, factions, disease, building, crafting, law, social effects and history.
- [Vertex preparation](../../tools/blood_terrain/view.blood) accepts up to 8,192 already authorized sprite rectangles per upload. Blood returns the positions and UVs of both triangles. The graphics thread retains OpenGL and the UI.
- The shared Python engine exposes calculation boundaries used by these adapters and serves as the reference. It retains state, RNG, versions, simulation order and save ownership. No new persistent fields, schema, random namespaces or gameplay controls. New surplus deposit tasks use stable item ordering, as detailed below. A worker failure during initial negotiation selects Python before play. An adapter that cannot complete a supported calculation falls back before applying that result. No command is retried.

## World generation

Two alternating Python and hybrid starts per seed plus a separate verification start. These are full startup medians, including worker launch. The isolated post-load gameplay setup is measured separately. All three matched both Python and the previous build's results, including spawn, state digest, generated and delta tables, projected cells, active settlements and chunk trace. All 470 additional nature batches in the verification starts matched, with no fallback or errors.

| Wilderness seed | Python | Previous preview¹ | Current preview | Time saved vs Python |
|---|---:|---:|---:|---:|
| `worldseed` | 25.41 s | 5.90 s | 5.77 s | 77.3% |
| `spawn-parity` | 18.39 s | 5.07 s | 5.23 s | 71.6% |
| `benchmark-seed` | 13.62 s | 4.37 s | 4.39 s | 67.7% |
| Sum of medians | 57.42 s | 15.34 s | 15.39 s | **73.2%** |

¹ The previous world timings come from the [earlier measurement](BLOOD_PATH_RENDER.md) on this machine. The 0.3% difference is too small to claim a further end-to-end gain. For one pre-sampled 144×144 connected drainage window, five alternating solves gave 94.0 ms in Python and 7.6 ms using Blood including transfer and reconstruction. Sampling, persistence and worker launch were outside that individual measurement.

## Gameplay

Windows 11, Intel Core i7-14700K, GeForce RTX 4060 Ti, Python 3.14.2 and Blood 0.0.27 x86-64 release. The [frame benchmark](../../tools/bench_blood_frames.py) uses fresh processes on disposable copies of one closed market checkpoint. It warms up for ten frames, reverses direction every half second of script time and issues a separate one-hour wait. No simulation work is skipped when a frame is late. The script clock controls input. FPS comes from real wall time including simulation, presentation and display swap. A 60 Hz script does not cap rendering. Loading, worker preparation, waiting and verification are outside the frame timer.

### Market with 88 NPCs and 69 locally active

Three rotated rounds, 480 measured frames per round at 1920×1080 on the same market, with the same renderer introduced at `278c8ce`. The Python and previous-preview columns use that checkout and its matching DLL where applicable. The new preview uses the current tree. Times are medians of the three runs.

| Measurement | Python | Previous preview | Current preview |
|---|---:|---:|---:|
| Average FPS | 83.69 | 88.41 | **92.95** |
| Mean frame | 11.95 ms | 11.31 ms | 10.76 ms |
| p95 | 14.34 ms | 13.79 ms | 13.78 ms |
| p99 | 26.70 ms | 26.09 ms | 23.66 ms |
| Worst frame | 533.55 ms | 417.39 ms | 148.71 ms |
| First NPC tick within that frame | 511.48 ms | 393.87 ms | 125.89 ms |
| Mean simulation | 2.19 ms | 1.68 ms | 1.09 ms |
| Mean presentation | 9.74 ms | 9.63 ms | 9.65 ms |
| Over 16.67 ms across 1,440 frames | 42 | 33 | **31** |
| One-hour wait | 1,927 ms | 1,265 ms | 913 ms |
| Worker and preparation on entry | — | 264 ms | 501 ms |

Frame 79 remains the slowest. Its NPC tick previously took [409 ms](BLOOD_PATH_RENDER.md) in a different run. Against the fresh previous-preview baseline, the tick fell **68%** and the full worst frame fell **64%**. The slowest current individual frame was 150.7 ms. The three current runs missed 11, 9 and 11 deadlines. Even the second minute tick still took about 34 ms with presentation in the first run. Average frame rate clears 60 FPS. Sustained 60 FPS requires more work.

The 30 Hz simulation-only control ran 240 measured frames with the same scripted duration. Its movement steps differ from the 60 Hz script. Mean frame time was 3.50 ms for Python, 2.61 ms for the previous preview and 1.46 ms here. The median worst frame was 518, 393 and 131 ms respectively. The current preview saved 58% of mean simulation-only time versus Python and 44% versus the previous preview.

### What the timings mean

The first active group of 60 residents needs new plans at the same instant. Labor reservations, home and workplace setup, logging and walking compete for that frame. Local path search fell from 61.7 to 32.6 ms and one cold chunk request from 47.6 ms to 0.01 ms in the paired runs. These durations are inside the NPC tick. The stock loader could accept a prepared base chunk. The generation work still occurred during setup.

In the first five game minutes the preview reused 25 of 40 prepared buildings and 48 indoor approaches, plus 307 sparse logging terrain reads. The entire replay and subsequent wait used 919 material checks and 1,066 price quotes. The 237 ms increase in worker setup accounts for most of the first-frame saving. Mean presentation stayed about the same as the previous preview. Measurement covers mixed Python and Blood execution, including changes to Python indexing and caching.

### Longer 1080p run

One paired run with the current renderer and Python reference, then with Blood. Each executed 3,600 measured frames, 60 seconds of scripted input, 121 tile crossings, 40 game minutes and 175 path requests. Both made 37,988 candidate cost queries.

| Metric | Python | Blood preview |
|---|---:|---:|
| Average FPS | 91.12 | **94.92** |
| Mean frame | 10.97 ms | 10.54 ms |
| p95 | 12.37 ms | 12.25 ms |
| p99 | 23.62 ms | 18.87 ms |
| Worst frame | 513.48 ms | 151.35 ms |
| Above 16.67 ms | 96 | 88 |
| Above 33.3 ms | 21 | 3 |
| Above 50 ms | 3 | 1 |
| Average frame with a game-minute boundary | 46.41 ms | 26.41 ms |
| Average frame without a game-minute boundary | 10.58 ms | 10.36 ms |

All 40 game-minute frames ran late. Another 48 ordinary frames missed budget. The next-slowest game minute after the first was 40.56 ms at frame 2,689. Future changes should target the repeated tick and the first shift separately. Presentation alone averaged 9.79 ms over the complete replay, leaving roughly 6.9 ms for everything else. There is no evidence yet that raising the active population or making hourly effects more frequent is safe.

## Verification and limitations

- The eight-second replays matched the earlier reference recordings at their respective frequencies, including the visible actor digest, final authority, trajectory, path counts, generated chunks, database changes and one-hour wait. Each untimed comparison matched 70 checkpoints. The long pair matched 105 checkpoints and all 3,610 native mesh uploads including warmup completed without worker errors. The gameplay digest excludes the wall-clock timestamp set at open.
- A separate fixed-phase capture matched all 75 full 1080p RGB frames against a recording from before the renderer changes. It checked every native vertex buffer against Python before upload. This is a bounded visual comparison on one driver. The longer timed run records visible counts and state, without reading back each frame.
- [Full-day check](../../tools/check_blood_day.py) compared the initial state, all 24 hourly authority digests through midnight and four generated or delta tables. Runs with `PYTHONHASHSEED=42` and `370` agreed across both Python and Blood. Each preview run recorded 29,842 batches, 1,509,051 spatial step comparisons, zero worker errors and zero fallbacks. All hourly invariants passed. The final authority digest was `d2a340d22384fe0a435e1c0491e4f5420a035ea499183a89ebe452ea3108aa48`.
- A previous recording disagreed with one fresh process at hour five. Replaying the old checkout at both hash seeds isolated exactly two swapped list entries in one smith's queued surplus deposit. The old code passed a set to the task builder. The shared Python planner now sorts those IDs before creating a new task. Existing saved tasks remain untouched. The resulting full day matches the earlier recording, including the sorted order. Old processes that had chosen the other order will differ on that list.
- The actual GPU preview created, rendered, saved on close and reopened a disposable world with one live worker. No existing player save participated.
- The test matrix samples specific seeds, physical layouts, commands and system inputs. A market replay does not exercise every type of injury, law, disaster or conflict. Direct tests cover those branches. Unsupported versions, oversized buffers and exceptional inputs can still take Python paths.
- The next performance work is to batch live route checks and NPC execution together, with one deterministic ordering of actor moves and reservations. Recheck the first shift, subsequent game-minute deadlines, entry time and 1080p output before increasing the simulation budget.

### Development checks

The Blood compiler checked the package and passed 72 tests, including cached passes. Python compilation, 200 Blood integration and protocol tests with the local DLL on both Python 3.14 and 3.13, 245 movement, profession, economy, interior and rendering regressions and a 120-day stock Python smoke soak passed. The DLL-free run skipped native-only cases. Focused tests also exercised regional routes, discovery, combat, health, migration, law, dialogue and historical compaction. The release suite and century soak were outside this development gate.

The short three-way measurements preceded a stricter rejected-job check. A subsequent 1080p pair still matched all 70 checkpoints. The full-day comparisons include the later stable-order fix. An instrumented run of the first shift found 45 outdoor walks, 7,144 walk-cost queries, 42 requests to prepare interiors, 10 work plans and one town labor reservation pass. Call-profile durations include tracing overhead and should not replace the uninstrumented frame measurements.

Earlier runs under concurrent test load produced two intermittent Python exceptions in unchanged settlement planning. A 3.14 run stopped on the cardinal-direction tuple in `_path` and a 3.13 run stopped in a set comprehension in `_rect`. The same building suite passed in isolation on both `278c8ce` and this checkout. A separate early salvage verification raised a non-repeating Python `TypeError`. No cause was established. Keep the isolated worker and repeat these cases during release hardening.

## Reproduce

Follow the [Windows DLL build instructions](BLOOD_TERRAIN.md#reproduce-on-windows) first. The DLL used here had SHA-256 `2a8a0da4a598d9b33e74c1926b2b312be06dc0a205c87919cea18db99eaebc0c`. Build a trusted copy of `278c8ce` and its own DLL at `.task-work/phase-full-base` to include the previous preview. Omit the reference option for a Python and Blood pair on the current tree. Use a new output directory for each pass.

```powershell
$folder = (New-Item -ItemType Directory -Path logs/simulation-check -ErrorAction Stop).FullName
foreach ($seed in 'worldseed','spawn-parity','benchmark-seed') {
    python -u tools/run_ci_check.py --name "world-$seed" --timeout 385 -- python -u tools/bench_blood_engine.py --seed $seed --paired --rounds 2 --verify --output "$folder/$seed.json"
    if ($LASTEXITCODE) { throw 'World creation failed' }
}
python -u tools/run_ci_check.py --name fixture --timeout 120 -- python -c "from pathlib import Path; from tools.bench_market import _prepare; _prepare(Path('logs/simulation-check/base.db').resolve())"
if ($LASTEXITCODE) { throw 'Market setup failed' }
python -u tools/run_ci_check.py --name frames --timeout 390 -- python -u tools/bench_blood_frames.py --base "$folder/base.db" --reference .task-work/phase-full-base --hz 60 --rounds 3 --verify --output "$folder/frames.json"
python -u tools/run_ci_check.py --name headless --timeout 240 -- python -u tools/bench_blood_frames.py --base "$folder/base.db" --reference .task-work/phase-full-base --display simulation --hz 30 --rounds 3 --verify --output "$folder/headless.json"
python -u tools/run_ci_check.py --name longer --timeout 390 -- python -u tools/bench_blood_frames.py --base "$folder/base.db" --seconds 60 --rounds 1 --verify --output "$folder/minute.json"
python -u tools/run_ci_check.py --name day --timeout 210 -- python -u tools/check_blood_day.py --base "$folder/base.db" --output "$folder/day.json"
python -u tools/run_ci_check.py --name original --timeout 65 -- python -u tools/check_blood_render.py --checkout .task-work/phase-full-base --base "$folder/base.db" --output "$folder/reference.json"
python -u tools/run_ci_check.py --name pixels --timeout 65 -- python -u tools/check_blood_render.py --blood --base "$folder/base.db" --compare "$folder/reference.json" --output "$folder/current.json"
python -u tools/run_ci_check.py --name save --timeout 150 -- python -u tools/check_blood_preview.py --seed worldseed
```

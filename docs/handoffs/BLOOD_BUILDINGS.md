# Building generation and the playable Blood preview

**The hybrid now runs inside a playable wilderness start.** It accelerates world creation, including worksite geometry and door access. The worker exits before the first playable frame. Commands, simulation updates, later exploration and save loading use the regular Python game.

## Try the preview on Windows

Use [RUN_WORLDSEED_BLOOD_PREVIEW.bat](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) in a source checkout with the GPU dependencies and a local build of the terrain DLL. Choose a new wilderness character. To start directly with the Pathfinder preset and the most demanding of the measured seeds, run this from the repository root.

```powershell
python tools/play_blood_preview.py --seed worldseed
```

- The [preview launcher](../../tools/play_blood_preview.py) selects `.blood-preview/` before the game imports its settings. Save files live under `.blood-preview/saves/` in the checkout, separate from source and installed saves. Repeating a seed creates another save. Use the preview menu to resume.
- Watch the console for **Blood preview. World created.** A missing or older DLL, a mod manifest in the preview runtime, unsupported generation settings, other origins and existing saves select Python. A failure after native creation starts stops the load. The preview never retries a partially written world or deletes a save.
- The usual WORLDSEED launcher needs no DLL. No binary, save, debug log or compiler is published. This is a developer preview for a single game process using one loader at a time.

## Results

On `worldseed`, building generation fell from **377 ms to 254 ms** compared with the previous hybrid. The outdoor worksite accounted for about 91 ms of the savings. The full start fell from **6.759 s to 6.660 s**. That is **1.5% less time this pass** and **73.6% less time than Python**. The combined prototype improved the building stage and the full start in all four rounds on this seed.

On `spawn-parity` the building stage fell from **63 ms to 48 ms**, with nearly all the savings coming from the outdoor worksite. The difference in full startup medians was 16 ms and one of the four rounds got slower. The control `benchmark-seed` has no local buildings and made zero placement calls. Its median shifted by 17 ms. Treat the smaller seed's full-start gain as inconclusive.

| Workload in seconds | Python | Previous hybrid | + worksites | + buildings | Saved vs Python | Saved vs previous |
|---|---:|---:|---:|---:|---:|---:|
| `worldseed` full start | 25.253 | 6.759 | 6.703 | 6.660 | 73.6% | 1.5% |
| `worldseed` physicalization | 7.817 | 1.510 | 1.411 | 1.381 | 82.3% | 8.5% |
| `worldseed` building generation | 0.408 | 0.377 | 0.288 | 0.254 | 37.7% | 32.6% |
| `worldseed` outdoor worksites | 0.137 | 0.125 | 0.035 | 0.034 | 75.0% | 72.6% |
| `worldseed` building attempts | 0.274 | 0.253 | 0.255 | 0.220 | 19.6% | 12.9% |
| `spawn-parity` full start | 17.975 | 5.224 | 5.207 | 5.208 | 71.0% | 0.3% |
| `spawn-parity` physicalization | 2.060 | 0.353 | 0.339 | 0.339 | 83.6% | 4.1% |
| `spawn-parity` building generation | 0.064 | 0.063 | 0.049 | 0.048 | 26.2% | 25.1% |
| `spawn-parity` outdoor worksites | 0.036 | 0.036 | 0.021 | 0.021 | 42.3% | 42.7% |
| `spawn-parity` building attempts | 0.031 | 0.031 | 0.031 | 0.031 | 1.0% | 0.2% |
| `benchmark-seed` full start | 13.338 | 4.367 | 4.355 | 4.350 | 67.4% | 0.4% |

Each [benchmark](../../tools/bench_blood_buildings.py) round uses four fresh processes and disposable databases. Four rotations give each configuration one run in each position. **Previous hybrid** is the [settlement physicalization prototype](BLOOD_SETTLEMENTS.md). **+ worksites** adds the plot geometry and approach rankings. **+ buildings** also batches doorway searches and maintains a Python index of the growing street network.

Full start measures worker launch, world preparation, writes and simulation initialization through `_load_context`. It excludes interpreter startup, output comparisons, shutdown, rendering and the first playable checkpoint. The terrain trace is enabled for every arm. The separate playable test checks the live loader and the handoff to Python. Its time is excluded from the benchmark.

Building generation measures `_generate_buildings`, including worksite, farm and ordinary structure generation. The outdoor worksite row measures `_plan_open_worksite`. The building attempts row measures every `_plan_building` call during physicalization, including attempts outside the main building pass. These timings overlap. Percentages use the unrounded medians. Four rounds provide a local comparison and do not establish performance across every seed.

| Full start in seconds | Round 1 | Round 2 | Round 3 | Round 4 |
|---|---:|---:|---:|---:|
| `worldseed` Python | 25.118 | 25.313 | 25.194 | 25.386 |
| `worldseed` Previous hybrid | 6.699 | 6.820 | 6.693 | 6.823 |
| `worldseed` + worksites | 6.603 | 6.714 | 6.693 | 6.713 |
| `worldseed` + buildings | 6.694 | 6.655 | 6.665 | 6.552 |
| `spawn-parity` Python | 18.076 | 17.870 | 18.108 | 17.874 |
| `spawn-parity` Previous hybrid | 5.253 | 5.219 | 5.228 | 5.214 |
| `spawn-parity` + worksites | 5.231 | 5.213 | 5.142 | 5.202 |
| `spawn-parity` + buildings | 5.215 | 5.138 | 5.240 | 5.200 |
| `benchmark-seed` Python | 13.331 | 13.345 | 13.423 | 13.279 |
| `benchmark-seed` Previous hybrid | 4.383 | 4.332 | 4.373 | 4.361 |
| `benchmark-seed` + worksites | 4.348 | 4.332 | 4.414 | 4.362 |
| `benchmark-seed` + buildings | 4.319 | 4.334 | 4.419 | 4.366 |

## Where the time went

The previous hybrid's `worldseed` profile spent more time on one outdoor plot than on all 138 building attempts together. The plot contained 255 cells. Comparing each cell with the same roads and sorting those roads again for each gate dominated the work. In the new profile, Python road sorts dropped from 80 to 23. The remaining sorts serve other searches. The 468 candidate paths moved to Blood. The planner still ran 137 Python frontage searches while finishing buildings.

| Cumulative cProfile seconds on `worldseed` | Previous hybrid | New hybrid |
|---|---:|---:|
| Outdoor worksite | 0.448 | 0.056 |
| All building attempts | 0.392 | 0.369 |
| Rebuilding road cell sets | 0.048 | 0.007 |
| Python frontage searches | 0.040 | 0.011 |

Profiling runs are separate from wall timings. Cumulative times overlap and Python instrumentation changes the balance of costs. On `spawn-parity`, the outdoor worksite took 0.127 s in the previous profile and 0.052 s in the new one. The 28 building attempts took about 0.052 s in both.

| Seed | Worksite DLL (ms) | Worksite batch (ms) | Both DLL (ms) | Both batches (ms) |
|---|---:|---:|---:|---:|
| `worldseed` | 0.98 | 2.31 | 1.63 | 17.13 |
| `spawn-parity` | 0.27 | 0.91 | 0.41 | 3.74 |

DLL time covers native calls alone. Batch time includes packing, IPC and unpacking. Neither column includes the Python street index, subsequent service routes or placement. The last two columns measure both new kernels together.

**Doorway replay.** To separate the search from the new street index, the benchmark captured each building's candidate starts, footprint, parcel and current roads before any later building could extend them. Eight alternating pairs replayed the same inputs with a warm worker. Every path matched. Including transport, 468 searches on `worldseed` took **29.60 ms in Python and 9.11 ms with Blood**. For the smaller settlement, 86 searches took **1.69 ms and 1.68 ms**. The small workload barely covers the worker overhead.

## How the hybrid works

The [Python planner](../../worldseed/systems/settlement_planner.py) exposes three private queries for worksite geometry, service targets and candidate paths. It still owns the building form, gate and door selection, terrain legality, fallback routing, rooms, contents, production fixtures, capacities and stable IDs. A plot can still be rejected. All paths connect to the existing road network.

- [Worksite geometry](../../tools/blood_terrain/worksites.blood) receives one plot and its current roads sorted by row then column. It finds the plot boundary, the cell with the lowest sum of Manhattan distances, the default gate and the farthest fixture location. Each boundary cell gets its first twelve roads within 48 steps, in the same tie order as Python. These rankings feed the planner's original terrain-aware search. The batch accepts up to 4,096 cells and 16,384 road cells, rebased into a 32,768-cell span on each axis.
- [Door approaches](../../tools/blood_terrain/frontages.blood) searches all eligible south-facing door locations for a building. Each search has its own start and uses the game's north, east, south, west visit order. A road wins on dequeue before the 512-cell cutoff. The limit of 18 is displacement from the start. A one-cell border around the plot and starts contains all reachable road exits. The grid is bounded at 128×128 with up to 128 starts.
- The [adapter](../../tools/blood_terrain/buildings.py) keeps rankings only for the latest plot and its exact road set. It indexes newly appended service roads once within the main building pass and gives each building an independent working copy. Oversized inputs use Python. The [worker](../../tools/blood_terrain/worker.py) owns the DLL and checks buffer lengths, return statuses and indices. A malformed path reply stops creation so it cannot be treated as a rejected lot.
- The [preview loader](../../tools/blood_terrain/preview.py) temporarily attaches the previously measured terrain, climate, regional, resource, surface, spawn and settlement adapters to the actual game objects. It restores the original methods and releases the worker before returning the context. Eligibility is pinned to worldgen 9, hydrology 2, hydrology morphology 2, coast 2, resources 5, settlement plan 17 and routes 4. No new RNG namespace, save fields, migration, generation version or gameplay rules.

## Exact comparisons

All 48 timed starts and three additional verification starts matched each seed's Python output. All three controls also reproduced the prior settlement benchmark's saved outputs. Checks compare the ordered terrain trace, spawn and relocation coordinates, gameplay state excluding the session timestamp, projected cells, route segments and digests over every sorted row including BLOBs from nine generated or delta tables. The comparison includes the entire active settlement after repairs, stable IDs, market and notice board positions and crossing index.

| Seed | Road records | Parcels | Structures | Rooms | Pieces | Projected cells | Route segments |
|---|---:|---:|---:|---:|---:|---:|---:|
| `worldseed` | 161 | 148 | 143 | 148 | 13,867 | 12,455 | 1 |
| `spawn-parity` | 62 | 36 | 32 | 28 | 3,461 | 3,891 | 0 |
| `benchmark-seed` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

The extra starts compared the full boundary, medoid, default gate and far fixture, every boundary's ordered road choices, every candidate approach path and each incremental road set against the original Python calculations on the same inputs.

| Seed | Worksites | Rankings checked | Rankings used | Door batches | Paths checked | Road index checks | Fallbacks |
|---|---:|---:|---:|---:|---:|---:|---:|
| `worldseed` | 1 | 60 | 57 | 138 | 468 | 127 | 0 |
| `spawn-parity` | 1 | 60 | 57 | 28 | 86 | 17 | 0 |
| `benchmark-seed` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Development checks

The Blood check, release build and 25 native tests passed. [Worksite tests](../../tests/test_blood_worksites.py) and [frontage tests](../../tests/test_blood_frontages.py) cover signs, ties, clipped lots, empty streets, the search cutoff, false road connections, malformed replies and fallback bounds. The [plan audit](../../tests/test_blood_buildings.py) compared entire independently regenerated plan dictionaries on all 25 combinations of five synthetic resource profiles and five populations from 4 to 230. It exercised mines, pens and logging camps and verified every accelerated query. No placement batch fell back in the matrix.

The [playable check](../../tools/check_blood_preview.py) created a Pathfinder through the threaded loader with Python and Blood, compared the raw rows from the nine tables, checked hydrology after worker shutdown, moved from (5, 5) to (5, 4), waited ten minutes and wrote a checkpoint. Both saves passed `tools/verify_save.py`. Both reloaded under ordinary Python on turn 2 at minute 490. The gameplay digests matched at creation, after moving, after waiting, after reloading and after another command. A separate live GPU smoke at 1280×720 rendered the title, entered a Blood-created world, closed it and rendered the resumed character using Python. All test saves were temporary.

The [preview tests](../../tests/test_blood_preview.py) check startup guards, collision protection, failure handling, save isolation and restoration of Python callbacks. With the DLL path pointed at a nonexistent file, 43 tests passed and 26 native tests skipped. The regular launcher, installed game and user saves were left alone.

Python compilation and all **214 targeted tests** passed together in an isolated Windows run (139 seconds). Earlier checks running concurrently encountered native Windows exceptions in Python terrain and planner code, including a hydrology-only process without Blood. Two Python street tests also raised a transient type error in path cost addition. Both passed individually and in the complete isolated rerun. The cause remains unresolved. The driver checks, targeted suite and GPU smoke are development validation. Full release hardening and long soaks remain outstanding.

**Next step.** During `worldseed` physicalization, the remaining 1,193 exceptional environment reads still accounted for about a second of profiled time. Profile those alongside settlement serialization and the 10,058 calls to the building piece placement function. For the next engine step, keep a Python control and measure a bounded live gameplay replay separately from new-world creation. No frame-rate improvement was measured here.

## Reproduce

Windows x64, Intel Core i7-14700K, Python 3.14.2, Blood 0.0.27 targeting x86-64. Source baseline `0331ab595e2d60b025fcfd497ccdfef43330eac4`. Rebuild [the terrain DLL](BLOOD_TERRAIN.md#reproduce-on-windows) from the current `tools/blood_terrain/*.blood` files, including the package export list. The measured local release DLL had SHA-256 `5ad08663cf8f2b5c5476e257385d1796053e2b9e3a325ed5620e264c6965fe1b`.

```powershell
foreach ($seed in 'worldseed', 'spawn-parity', 'benchmark-seed') {
    python -u tools/run_ci_check.py --name "buildings-$seed" --timeout 355 -- python -u tools/bench_blood_buildings.py --seed $seed --rounds 4 --verify --output "logs/blood-buildings-$seed.json"
    if ($LASTEXITCODE) { throw "Benchmark failed for $seed" }
}
python -u tools/run_ci_check.py --name doorway-replay --timeout 90 -- python -u tools/bench_blood_buildings.py --seed worldseed --replay-frontages --rounds 8
python -u tools/run_ci_check.py --name placement-profile --timeout 210 -- python -u tools/bench_blood_buildings.py --seed worldseed --profile logs/buildings-worldseed.prof
python -u tools/run_ci_check.py --name building-tests --timeout 180 -- python -u -m unittest -v tests.test_blood_buildings tests.test_blood_frontages tests.test_blood_worksites tests.test_blood_preview
python -u tools/run_ci_check.py --name play-and-reload --timeout 180 -- python -u tools/check_blood_preview.py --seed worldseed
```

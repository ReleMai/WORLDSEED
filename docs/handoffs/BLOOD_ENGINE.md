# Blood simulation preview

This report records the first playable version. The [next simulation update](BLOOD_SIMULATION.md) adds five live systems, reuses the creation worker for play and measures a longer wait.

The opt-in game now uses Blood during play. This is the first live migration of two simulation calculations. Python still owns authoritative actors, plans, inventories, the clock, task effects, random draws and saves. The ordinary game continues to run without a compiler or a DLL.

## Play on Windows

Run [RUN_WORLDSEED_BLOOD_PREVIEW.bat](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) in a source checkout with the GPU dependencies and a current [terrain DLL built from source](BLOOD_TERRAIN.md#reproduce-on-windows). Rebuild after updating the sources. Look for **Blood gameplay** in the console when entering a world.

- For both accelerated creation and live play, select a new wilderness character or run `python tools/play_blood_preview.py --seed worldseed`.
- To exercise indoor paths near NPCs, start a capital and walk near occupied buildings. Capital creation and loading use Python. Current unmodded saves in the preview also get the live worker when play starts.
- The [launcher](../../tools/play_blood_preview.py) isolates saves and settings under `.blood-preview/`. The regular launcher, installed saves, save schema, generation versions and random namespaces are unchanged. No binaries or saves ship in the commit.

## What moved

| System | Computed in Blood | Retained in Python |
|---|---|---|
| [Settlement construction](../../tools/blood_terrain/construction.blood) | Wall connections, landing clearance, fixture ranking, exterior flood fill and room components | Parcel and door selection, materials, stable IDs, pieces and writes to the same regional plan |
| [Environment](../../tools/blood_terrain/sites.blood) and [surface](../../tools/blood_terrain/surface.blood) | Lake boundaries, oxbow rings, gorge and bank classification, environmental fields and road costs | The prepared drainage network, seeded lattice values, coast and other unsupported projections, cave entrances and overlays |
| [Wildlife initialization](../../tools/blood_terrain/entities.blood) | Integer habitat and climate scores for the missing species in a cell | One shared 4×4 survey, seeded cohort counts, individual creation, spawn search and all stock changes |
| [NPC activation](../../tools/blood_terrain/activity.blood) | Distance tiers for changed relative positions of local actors, including elevation | One cached window of existing spatial buckets, live eligibility and tasks, identity and iteration order, fixed tick and movement |
| [Indoor routes](../../tools/blood_terrain/interior_paths.blood) | Integer visibility tests, corner graph and ordered breadth-first search | Current walls and furniture, floor voids, collision checks on chosen segments, reservations and movement |

The [planner](../../worldseed/systems/settlement_planner.py) exposes the same geometry calculation as the Python reference. The preview also avoids copying every reserved parcel for each doorway, caches up to 128 piece choices per lookup during planning and covers the existing relief radius on actual cold chunk misses. These Python changes contribute to the measured savings.

The [startup adapter](../../tools/blood_terrain/preview.py) releases its worker before returning the game. The [play adapter](../../tools/blood_terrain/play.py) starts a separate worker for one game session on unmodded worldgen 9 and settlement plan 17. No worker survives the return to the menu. This is a single-game developer preview using temporary hooks. It does not support concurrent simulations in the same process.

The live limit is 4,096 candidates in the prepared window. An indoor query supports up to 256 rectangles and 180 graph nodes, with modular homes handled by Python. A missing or incompatible library selects Python before the affected phase. A transport failure closes the pipe so a delayed reply cannot enter the next query. Failed live calculations use the reference implementation. Neither partially created worlds nor player commands are retried.

## World generation

[Startup benchmark](../../tools/bench_blood_engine.py), in seconds. Each seed uses four rotations of four fresh Python processes with disposable databases, then one separate verification process. Each arm occupies every position once. Medians include worker startup through the return of the game context. They exclude compilation, menus, GPU setup, verification, shutting down the worker and entering the live session.

**Previous** uses the [building and worksite kernels](BLOOD_BUILDINGS.md) on the same checkout. **Environment** adds detailed projections and the wider relief grid for cold initialization chunks. **Full** also adds construction and species batches. The last two columns show the time saved by Full. Stage measurements overlap and should not be added.

| Seed and phase | Python | Previous | Environment | Full | vs Python | vs previous |
|---|---:|---:|---:|---:|---:|---:|
| worldseed start | 25.295 | 6.821 | 5.819 | 5.718 | 77.4% | 16.2% |
| worldseed simulation init | 11.771 | 2.859 | 2.281 | 2.196 | 81.3% | 23.2% |
| worldseed settlement projection | 7.810 | 1.363 | 1.082 | 1.008 | 87.1% | 26.0% |
| worldseed building generation | 0.394 | 0.248 | 0.246 | 0.188 | 52.3% | 24.4% |
| worldseed wildlife materialization | 2.674 | 0.649 | 0.361 | 0.353 | 86.8% | 45.7% |
| spawn-parity start | 17.969 | 5.376 | 5.042 | 5.028 | 72.0% | 6.5% |
| spawn-parity settlement projection | 2.071 | 0.337 | 0.344 | 0.338 | 83.7% | −0.2% |
| spawn-parity wildlife materialization | 0.683 | 0.437 | 0.338 | 0.336 | 50.8% | 23.1% |
| benchmark-seed start | 13.303 | 4.527 | 4.306 | 4.337 | 67.4% | 4.2% |
| benchmark-seed wildlife materialization | 0.935 | 0.479 | 0.407 | 0.404 | 56.8% | 15.5% |

Adding the three start medians gives 56.57 s for Python, 16.72 s for Previous and 15.08 s for Full. This fixed three-start workload took 73.3% less time than Python and 9.8% less than Previous. Each full hybrid start beat the previous preview in all four rotations of its seed. On the no-settlement control, Full was 31 ms slower than Environment alone. There is no evidence for a separate speedup from species scoring on that seed.

A separate `worldseed` profile puts settlement projection at 3.08 s before and 2.02 s after. Wildlife materialization fell from 1.98 s to 0.87 s. The 22 cold terrain projections within that work fell from 1.94 s to 0.79 s. Regional block generation still took about 2.25 s in both profiles. Profiling inflates absolute times. The environmental change removed all 1,193 delegated settlement field reads on that seed and reduced surface cells delegated to Python from 14,090 to 8,645. It explains most of the startup gain. On `spawn-parity`, six settlement reads still needed Python and total settlement time was essentially flat.

For `worldseed`, the 137 construction requests took 12.13 ms including packing, transfer and unpacking, with 0.49 ms inside the DLL. Habitat scoring for 34 species needed roughly 0.006 ms inside Blood. The entire survey including first terrain reads cost 197 ms. The benefit of sharing the 16 samples is bounded by the cost of first touching those chunks. Small differences between configurations can reflect timing noise.

**Exactness.** Each start must match spawn decisions, ordered terrain generation including provisional chunks, nine sorted generated and delta tables, the materialized plan and access projection, player and simulation state, and building call counts. Comparisons use direct values or matching SHA-256 digests. They exclude wall-clock metadata and database identity. All three outputs also matched the saved pre-change Python results. The separate verification starts compared 165 layouts, 102 species scores and 107,103 road cost cells, plus environment reads, surface chunks and chosen routes. No native fallback was needed for construction or wildlife scores.

## Gameplay

A profile of 200 scripted market frames found 188 indoor routes taking 488 ms and 204 NPC selection calls taking 149 ms. A separate wilderness trace spent 91 ms on 970 rectangle queries, often returning no one. The new selector reuses the window of spatial buckets across stationary updates. Movement between buckets, births, migration and spatial rebuilds invalidate it. Actor positions, life, identity, indoor status and task eligibility are checked against the current state.

The [replay](../../tools/bench_blood_play.py) stages one temporary save per scene. Every trial reloads a fresh copy with offline advancement disabled. It drives ten warm-up frames and 240 measured movement updates with a fixed 30 Hz input clock, then executes one ten-minute wait. The three headless configurations rotate over three rounds. **Paths** runs only the indoor Blood kernel. **Full** also uses NPC selection. Worker setup and checkpoint reload are outside these frame and wait times. The numbers are medians of run statistics, in milliseconds. Lower is faster.

| Headless scene and measure | Python | Paths | Full | Saved vs Python |
|---|---:|---:|---:|---:|
| Capital market mean | 3.438 | 2.983 | 2.923 | 15.0% |
| Capital market p95 | 2.781 | 2.757 | 2.753 | 1.0% |
| Capital market p99 | 26.55 | 19.21 | 19.64 | 26.1% |
| Capital market ten-minute wait | 230.19 | 207.18 | 206.56 | 10.3% |
| Wilderness mean | 0.247 | 0.251 | 0.130 | 47.4% |
| Wilderness p95 | 0.215 | 0.216 | 0.084 | 60.9% |
| Wilderness ten-minute wait | 5.526 | 5.675 | 3.036 | 45.1% |

- The `worldseed-market-0` checkpoint had 88 NPCs, 69 active. Both versions crossed 16 tiles, advanced five minutes while moving and generated one chunk. The verification replay matched Python's exact waypoint sequences for 200 queries and actor order for all 275 selections, with no fallback. There were 84 native tier batches covering 5,631 actor observations. In the timed hybrid runs, the path adapter took 29.11 ms in total per replay including the wait, of which 3.15 ms ran in the DLL. Paths accounted for most of the improvement. A few expensive frames pull the mean above p95.
- The `worldseed` wilderness replay moved within the spawn tile, with no active NPCs nearby. All 275 selections matched. Reusing an empty Python window avoided repeated scans and required zero native tier batches. Three indoor queries also matched. The large relative change saves just 0.117 ms per frame. This scene does not test sustained travel.
- The live worker cost a median 509 ms to start in the market and 501 ms in the wilderness. This one-time cost comes after the creation timings above and can outweigh the incremental gain in a short session. The first optimization to consider here is avoiding the second worker launch while retaining a clean handoff and bounded shutdown.

### Rendered market at 1920×1080

Four additional paired runs alternated order on a GeForce RTX 4060 Ti, comparing the standard GPU renderer with Python or Full simulation. All eight runs matched the headless state, trajectory and wait results. Display settings and per-frame visible entity counts matched across rendered runs. This does not compare individual pixels. The reported times include the CPU's presentation call and driver waits. They are not GPU execution times or a sustained FPS measurement.

| Milliseconds per frame | Python | Full | Reduction |
|---|---:|---:|---:|
| Mean | 19.50 | 18.71 | 4.1% |
| p95 | 20.80 | 20.57 | 1.1% |
| p99 | 44.32 | 35.55 | 19.8% |
| Median of each run's worst frame | 540.91 | 462.45 | 14.5% |

Presentation alone averaged 15.6 ms in the hybrid. The small p95 difference and the remaining long frame mean steady 60 FPS is still out of reach in this replay. The earlier profiled market trace spent 1.96 s in four scheduled NPC updates, including 1.23 s in plan generation. A single logging assignment cost 478 ms and a cold chunk load cost 256 ms. These profiled calls overlap and cannot be attributed to a specific rendered frame. The next candidate is a bounded batch for profession planning and outdoor walking costs, with the same Python replay as the acceptance check. Profile presentation separately.

## Development checks

The release DLL passed Blood check and all 35 native tests. The Python adapters have direct checks for geometry, room order, dynamic obstacles, terrain seams, cohort RNG and counts, NPC movement and birth callbacks, shutdown and cross-query transport failure. Python compilation, 251 generation and hybrid checks, and 84 wildlife, NPC lifecycle and interior checks passed. With both libraries absent, 74 Python checks passed and 38 native-only cases skipped.

The threaded preview and regular Python game matched on creation, actual movement off the spawn tile, a wait, checkpoint, stock reload and continued play. Both disposable saves passed `verify_save.py`. A separate GPU smoke check rendered the menu, a newly created world and the resumed checkpoint at 1280×720. Each playable session had one live worker and released it on exit.

These are development checks on selected worlds, versions and workloads. Exact agreement here does not establish parity over all seeds, mods or long campaigns.

## Reproduce the measurements

Windows, Core i7-14700K, Python 3.14.2, Blood 0.0.27, release x86-64. Run from the checkout after [building the DLL](BLOOD_TERRAIN.md#reproduce-on-windows). The tested library had SHA-256 `6324d4a4cf31e48c4c1b9e022dbf40b27025819421434a1fb11aae8faff8eaba`.

```powershell
foreach ($seed in "worldseed","spawn-parity","benchmark-seed") {
    python -u tools/run_ci_check.py --name "engine-$seed" --timeout 385 -- python -u tools/bench_blood_engine.py --seed $seed --rounds 4 --verify --output "logs/blood-engine-$seed.json"
    if ($LASTEXITCODE) { throw "Generation check failed" }
}
python -u tools/run_ci_check.py --name engine-profile --timeout 120 -- python -u tools/bench_blood_engine.py --seed worldseed --profile logs/engine-worldseed.prof
python -u tools/run_ci_check.py --name market --timeout 260 -- python -u tools/bench_blood_play.py --scene market --gpu 1920x1080 --output logs/blood-play-market.json
python -u tools/run_ci_check.py --name wilderness --timeout 140 -- python -u tools/bench_blood_play.py --scene wilderness --output logs/blood-play-wilderness.json
python -u tools/run_ci_check.py --name roundtrip --timeout 150 -- python -u tools/check_blood_preview.py --seed worldseed
```

## Development and CI

The [previous Fast Gate](https://github.com/ReleMai/WORLDSEED/actions/runs/52788429524) took 426 seconds. World UI and content took 423 seconds, smoke took 315 seconds and checkout on those jobs took 20–25 seconds. The [workflow](../../.github/workflows/fast-gate.yml) now splits both long sequences across runners. The original 81 run steps and their deadlines remain. Both diagnostic jobs enforce failures, and a new discovery step covers the hybrid protocols and Python fallback without requiring a Windows DLL. Runner availability affects elapsed time. Two additional Windows job setups can increase total billed runner minutes.

The [first split run](https://github.com/ReleMai/WORLDSEED/actions/runs/52794035876) finished in 222 seconds and caught a WU7 assertion that searched for the old Python loop spelling. The [replacement regression](../../tests/test_wu7_village_stability_debug.py) generates a residence and a two-entrance smithy, checks floors and roofs against the entire footprint, and independently derives door landings to check fixture and clutter clearance. Compilation and 35 focused village, construction and layout checks passed after the correction. No gameplay code or workflow gates changed in the correction.

Keep one combined push per tested subsystem group. Run the native comparisons locally before publication. Hosted CI skips native-only cases when the DLL is absent. Full packaging, long soaks and release hardening remain separate manual gates.

# Python–Blood surface terrain and wilderness spawn

**Full world generation took 66.9% less time on `worldseed` and 67.7% less on `benchmark-seed` than Python.** The new work saved an additional 5.64 s and 3.41 s respectively against the [regional and resource prototype](BLOOD_REGIONAL.md). All 32 timed starts and both extra verification starts matched Python for their seed.

**Terrain produced most of the gain.** The faster chunk builder also helped spawn selection, resource spacing and settlement preparation. With Blood terrain already in place, adding the spawn audit reduced median initial search by another 29.0 ms and 25.5 ms. The search was faster in all eight paired rounds. The full-start differences between these two configurations are small relative to run-to-run variation. Prioritize the terrain path if considering integration.

## Timings

Each entry is the median of four fresh starts. **Previous** uses the prior hybrid. **+ terrain** adds Blood surface materialization to that hybrid while retaining the Python spawn search. **+ both** also enables the candidate audit. The percentages compare + both with the named control using unrounded times.

| Workload in seconds | Python | Previous | + terrain | + both | Saved vs Python | Saved vs previous |
|---|---:|---:|---:|---:|---:|---:|
| `worldseed` full start | 25.271 | 14.007 | 8.459 | 8.369 | 66.9% | 40.2% |
| `worldseed` initial spawn | 1.711 | 1.732 | 0.786 | 0.757 | 55.7% | 56.3% |
| `worldseed` surface | 5.377 | 4.010 | 1.525 | 1.514 | 71.8% | 62.3% |
| `worldseed` resources | 5.522 | 1.825 | 0.922 | 0.914 | 83.5% | 49.9% |
| `worldseed` initialization | 11.854 | 5.946 | 4.708 | 4.675 | 60.6% | 21.4% |
| `benchmark-seed` full start | 13.314 | 7.718 | 4.320 | 4.305 | 67.7% | 44.2% |
| `benchmark-seed` initial spawn | 1.904 | 1.930 | 0.834 | 0.809 | 57.5% | 58.1% |
| `benchmark-seed` surface | 4.502 | 2.793 | 1.133 | 1.136 | 74.8% | 59.3% |
| `benchmark-seed` resources | 4.674 | 1.451 | 0.936 | 0.937 | 79.9% | 35.4% |
| `benchmark-seed` initialization | 1.686 | 1.081 | 0.967 | 0.965 | 42.7% | 10.7% |

Post-drainage repair took under 1 ms on both seeds. Neither start needed repair. The final placement step during simulation initialization took about 6 ms and 41 ms respectively. On `worldseed`, it changed the start from (0, 0) to (5, 5). On `benchmark-seed`, it retained (192, 384).

| Full start in seconds | Round 1 | Round 2 | Round 3 | Round 4 |
|---|---:|---:|---:|---:|
| `worldseed` Python | 25.205 | 25.337 | 25.540 | 25.197 |
| `worldseed` Previous | 14.127 | 13.839 | 13.886 | 14.493 |
| `worldseed` + terrain | 8.456 | 8.519 | 8.462 | 8.424 |
| `worldseed` + both | 8.332 | 8.513 | 8.406 | 8.314 |
| `benchmark-seed` Python | 13.347 | 13.147 | 13.474 | 13.281 |
| `benchmark-seed` Previous | 7.666 | 7.653 | 7.769 | 7.780 |
| `benchmark-seed` + terrain | 4.312 | 4.305 | 4.351 | 4.328 |
| `benchmark-seed` + both | 4.290 | 4.267 | 4.335 | 4.319 |

## What the profiles showed

The [initial site search](../../worldseed/app.py) tested five candidate neighborhoods per seed. Each audit reads 841 resource positions. Reading terrain and resources caused **20** chunks to materialize on `worldseed` and **22** on `benchmark-seed` before drainage was attached. Under cProfile, those chunk builds accounted for about 70% of initial selection on both seeds. The breadth-first search alone took under 2%. These percentages describe the instrumented Python control. All performance comparisons above use unprofiled runs.

After drainage, the initial 7×7 terrain window covers another **50,176 cells** per seed. The [previous hybrid](BLOOD_REGIONAL.md) had already batched the underlying geological and climate fields. It still called Python to classify land cover, project the coast, interpolate drainage and test river geometry for individual tiles. Python also materializes additional terrain when resource spacing or settlement preparation asks for a neighboring chunk.

Python call counts in the separate profiles changed as follows. The surface counts are for the 49-chunk pass only. Drainage calls include the probes used by coast geometry.

| Python work | `worldseed` previous | `worldseed` + both | `benchmark-seed` previous | `benchmark-seed` + both |
|---|---:|---:|---:|---:|
| Spawn tile reads | 21,306 | 11,331 | 21,779 | 11,292 |
| Spawn resource reads via `feature_at` | 4,205 | 4,205 | 4,205 | 4,205 |
| Surface calls to `terrain_at` | 50,176 | 9,946 | 50,176 | 11,759 |
| Drainage projections | 50,953 | 10,729 | 50,957 | 12,542 |
| River polyline tests | 580,488 | 226,868 | 203,840 | 158,832 |

The remaining Python surface work concentrates around channels and coasts. In the new spawn profile, querying features at 4,205 positions accounts for over 70% of the search. Resource generation for those provisional cells still uses Python and runs before the later dense resource pass.

Across the full start, median time inside `ws_surface_v1` totaled 6.46 ms on `worldseed` and 5.53 ms on `benchmark-seed`. The complete chunk adapter took 2.725 s and 2.096 s including Python preparation, grid requests on misses, transport, fallback projections and overlays. These figures span several stages and overlap the table. The five `ws_spawn_v1` calls together took 0.058 ms and 0.060 ms, or 0.68 ms and 0.73 ms including transport but excluding neighborhood preparation. Fresh hybrid worker setup took about 0.27 s per start.

On `worldseed`, generating the physical settlement still took a median 3.09 s of the 4.67 s initialization. On `benchmark-seed`, no settlement plan was generated. The two seeds therefore represent quite different workloads.

## How the prototype works

* **Terrain.** The [adapter](../../tools/blood_terrain/surface.py) packs one real 32×32 chunk at a time. It reuses the existing dense field grid or prepares a temporary grid with a two-cell margin. Python supplies the original lattice values, nine topography samples, sixteen coast samples and the prepared drainage nodes and channel paths. [Blood](../../tools/blood_terrain/surface.blood) clips the channel tests to segment bounds, interpolates floodplains and lake depth, and classifies ocean shelves and [v9 land cover](../../tools/blood_terrain/cover.blood). The fixed-point math keeps Python's floor rounding for negative coordinates and threshold differences.
* **Exceptions.** Channel and bank cells, possible oxbows, low or near-shore land, and ocean cells in coastal-mouth buckets go back through Python. Python still applies cave entrances and site overlays. The adapter uses the original chunk builder for underground, other worldgen or coast versions, and missing or unsupported drainage contracts. The temporary grid is restored on exit. No new drainage or route planner is introduced.
* **Spawn.** [Python](../../tools/blood_terrain/spawn.py) retains the ordered site search, refinement, distant timber check, first-wins ties and cutoff after five viable sites. One pass packs passability, mature resources and water for each candidate. [Blood](../../tools/blood_terrain/spawn.blood) combines opportunity flags across the full square, counts cardinally reachable cells, and applies the integer score. Opportunities can exist on unreachable tiles. Python still checks the 450-cell minimum, timber and tool-free supplies. Post-drainage repair and [final placement](../../worldseed/systems/wilderness_start.py) use the game's existing Python logic.
* **Scope.** Both exports run in the existing [isolated worker](../../tools/blood_terrain/worker.py). The game imports none of these adapters. The playable engine, dependencies, seed namespaces, simulation cadence, saves, cache formats, worldgen versions and UI remain unchanged.

## Measurement and exact comparisons

[The benchmark](../../tools/bench_blood_surface.py) runs four configurations in rotating order. Each occupies each position once per seed. Each start uses a new process, a disposable world database and, for hybrid runs, a fresh worker. Full time begins before worker launch and ends when `_load_context` returns. It includes packing, IPC, all fallback work, database writes, resource generation and simulation initialization. Interpreter startup, output comparisons, rendering and shutdown are excluded. All arms record the same ordered chunk trace inside the timer.

Initial spawn time covers `_find_spawn`, including generation of provisional chunks. The surface time covers `pre_generate`, including the dense field request and persisted chunks. Subsequent terrain misses count toward their callers. Final wilderness placement is part of simulation initialization. Stage medians need not sum to the total. The difference between the two new configurations includes both fewer Python lookups and the Blood audit.

Every run compares the provisional, repaired and final coordinates, gameplay state digest excluding wall-clock metadata, projected cells, route segments, and all fields and binary payloads in nine sorted database table digests. Those cover hydrology, surface chunks, resources, regional plans, settlement plans, routes, local paths, physical deltas and tile deltas. A separate digest covers the ordered chunk keys, drainage attachment status and every terrain index, including discarded pre-drainage chunks.

The extra `--verify` run per seed compares each projected chunk directly with Python's original builder on the same generator. That comparison can reuse cached or batched fields. The independent Python control checks the complete terrain trace without any Blood fields. The audit check rebuilds opportunity flags from game queries and reruns Python connectivity with the game's passability and blocking APIs.

The additional starts checked **197 chunks comprising 201,728 cells** and **ten candidate audits**. Blood returned classifications for 168,744 cells before Python's cave and site overrides. The remaining 32,984 used the full Python tile projection. Counts include early chunks that are discarded before the prepared terrain is stored.

| Seed | Provisional | After drainage | Final | Early chunks | Drained chunks | Blood classifications | Python fallbacks |
|---|---:|---:|---:|---:|---:|---:|---:|
| `worldseed` | (0, 0, 0) | (0, 0, 0) | (5, 5, 0) | 20 | 87 | 95,478 | 14,090 |
| `benchmark-seed` | (192, 384, 0) | (192, 384, 0) | (192, 384, 0) | 22 | 68 | 73,266 | 18,894 |

| Seed | Reachable tiles in candidate order | Scores in candidate order |
|---|---:|---:|
| `worldseed` | 790, 757, 795, 808, 788 | 910, 829, 891, 880, 884 |
| `benchmark-seed` | 752, 727, 805, 814, 740 | 824, 775, 853, 841, 764 |

The earlier regional benchmark's saved results also match the new runs on both seeds for all eleven table and projection digests, gameplay state and player coordinates. The fresh Python controls supply the timing baseline.

## Development checks and reproduction

The Blood compiler check, 13 native tests, release DLL build, Python compilation and 194 targeted tests passed. The [surface tests](../../tests/test_blood_surface.py) cover 10,240 mixed-field results across all 14 codes including fallback, negative coordinates, reversed chunk order, a joint hydrology seam, malformed buffers and restoration on error. The [spawn tests](../../tests/test_blood_spawn.py) cover a third seed, the 449/450 cutoff, distant timber, stable ties, the five-site limit, protocol errors and intentional parity failures. With the DLL path absent, 18 Python tests passed and 15 native cases skipped across six benchmark modules. Both earlier benchmark modes also passed a one-round verification on `benchmark-seed`.

The first combined run stopped with Windows access violation `0xC0000005` during the existing `test_spawn_has_large_connected_walkable_neighborhood` while separate profiling processes were active. It uses the ordinary Python game path. The 23-test focused run passed. All 194 targeted tests then passed twice, once with fault handling enabled and once with the original command. Windows supplied no matching application fault record. The cause remains undetermined.

Measured from `a2f24f820fc464c36c0afdcf6e59220f9c1c10c5` plus this tools-only experiment on Windows x64, Intel Core i7-14700K, Python 3.14.2 and Blood 0.0.27. Versions were worldgen 9, hydrology 2, hydrology morphology 2, coast morphology 2, resourcegen 5 and settlement plan 17. Follow the [release DLL build steps](BLOOD_TERRAIN.md#reproduce-on-windows) with all current Blood sources. The measured library exports `ws_surface_v1` and `ws_spawn_v1` alongside the four previous functions. Its SHA-256 was `014ed44622b7763e36a32a44757a706a2e03e7e1c60904b9eb7c6032f2163fdf`.

Run from the repository root. Keep the timed runs separate from other heavy work. The JSON reports, profiles and DLL stay local.

```powershell
python -u tools/run_ci_check.py --name surface-tests --timeout 120 -- python -u -m unittest -v tests.test_blood_surface tests.test_blood_spawn tests.test_blood_living tests.test_wilderness_start
python -u tools/run_ci_check.py --name surface-main --timeout 365 -- python -u tools/bench_blood_surface.py --rounds 4 --verify --seed worldseed --output logs/blood-surface.json
python -u tools/run_ci_check.py --name surface-alt --timeout 240 -- python -u tools/bench_blood_surface.py --rounds 4 --verify --seed benchmark-seed --output logs/blood-surface-alt.json
foreach ($seed in 'worldseed', 'benchmark-seed') {
    python -u tools/run_ci_check.py --name "profile-$seed" --timeout 195 -- python -u tools/bench_blood_surface.py --seed $seed --profile "logs/material-$seed.prof"
    if ($LASTEXITCODE) { throw 'Profile failed' }
}
python -c "import pstats; pstats.Stats('logs/material-worldseed-surface-surface.prof').strip_dirs().sort_stats('cumulative').print_stats(25)"
```

**Limits and next step.** These are new wilderness starts on two seeds on one machine. They do not establish general performance for every seed, origin, mod, save reload or gameplay frame. A broader comparison should cover starts that require post-drainage relocation and more coast and river morphologies. The next profiling targets are settlement physicalization on the populated seed, the remaining river and shoreline projections, and resource eligibility during the initial search. This was development validation only. Packaging and full release hardening remain separate.

# Python–Blood settlement physicalization

**On `worldseed`, settlement physicalization fell from 7.779 s in Python to 3.112 s in the previous hybrid and 1.504 s with this prototype.** That saved 51.7% of the previous physicalization time. The full start took **6.737 s**, down 20.4% from the previous hybrid and 73.3% from Python.

The smaller settlement on `spawn-parity` took **358 ms** to physicalize, down 30.1% from 512 ms. Full world generation fell from 5.290 s to 5.192 s, a 1.9% reduction. The complete prototype beat the previous hybrid on physicalization and on full startup in all four rounds of each populated seed.

The environmental changes contributed most of the stage improvement on both seeds. Moving the searches to Blood saved a further 261 ms on `worldseed` and 60 ms on `spawn-parity` within physicalization. The smaller seed's full-start median with both changes was 11 ms slower than with the new environmental calculations alone. That difference is small compared with variation across rounds.

`benchmark-seed` has no local settlement or materialized route. It made no requests to either new kernel. Full startup was effectively unchanged at 4.339 s versus 4.340 s, a difference of 1.6 ms using the unrounded medians. The improvement over Python there comes from previous work.

All 48 timed starts and three additional verification starts matched the Python controls. This is a standalone benchmark under `tools/`. The playable game is unchanged.

## Timings

The [benchmark](../../tools/bench_blood_settlements.py) rotated four configurations through four rounds per seed. Every configuration occupied each position once. **Previous hybrid** is the surface and spawn prototype. **+ site fields** adds the new environmental and cost fields but leaves both searches in Python. **+ path search** enables both new Blood functions. Percentages compare the last column of times against the named controls, using unrounded medians.

Each start runs in a new process with a disposable database. Total time includes worker launch, world creation, loading the character, preparation, writes and simulation initialization through `_load_context`. It excludes interpreter launch, rendering, output comparisons and shutdown. The same terrain trace runs in all configurations. Physicalization is the engine's `settlement_physicalization` stage inside initialization. Both are included in the full start. Extra verification and profiling runs are excluded from the medians.

| Workload in seconds | Python | Previous hybrid | + site fields | + path search | Saved vs Python | Saved vs previous |
|---|---:|---:|---:|---:|---:|---:|
| `worldseed` full start | 25.195 | 8.468 | 7.032 | 6.737 | 73.3% | 20.4% |
| `worldseed` physicalization | 7.779 | 3.112 | 1.764 | 1.504 | 80.7% | 51.7% |
| `worldseed` initialization | 11.721 | 4.715 | 3.284 | 3.005 | 74.4% | 36.3% |
| `spawn-parity` full start | 18.091 | 5.290 | 5.181 | 5.192 | 71.3% | 1.9% |
| `spawn-parity` physicalization | 2.069 | 0.512 | 0.418 | 0.358 | 82.7% | 30.1% |
| `spawn-parity` initialization | 4.028 | 1.802 | 1.733 | 1.679 | 58.3% | 6.8% |
| `benchmark-seed` full start | 13.380 | 4.339 | 4.365 | 4.340 | 67.6% | -0.04% |
| `benchmark-seed` physicalization | <0.1 ms | <0.1 ms | <0.1 ms | <0.1 ms | — | — |
| `benchmark-seed` initialization | 1.690 | 0.966 | 0.967 | 0.969 | 42.7% | -0.3% |

| Full start in seconds | Round 1 | Round 2 | Round 3 | Round 4 |
|---|---:|---:|---:|---:|
| `worldseed` Python | 25.124 | 25.266 | 24.988 | 25.495 |
| `worldseed` Previous hybrid | 8.433 | 8.518 | 8.341 | 8.503 |
| `worldseed` + site fields | 7.076 | 7.016 | 7.013 | 7.049 |
| `worldseed` + path search | 6.742 | 6.691 | 6.731 | 6.767 |
| `spawn-parity` Python | 18.099 | 18.130 | 17.947 | 18.083 |
| `spawn-parity` Previous hybrid | 5.250 | 5.266 | 5.346 | 5.315 |
| `spawn-parity` + site fields | 5.172 | 5.186 | 5.251 | 5.176 |
| `spawn-parity` + path search | 5.129 | 5.175 | 5.215 | 5.208 |
| `benchmark-seed` Python | 13.295 | 13.397 | 13.387 | 13.372 |
| `benchmark-seed` Previous hybrid | 4.328 | 4.351 | 4.350 | 4.250 |
| `benchmark-seed` + site fields | 4.372 | 4.375 | 4.358 | 4.278 |
| `benchmark-seed` + path search | 4.347 | 4.353 | 4.328 | 4.334 |

## What the profile showed

The initial [physicalization pass](../../worldseed/systems/physicalization.py) creates or loads settlement skeletons, applies access and yard changes, indexes the local geometry and materializes the routes through the active region. On `worldseed`, the Python profile spent about 84% of that pass in environmental reads. Indexing the finished settlement was a small part of the cost.

The [previous hybrid](BLOOD_SURFACE.md) already batched ordinary land. It still delegated all cells close to rivers and banks to Python and ran each path search in Python. On the populated `worldseed` start, 6,265 of 63,587 environment queries took that fallback, accounting for about 56% of the profiled pass. The Python street and corridor searches also made hundreds of thousands of cost lookups. These costs overlap. Separate cProfile runs identify the work, and fresh unprofiled starts supply the wall times.

On `worldseed`, the new fields alone cut Python fallback reads from 6,265 to 387 over the same 63,587 requests. On `spawn-parity`, they fell from 446 to zero over 17,739 requests. With native search enabled, the planners read rectangular cost grids directly. This cuts individual point queries, but can include extra fallback cells outside the paths that the Python heap would have explored.

| Calls in the physicalization profile | `worldseed` previous | `worldseed` new | `spawn-parity` previous | `spawn-parity` new |
|---|---:|---:|---:|---:|
| World environment queries | 63,587 | 22,678 | 17,739 | 7,911 |
| Python street cost calls | 434,499 | 908 | 107,080 | 6 |
| Python local route cost calls | 22,092 | 285 | 0 | 0 |
| Python river polyline tests | 109,650 | 22,031 | 4,518 | 52 |
| Python environmental fallbacks | 6,265 | 1,193 | 446 | 6 |

On the larger settlement, about 30% of the new profiled pass went to exceptional environmental cells, and 23% went to generating buildings. The cost of some fields comes from preparing cells that Python's original path search never visited.

## What changed

**Environmental fields.** [Python](../../tools/blood_terrain/living.py) supplies geometry from the prepared drainage domain, preserving the source node, width and gradient of every channel segment. [Blood](../../tools/blood_terrain/sites.blood) clips each segment to the exact 5×5 neighborhood of nodes considered for a cell. It classifies channel interiors and ordinary banks, then produces the twelve environmental values and two different base costs for each 64×64 block. Possible oxbows, steep banks, uncertain lake edges and prepared coastal-mouth overrides retain Python handling.

**Path search.** The [adapter](../../tools/blood_terrain/settlements.py) copies the relevant costs into a bounded rectangle. Local streets avoid forbidden terrain and pay the original discount on existing roads. Regional routes use the existing terrain penalties and can cross water. The adapter reapplies barriers and endpoint exemptions to a fresh copy for each search. [Blood A\*](../../tools/blood_terrain/roads.blood) uses the same heuristic, strict improvements and tie order as the game. A cell can reopen when a cheaper road is discovered. Row-major indexes order equal priorities by y, then x, preserving Python's choice among tied paths.

**Ownership and bounds.** Only the benchmark replaces [street searches](../../worldseed/systems/settlement_planner.py) and [uncached local corridors](../../worldseed/systems/route_planner.py) during physicalization. Python owns the strategic graph, portals, crossings, repairs, parcels, layouts, buildings, identities, storage and local projection. Missing prepared data and unsupported search bounds retain the original Python search. The sampler caches up to 32 blocks (7 MiB). It retains one base grid per search type during the pass. Each search is limited to 512×512 cells, with five 32-bit scratch words per cell in the isolated worker. No new RNG namespaces, simulation state, save fields, generation versions, UI or runtime dependencies were introduced.

| Seed | Field DLL (ms) | Field batches (ms) | A\* DLL (ms) | Path batches (ms) |
|---|---:|---:|---:|---:|
| `worldseed` | 56.03 | 73.08 | 11.20 | 415.40 |
| `spawn-parity` | 36.93 | 45.73 | 2.02 | 104.23 |

The field DLL time includes the underlying terrain calculation in the same worker request. Field batch time also includes packing and transport. Path batches include grid construction, fallback costs, applying obstacles, IPC and decoding the result. These times overlap whenever a path asks for a new field block.

## Exact comparisons

Every fresh process compares its outputs with that seed's independent Python control. Checks include all ordered terrain chunks before and after drainage, provisional and final spawn, gameplay state without wall-clock metadata, projected cells, route segments, and sorted digests over all fields and binary payloads from nine database tables. These cover hydrology, terrain, resources, regional and settlement plans, routes, local paths, physical plan deltas and tile deltas.

The new comparison also covers the complete active skeleton after access and yard repairs, market and board positions, and the crossing index. Counts below describe the final projection. Many frontage links and service paths use other algorithms, so the total number of road records exceeds the number of A* searches.

| Seed | Road records | Parcels | Structures | Rooms | Pieces | Projected cells | Route segments |
|---|---:|---:|---:|---:|---:|---:|---:|
| `worldseed` | 161 | 148 | 143 | 148 | 13,867 | 12,455 | 1 |
| `spawn-parity` | 62 | 36 | 32 | 28 | 3,461 | 3,891 | 0 |
| `benchmark-seed` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

An additional `--verify` start per seed compares the native point samples with Python, checks every base grid entry with the original planner cost functions and replays every accelerated path with the game's heap search. These direct comparisons bypass the new sampler and town memoization for the reference costs and paths. They can share underlying terrain caches with the hybrid. The fresh Python controls independently check all completed outputs.

| Seed | Field queries checked | Base costs checked | Street searches | Route searches | Path coordinates |
|---|---:|---:|---:|---:|---:|
| `worldseed` | 21,485 | 77,862 | 15 | 1 | 1,612 |
| `spawn-parity` | 7,905 | 29,241 | 11 | 0 | 527 |
| `benchmark-seed` | 0 | 0 | 0 | 0 | 0 |

Across the two settlements, **107,103 base costs, 29,390 native point queries and all 27 accelerated searches matched Python**. The 26 street paths and one regional corridor contained 2,139 coordinates in total. All three independent controls matched every corresponding timed and verification start.

## Development checks

The Blood compiler check, 18 native tests, release build, Python compilation and 195 targeted tests passed. With the terrain DLL unavailable, 27 tests passed and 23 native tests skipped across nine modules. Both previously measured seeds also matched their earlier [surface benchmark](BLOOD_SURFACE.md) gameplay, terrain and table digests.

The [site tests](../../tests/test_blood_sites.py) cover real rivers and banks in a joint drainage window, domain and block seams, prepared mouth overrides, missing domains and malformed input. The [road tests](../../tests/test_blood_roads.py) compare Python's path order on ties, blocked starts and goals, reopened nodes and a 512×512 grid with a 131,328-cell path. The [adapter tests](../../tests/test_blood_settlements.py) exercise existing streets, road closures, cache reuse, endpoint exemptions, negative coordinates, fallbacks and state restoration after failures.

## Reproduction

The baseline was `7a13ad34f5143ac9e1a449c693448c6df54e7e0d` on Windows x64 with an Intel Core i7-14700K, Python 3.14.2 and Blood 0.0.27. The experiment used worldgen 9, hydrology 2, hydrology morphology 2, coast morphology 2 and settlement plan 17. Follow the [Windows release DLL build steps](BLOOD_TERRAIN.md#reproduce-on-windows) with all current Blood sources. The measured library includes `ws_sites_v1` and `ws_roads_v1` and had SHA-256 `a0745239b7eff8e1b0ff221e85cf000c17248f6e71c4ef5e378a5c54ebb5df10`.

Run at the repository root. Keep timings separate from profiling and other heavy work. The JSON files contain the per-stage timings, digests and request counts. Reports, call profiles and binaries produced by these commands stay local.

```powershell
python -u tools/run_ci_check.py --name settlement-tests --timeout 120 -- python -u -m unittest -v tests.test_blood_sites tests.test_blood_roads tests.test_blood_settlements tests.test_blood_living tests.test_dev75_terrain_routes
foreach ($seed in 'worldseed', 'spawn-parity', 'benchmark-seed') {
    python -u tools/run_ci_check.py --name "settlements-$seed" --timeout 355 -- python -u tools/bench_blood_settlements.py --seed $seed --rounds 4 --verify --output "logs/blood-settlements-$seed.json"
    if ($LASTEXITCODE) { throw 'Benchmark failed' }
    python -u tools/run_ci_check.py --name "profile-$seed" --timeout 210 -- python -u tools/bench_blood_settlements.py --seed $seed --profile "logs/physical-$seed.prof"
    if ($LASTEXITCODE) { throw 'Profile failed' }
}
python -c "import pstats; pstats.Stats('logs/physical-worldseed-settlements.prof').strip_dirs().sort_stats('cumulative').print_stats(25)"
```

**Limits and next work.** This is a development benchmark on one Windows machine with two occupied starts and one empty control. Only one of those starts exercises a regional corridor. The runs do not establish frame rate, save reload performance or behavior across all seeds, settlement sizes and mods. Before runtime integration, widen the settlement and crossing sample. Within this stage, target the remaining exceptional cells in the road rectangles and building or worksite placement. Full release hardening and packaging remain separate.
